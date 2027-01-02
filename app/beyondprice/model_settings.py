"""Local model preferences and exact, provider-reported token accounting."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPSConnection, HTTPConnection, HTTPException
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
from time import monotonic
from threading import RLock, Thread, Timer, BoundedSemaphore
from urllib.parse import urlencode, urlsplit
from uuid import uuid4


from .credential_vault import CredentialVault, VaultError
from .local_cli_models import (
    CLI_PROVIDERS,
    LocalCliError,
    canonical_cli_endpoint,
    cli_runtime_status,
    generate_cli_once,
    is_cli_provider,
    probe_cli,
)

_ALL_PROVIDERS = ("openai_compatible", "ollama", *CLI_PROVIDERS)


class ModelSettingsError(ValueError):
    """A bounded local error; never includes credentials or provider output."""
    def __init__(self, state=None, *, counts=(None, None, None)):
        super().__init__()
        self.state = state
        self.counts = counts


def _label(value, maximum):
    return isinstance(value, str) and 1 <= len(value) <= maximum and value == value.strip() and value.isprintable()


def _endpoint(value):
    if not _label(value, 500) or any(ch in value for ch in "\\?#") or any(ch.isspace() for ch in value):
        raise ModelSettingsError()
    parsed = urlsplit(value)
    if (not parsed.hostname or parsed.username is not None or parsed.password is not None
            or parsed.scheme not in {"http", "https"} or (parsed.port is not None and parsed.port < 1)):
        raise ModelSettingsError()
    if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise ModelSettingsError()
    if (not re.fullmatch(r"(?:[A-Za-z0-9._~/-]*)", parsed.path)
            or any(part in {".", ".."} for part in parsed.path.split("/"))):
        raise ModelSettingsError()
    return value.rstrip("/")


class _PinnedHTTPS(HTTPSConnection):
    def __init__(self, host, port, address):
        super().__init__(host, port, timeout=2)
        self._address = address

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


_PROBE_WORKERS = BoundedSemaphore(4)
_RESEARCH_WORKERS = BoundedSemaphore(2)
_RESEARCH_TIMEOUT = 15
_STREAM_RESEARCH_TIMEOUT = 90
_MAX_STREAM_BYTES = 1_048_576
_MAX_STREAM_EVENT = 65_536
_MAX_STREAM_ANSWER = 32_000
_MAX_CONTEXT_WINDOW = 16_777_216
_MAX_PROVIDER_OUTPUT = 262_144
_RESEARCH_OUTPUT = {"planner": 768, "quick": 1536, "brief": 4096, "report": 8192}
_PROBE_TIMEOUT = 15
_MAX_RESEARCH_RESPONSE = 262144
_FAKE_IP_RANGE = ipaddress.ip_network("198.18.0.0/15")
_NAT64_PREFIXES = tuple(ipaddress.ip_network(prefix) for prefix in ("64:ff9b::/96", "64:ff9b:1::/48"))
_PROBE_STATES = frozenset({"available", "model_not_found", "auth_failed", "unsupported",
                           "unreachable", "blocked", "dns_fake_ip", "dns_unavailable", "missing_key", "rate_limited",
                           "endpoint_error", "timeout", "empty_response", "context_exceeded",
                           "cli_disabled", "cli_not_found"})


def _resolve_model_direct(host):
    """Resolve an operator-selected hostname without inheriting proxy Fake-IP DNS."""
    query = urlencode({"name": host, "type": "A"})
    with closing(_PinnedHTTPS("dns.google", 443, "8.8.8.8")) as conn:
        conn.request("GET", "/resolve?" + query, headers={"Accept": "application/dns-json", "Accept-Encoding": "identity"})
        with closing(conn.getresponse()) as reply:
            if reply.status != 200 or reply.getheader("Content-Encoding", "identity").lower() != "identity":
                raise OSError("Model DNS unavailable")
            raw = reply.read(16385)
    if len(raw) > 16384:
        raise OSError("Model DNS reply exceeds limit")
    try:
        data = json.loads(raw)
        questions = data.get("Question")
        if (data.get("Status") != 0 or data.get("TC") is True
                or not isinstance(questions, list) or len(questions) != 1
                or questions[0].get("name", "").rstrip(".").lower() != host
                or questions[0].get("type") != 1 or not isinstance(data.get("Answer"), list)):
            raise ValueError()
        return sorted({ipaddress.IPv4Address(row["data"]) for row in data["Answer"] if row.get("type") == 1})
    except (ValueError, AttributeError, KeyError, TypeError, RecursionError):
        raise OSError("Invalid model DNS reply") from None


def _public_dns_host(host):
    """Only an exact ordinary public DNS name may be sent to the external resolver."""
    if not isinstance(host, str) or len(host) > 253 or "." not in host:
        return False
    if host.endswith((".local", ".localhost", ".internal", ".lan", ".home.arpa", ".corp", ".home", ".mail", ".test", ".invalid", ".example", ".onion")):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split("."))


def _deployment_public_dns(host):
    direct_hosts = {name.strip().lower() for name in os.getenv("BP_MODEL_DIRECT_DNS_HOSTS", "").split(",")}
    return _public_dns_host(host) and host in direct_hosts


_ZHISHU_LOCAL_URL = "http://127.0.0.1:18887/v1"
_ZHISHU_ALIAS = "zhishu-gateway"
_ZHISHU_PORT = 8080
_ZHISHU_PRIVATE_RANGES = tuple(ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _zhishu_local(profile):
    return profile.get("provider") == "openai_compatible" and profile.get("endpoint") == _ZHISHU_LOCAL_URL


def _zhishu_key(key):
    return isinstance(key, str) and re.fullmatch(r"zsk_[0-9a-f]{64}", key) is not None


def _zhishu_target(parsed):
    # Deployment grants exactly one peer on a dedicated bridge. User profiles cannot
    # choose arbitrary addresses, ports, paths, DNS or send other provider keys.
    configured = os.getenv("BP_ZHISHU_GATEWAY_IP", "")
    try:
        address = ipaddress.IPv4Address(configured)
        if not any(address in network for network in _ZHISHU_PRIVATE_RANGES):
            return None
        found = {ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(_ZHISHU_ALIAS, _ZHISHU_PORT, type=socket.SOCK_STREAM)}
    except (OSError, ValueError):
        return None
    if found != {address}:
        return None
    return parsed, _ZHISHU_ALIAS, _ZHISHU_PORT, str(address)


def _zhishu_probe(profile, key):
    if not _zhishu_key(key):
        return "auth_failed"
    target = _pinned_target(profile)
    if target is None:
        return "blocked"
    parsed, _, port, address = target
    try:
        with closing(HTTPConnection(address, port, timeout=_PROBE_TIMEOUT)) as conn:
            conn.request("GET", parsed.path + "/models", headers={"Authorization": "Bearer " + key,
                         "Accept": "application/json", "Accept-Encoding": "identity"})
            with closing(conn.getresponse()) as resp:
                if resp.status != 200:
                    return _provider_http_error(resp, False)
                if resp.getheader("Content-Encoding", "identity").lower() != "identity":
                    return "unsupported"
                raw = resp.read(65537)
                if len(raw) > 65536:
                    return "unsupported"
                obj = json.loads(raw)
                data = obj.get("data") if isinstance(obj, dict) else None
                if not isinstance(data, list):
                    return "unsupported"
                item = next((row for row in data if isinstance(row, dict) and row.get("id") == profile["model"]), None)
                if item is None:
                    return "model_not_found"
                # The old gateway did not publish capabilities. Its verified contract is
                # non-streaming and max 4096; only accept explicit catalog upgrades.
                maximum = item.get("max_output_tokens")
                context = item.get("context_window")
                cap = maximum if type(maximum) is int and 64 <= maximum <= _MAX_CONTEXT_WINDOW else 4096
                ctx = context if type(context) is int and 1024 <= context <= _MAX_CONTEXT_WINDOW else None
                profile["_zhishu_catalog"] = {"stream": item.get("stream") is True and type(maximum) is int and 64 <= maximum <= _MAX_CONTEXT_WINDOW,
                                              "max_output_tokens": cap, "context_window": ctx}
                return "available"
    except TimeoutError:
        return "timeout"
    except (OSError, HTTPException):
        return "unreachable"
    except (ValueError, UnicodeError, RecursionError):
        return "unsupported"


def _pinned_target(profile):
    """Resolve per call and return an exact destination; never resolve again during connect."""
    parsed = urlsplit(_endpoint(profile["endpoint"]))
    host, port = parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
    if _zhishu_local(profile):
        return _zhishu_target(parsed)
    local = profile["provider"] == "ollama" and host in {"localhost", "127.0.0.1", "::1"} and port == 11434
    if not local:
        if parsed.scheme != "https":
            return None
        direct = _public_dns_host(host) and (_deployment_public_dns(host) or
                 (profile.get("credential") != "environment" and profile.get("public_dns") is True))
        try:
            addresses = (_resolve_model_direct(host) if direct else
                         [ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)])
        except (OSError, ValueError, HTTPException):
            raise ModelSettingsError("dns_unavailable") from None
        if not addresses:
            raise ModelSettingsError("dns_unavailable")
        # Fake-IP is a diagnostic, never an accepted route or permission to use a public resolver.
        if all(ip.version == 4 and ip in _FAKE_IP_RANGE for ip in addresses):
            raise ModelSettingsError("dns_fake_ip")
        if any(not ip.is_global or ip.is_multicast or ip.is_reserved or
               (ip.version == 6 and (ip.scope_id or ip.ipv4_mapped or ip.sixtofour or ip.teredo or
                                     any(ip in prefix for prefix in _NAT64_PREFIXES))) for ip in addresses):
            return None
    else:
        addresses = [ipaddress.ip_address("::1" if host == "::1" else "127.0.0.1")]
    return parsed, host, port, str(addresses[0])


class _ProbeError(ModelSettingsError):
    pass


def _probe(profile, key, *, reported_usage=None):
    if _zhishu_local(profile):
        return _zhishu_probe(profile, key)  # GET catalog only, no inference or token consumption.
    deadline = monotonic() + _PROBE_TIMEOUT
    if is_cli_provider(profile.get("provider")):
        return probe_cli(profile, deadline=deadline, reported_usage=reported_usage)
    try:
        body = _research_payload(profile, [{"role": "user", "content": "Reply only: OK."}], probe=True)
        _, counts = _generate_once(profile, key, body, deadline, probe=True)
        if reported_usage is not None and any(count is not None for count in counts):
            reported_usage.extend(counts)
        return "available"
    except ModelSettingsError as exc:
        return exc.state or "unsupported"
    except TimeoutError:
        return "timeout"
    except (OSError, HTTPException):
        return "timeout" if monotonic() >= deadline else "unreachable"
    except (ValueError, UnicodeError):
        return "unsupported"


def _provider_http_error(resp, ollama):
    status = resp.status
    if status in (401, 403):
        return "auth_failed"
    if status == 429:
        return "rate_limited"
    if status in (400, 404, 422) and resp.getheader("Content-Encoding", "identity").lower() == "identity":
        try:
            error = json.loads(resp.read(8193)).get("error")
            if isinstance(error, dict) and error.get("code") in ("context_length_exceeded", "context_window_exceeded", "max_context_length_exceeded"):
                return "context_exceeded"
            if isinstance(error, dict) and error.get("code") in ("model_not_found", "model_not_exist", "invalid_model"):
                return "model_not_found"
            if ollama and status == 404 and isinstance(error, str) and re.match(r"^model .+ not found", error):
                return "model_not_found"
        except (ValueError, AttributeError):
            pass
    if status in (400, 422):
        return "unsupported"
    return "endpoint_error"


def _cap_number(value, low, high):
    if value is not None and (type(value) is not int or not low <= value <= high):
        raise ModelSettingsError("context_invalid")
    return value


def _research_policy(profile, context_limit=None, output_mode="planner"):
    if output_mode not in _RESEARCH_OUTPUT:
        raise ModelSettingsError("context_invalid")
    ceiling = _cap_number(profile.get("context_window"), 1024, _MAX_CONTEXT_WINDOW)
    if _zhishu_local(profile) and profile.get("gateway_context_window") is not None:
        provider_context = _cap_number(profile["gateway_context_window"], 1024, _MAX_CONTEXT_WINDOW)
        ceiling = min(ceiling, provider_context) if ceiling else provider_context
    selected = _cap_number(context_limit, 1024, _MAX_CONTEXT_WINDOW)
    if selected is not None and ceiling is not None and selected > ceiling:
        raise ModelSettingsError("context_invalid")
    context = selected if selected is not None else ceiling
    maximum = _cap_number(profile.get("max_output_tokens"), 64, _MAX_PROVIDER_OUTPUT)
    gateway_max = _cap_number(profile.get("gateway_max_output_tokens"), 64, _MAX_CONTEXT_WINDOW) or 4096 if _zhishu_local(profile) else _MAX_PROVIDER_OUTPUT
    target = min(_RESEARCH_OUTPUT[output_mode], maximum or _MAX_PROVIDER_OUTPUT, gateway_max)
    return context, target


def conservative_input_budget(messages):
    # UTF-8 text bytes with framing allowance, not the provider tokenizer or billed tokens.
    return 256 + sum(128 + len(m["role"].encode("utf-8")) + len(m["content"].encode("utf-8")) for m in messages)


def _research_payload(profile, messages, *, probe=False, stream=False, context_limit=None, output_mode="planner"):
    if not isinstance(messages, (list, tuple)) or not 1 <= len(messages) <= 8:
        raise ModelSettingsError()
    for index, message in enumerate(messages):
        if (not isinstance(message, dict) or set(message) != {"role", "content"}
                or message["role"] not in (("system", "user") if index == 0 else ("user", "assistant"))
                or not isinstance(message["content"], str) or not message["content"].strip()):
            raise ModelSettingsError()
    if messages[-1]["role"] != "user":
        raise ModelSettingsError()
    context, target = _research_policy(profile, context_limit, output_mode)
    if probe:
        target = min(target, 32)
    if context is not None:
        remaining = context - conservative_input_budget(messages)
        if remaining < min(target, 32 if probe else 256):
            raise ModelSettingsError("context_input_limit")
        target = min(target, remaining)
    if _zhishu_local(profile) and profile.get("gateway_stream") is not True:
        stream = False
    payload = {"model": profile["model"], "messages": messages, "stream": stream}
    if profile["provider"] == "ollama":
        payload["options"] = {"num_predict": target}
    else:
        payload["max_tokens"] = target
        if stream:
            payload["stream_options"] = {"include_usage": True}
        if not _zhishu_local(profile) and re.fullmatch(r"(?:deepseek(?:-ai)?/)?deepseek-v4\.1-flash-1214", profile["model"], re.I):
            payload["thinking"] = {"type": "disabled"}
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > 24576:
        raise ModelSettingsError("context_input_limit")
    return body


def _provider_reply(data, ollama, *, probe=False, allow_incomplete=False):
    if not isinstance(data, dict):
        raise ModelSettingsError()
    if ollama:
        values = data.get("prompt_eval_count"), data.get("eval_count"), None
        reason = data.get("done_reason")
        msg = data.get("message")
        valid = data.get("done") is True and reason in (None, "stop", "length")
    else:
        usage = data.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        values = usage.get("prompt_tokens"), usage.get("completion_tokens"), usage.get("total_tokens")
        choices = data.get("choices")
        choice = choices[0] if isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict) else {}
        reason, msg = choice.get("finish_reason"), choice.get("message")
        valid = reason in ("stop", "length")
    counts = tuple(value if type(value) is int and 0 <= value <= 1_000_000_000 else None for value in values)
    error_class = _ProbeError if probe else ModelSettingsError
    if valid and reason == "length" and not probe and not allow_incomplete:
        raise error_class("truncated_response", counts=counts)
    if not valid or not isinstance(msg, dict) or msg.get("role") != "assistant" or msg.get("tool_calls") or msg.get("function_call"):
        raise error_class("unsupported", counts=counts)
    answer = msg.get("content")
    if answer is None or isinstance(answer, str) and not answer.strip():
        raise error_class("empty_response", counts=counts)
    if not isinstance(answer, str) or len(answer) > _MAX_STREAM_ANSWER:
        raise error_class("unsupported", counts=counts)
    try:
        answer.encode("utf-8")
    except UnicodeError:
        raise error_class("unsupported", counts=counts) from None
    if allow_incomplete and not probe:
        return answer.strip(), counts, reason == "length", reason
    return answer.strip(), counts


def _stream_frames(resp, ollama, deadline):
    """Parse the bounded upstream byte stream without waiting for the whole answer."""
    buf = bytearray()
    data = []
    event_size = size = 0
    while True:
        if monotonic() >= deadline:
            raise ModelSettingsError("timeout")
        chunk = resp.read1(8192)
        if not chunk:
            if buf or data:
                raise ModelSettingsError("truncated_response")
            return
        size += len(chunk)
        if size > _MAX_STREAM_BYTES:
            raise ModelSettingsError("unsupported")
        buf.extend(chunk)
        while (index := buf.find(b"\n")) >= 0:
            if index > _MAX_STREAM_EVENT:
                raise ModelSettingsError("unsupported")
            line = bytes(buf[:index]).removesuffix(b"\r")
            del buf[:index + 1]
            if ollama:
                if line.strip():
                    yield line
            elif not line:
                if data:
                    yield b"\n".join(data)
                    data.clear()
                    event_size = 0
            elif line.startswith(b"data:"):
                field = line[5:].removeprefix(b" ")
                event_size += len(field) + 1
                if event_size > _MAX_STREAM_EVENT:
                    raise ModelSettingsError("unsupported")
                data.append(field)
        if len(buf) > _MAX_STREAM_EVENT:
            raise ModelSettingsError("unsupported")


def _stream_provider_reply(resp, ollama, deadline, on_delta):
    media = resp.getheader("Content-Type", "").partition(";")[0].strip().lower()
    allowed = {"application/x-ndjson", "application/ndjson", "application/json"} if ollama else {"text/event-stream"}
    if media not in allowed:
        raise ModelSettingsError("unsupported")
    parts, count, reason, ended = [], 0, None, False
    counts = (None, None, None)
    try:
        for frame in _stream_frames(resp, ollama, deadline):
            if not ollama and frame == b"[DONE]":
                ended = True
                break
            obj = json.loads(frame.decode("utf-8"))
            if not isinstance(obj, dict) or "error" in obj:
                raise ModelSettingsError("endpoint_error")
            if ollama:
                message = obj.get("message")
                if obj.get("done") is True:
                    reason = obj.get("done_reason")
                    counts = obj.get("prompt_eval_count"), obj.get("eval_count"), None
                    ended = True
            else:
                usage = obj.get("usage")
                if isinstance(usage, dict):
                    counts = usage.get("prompt_tokens"), usage.get("completion_tokens"), usage.get("total_tokens")
                choices = obj.get("choices")
                if choices == []:
                    continue
                if (not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict)
                        or choices[0].get("index", 0) != 0):
                    raise ModelSettingsError("unsupported")
                msg = choices[0]
                message = msg.get("delta")
                if msg.get("finish_reason") is not None:
                    if reason is not None:
                        raise ModelSettingsError("unsupported")
                    reason = msg["finish_reason"]
            if not isinstance(message, dict):
                raise ModelSettingsError("unsupported")
            if (message.get("role") not in (None, "assistant") or message.get("tool_calls")
                    or message.get("function_call") or message.get("refusal")):
                raise ModelSettingsError("unsupported")
            text = message.get("content")
            if text is not None:
                if not isinstance(text, str) or not all(c.isprintable() or c in "\n\t" for c in text):
                    raise ModelSettingsError("unsupported")
                count += len(text)
                if count > _MAX_STREAM_ANSWER:
                    raise ModelSettingsError("unsupported")
                if text:
                    parts.append(text)
                    on_delta(text)
            if ended:
                break
        if not ended or (reason is None and not ollama):
            raise ModelSettingsError("truncated_response")
        if reason not in (None, "stop", "length"):
            raise ModelSettingsError("unsupported")
        answer = "".join(parts).strip()
        if not answer:
            raise ModelSettingsError("empty_response")
    except (ValueError, RecursionError, TimeoutError, OSError, HTTPException) as exc:
        state = (exc.state if isinstance(exc, ModelSettingsError) else
                 "timeout" if isinstance(exc, TimeoutError) or monotonic() >= deadline else
                 "unreachable" if isinstance(exc, (OSError, HTTPException)) else "unsupported")
        clean = tuple(n if type(n) is int and 0 <= n <= 1_000_000_000 else None for n in counts)
        raise ModelSettingsError(state, counts=clean) from None
    clean = tuple(n if type(n) is int and 0 <= n <= 1_000_000_000 else None for n in counts)
    return answer, clean, reason == "length", reason


def _generate_once(profile, key, body, deadline, *, probe=False, on_delta=None):
    if is_cli_provider(profile.get("provider")):
        try:
            payload = json.loads(body)
            messages = payload.get("messages") if isinstance(payload, dict) else None
            return generate_cli_once(profile, messages, deadline, probe=probe, on_delta=on_delta)
        except LocalCliError as exc:
            raise ModelSettingsError(exc.state, counts=exc.counts) from None
        except (ValueError, TypeError, RecursionError):
            raise ModelSettingsError("unsupported") from None
    # Retry only an unsuccessful DNS resolution before connecting/sending any model data.
    # Unsafe DNS answers and any transport/model failure are never retried automatically.
    try:
        target = _pinned_target(profile)
    except ModelSettingsError as exc:
        if exc.state != "dns_unavailable" or deadline - monotonic() <= 2:
            raise
        target = _pinned_target(profile)
    remaining = deadline - monotonic()
    if target is None or remaining <= 0:
        raise ModelSettingsError("timeout" if remaining <= 0 else "blocked")
    parsed, host, port, address = target
    conn = (_PinnedHTTPS(host, port, address) if parsed.scheme == "https"
            else HTTPConnection(address, port))
    conn.timeout = remaining
    ollama = profile["provider"] == "ollama"
    route = "/api/chat" if ollama else "/chat/completions"
    accept = "application/json" if on_delta is None else "application/x-ndjson" if ollama else "text/event-stream"
    headers = {"Accept": accept, "Content-Type": "application/json", "Accept-Encoding": "identity"}
    if _zhishu_local(profile):
        if not _zhishu_key(key):
            raise ModelSettingsError("auth_failed")
        idempotency = profile.get("_zhishu_request_id")
        if not isinstance(idempotency, str) or not re.fullmatch(r"[0-9a-f]{64}", idempotency):
            raise ModelSettingsError("blocked")
        headers["Idempotency-Key"] = idempotency
    if key:
        headers["Authorization"] = "Bearer " + key
    with closing(conn):
        conn.connect()
        sock = conn.sock
        remaining = deadline - monotonic()
        if remaining <= 0 or sock is None:
            raise ModelSettingsError("timeout" if remaining <= 0 else "unreachable")

        def abort_transport():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        # A read inactivity timeout alone permits slow, unbounded header/body trickles.
        cutoff = Timer(remaining, abort_transport)
        cutoff.daemon = True
        cutoff.start()
        try:
            conn.request("POST", parsed.path.rstrip("/") + route, body=body, headers=headers)
            with closing(conn.getresponse()) as resp:
                if resp.status != 200:
                    if _zhishu_local(profile) and resp.status == 409:
                        # Gateway records requests, never resubmit an ambiguous dispatch.
                        try:
                            error = json.loads(resp.read(8193)).get("error", {})
                        except (ValueError, RecursionError, AttributeError):
                            error = {}
                        if isinstance(error, dict) and error.get("code") == "request_already_recorded":
                            raise ModelSettingsError("gateway_recorded")
                    raise ModelSettingsError(_provider_http_error(resp, ollama))
                if resp.getheader("Content-Encoding", "identity").lower() != "identity":
                    raise ModelSettingsError("unsupported")
                if on_delta is not None:
                    return _stream_provider_reply(resp, ollama, deadline, on_delta)
                chunks = []
                size = 0
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise ModelSettingsError("timeout")
                    chunk = resp.read1(min(8192, _MAX_RESEARCH_RESPONSE + 1 - size))
                    if not chunk:
                        if resp.length not in (None, 0):
                            raise ModelSettingsError()
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > _MAX_RESEARCH_RESPONSE:
                        raise ModelSettingsError()
                try:
                    data = json.loads(b"".join(chunks))
                except (ValueError, RecursionError):
                    raise ModelSettingsError("unsupported") from None
                if probe:
                    return _provider_reply(data, ollama, probe=True)
                return _provider_reply(data, ollama, allow_incomplete=True)
        finally:
            cutoff.cancel()


class ModelSettings:
    _fields = ("id", "label", "provider", "endpoint", "model", "credential")

    def __init__(self, workspace: Path, *, probe=None, generate=None):
        self.path = workspace.with_name("model-settings.sqlite3")
        self._lock = RLock()
        self._keys = {}
        self._checks = {}
        self._versions = {}
        self._probe = probe or _probe
        self._generate = generate or _generate_once
        self._vault = CredentialVault(workspace.parent)
        with closing(self._db()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS model_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    provider TEXT NOT NULL, endpoint TEXT NOT NULL, model TEXT NOT NULL,
                    credential TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_profiles (
                    id TEXT PRIMARY KEY, label TEXT NOT NULL, provider TEXT NOT NULL,
                    endpoint TEXT NOT NULL, model TEXT NOT NULL, credential TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_defaults (
                    id INTEGER PRIMARY KEY CHECK (id = 1), profile_id TEXT
                );
                CREATE TABLE IF NOT EXISTS model_capabilities (
                    profile_id TEXT PRIMARY KEY, provider TEXT NOT NULL, endpoint TEXT NOT NULL,
                    model TEXT NOT NULL, context_window INTEGER, max_output_tokens INTEGER, revision TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_gateway_capabilities (
                    profile_id TEXT PRIMARY KEY, revision TEXT NOT NULL, stream INTEGER NOT NULL,
                    max_output_tokens INTEGER NOT NULL, context_window INTEGER
                );
                CREATE TABLE IF NOT EXISTS model_network_policy (
                    profile_id TEXT PRIMARY KEY, provider TEXT NOT NULL, endpoint TEXT NOT NULL,
                    model TEXT NOT NULL, credential TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_vault_secrets (
                    profile_id TEXT PRIMARY KEY, sealed BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_usage (
                    call_id TEXT PRIMARY KEY, day_utc TEXT NOT NULL, provider TEXT NOT NULL,
                    model TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER
                );
                CREATE INDEX IF NOT EXISTS model_usage_day ON model_usage(day_utc);
            """)
            db.execute("BEGIN IMMEDIATE")
            # Deployment credentials may rotate outside the product. They cannot
            # inherit profile-level public DNS consent across that untracked change.
            db.execute("DELETE FROM model_network_policy WHERE credential='environment'")
            if db.execute("SELECT 1 FROM model_defaults WHERE id=1").fetchone() is None:
                migrated = db.execute(
                    "INSERT INTO model_profiles SELECT 'legacy', model, provider, endpoint, model, credential "
                    "FROM model_profile WHERE id=1"
                ).rowcount
                db.execute("INSERT INTO model_defaults VALUES(1,?)", ("legacy" if migrated else None,))
            for pid, provider, endpoint, model in db.execute("SELECT id,provider,endpoint,model FROM model_profiles").fetchall():
                db.execute("INSERT OR IGNORE INTO model_capabilities VALUES(?,?,?,?,?,?,?)",
                           (pid, provider, endpoint, model, None, None, uuid4().hex))

    def _db(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            db.execute("PRAGMA secure_delete=ON")
        except sqlite3.Error:
            db.close()
            raise
        return db

    def _get(self, db, profile_id):
        row = db.execute("SELECT id,label,provider,endpoint,model,credential FROM model_profiles WHERE id=?",
                         (profile_id,)).fetchone()
        if not row:
            return None
        profile = dict(zip(self._fields, row))
        profile["public_dns"] = self._public_dns_policy(profile, db)
        profile.update(self._capabilities(profile, db))
        profile.update(self._gateway_capabilities(profile, db))
        return profile

    @staticmethod
    def _capabilities(profile, db):
        row = db.execute("SELECT context_window,max_output_tokens,revision FROM model_capabilities "
                         "WHERE profile_id=? AND provider=? AND endpoint=? AND model=?",
                         tuple(profile[k] for k in ("id", "provider", "endpoint", "model"))).fetchone()
        if not row:
            return {"context_window": None, "max_output_tokens": None, "model_revision": None}
        return dict(zip(("context_window", "max_output_tokens", "model_revision"), row))

    @staticmethod
    def _gateway_capabilities(profile, db):
        if not _zhishu_local(profile):
            return {}
        row = db.execute("SELECT stream,max_output_tokens,context_window FROM model_gateway_capabilities WHERE profile_id=? AND revision=?", (profile["id"], profile.get("model_revision"))).fetchone()
        if not row:
            return {"gateway_stream": False, "gateway_max_output_tokens": 4096, "gateway_context_window": None, "gateway_catalog_verified": False}
        return {"gateway_stream": row[0] == 1, "gateway_max_output_tokens": row[1], "gateway_context_window": row[2], "gateway_catalog_verified": True}

    def research_policy(self, profile_id, context_limit=None, model_revision=None, output_mode="planner"):
        if context_limit is not None and model_revision is None:
            raise ModelSettingsError("profile_changed")
        with self._lock, closing(self._db()) as db:
            profile = self._get(db, profile_id)
            if not profile or (model_revision is not None and model_revision != profile["model_revision"]):
                raise ModelSettingsError("profile_changed")
            return _research_policy(profile, context_limit, output_mode)

    @staticmethod
    def _public_dns_policy(profile, db):
        if profile["credential"] == "environment":
            return False
        return db.execute("SELECT 1 FROM model_network_policy WHERE profile_id=? AND provider=? "
                          "AND endpoint=? AND model=? AND credential=?",
                          tuple(profile[k] for k in ("id", "provider", "endpoint", "model", "credential"))).fetchone() is not None

    @staticmethod
    def _binding(profile_id, provider, endpoint, model):
        return ("model", profile_id, provider, endpoint, model)

    def _credential(self, profile, db):
        if profile["credential"] == "vault":
            if self._vault.state != "ready":
                return None
            row = db.execute("SELECT sealed FROM model_vault_secrets WHERE profile_id=?", (profile["id"],)).fetchone()
            if row:
                try:
                    key = self._vault.unseal(self._binding(*(profile[k] for k in ("id", "provider", "endpoint", "model"))), row[0])
                    return key if isinstance(key, str) and re.fullmatch(r"[\x21-\x7e]{1,1024}", key) else None
                except (VaultError, ValueError):
                    return None
            return None
        if profile["credential"] == "session":
            return self._keys.get(profile["id"])
        if profile["credential"] == "environment":
            pin = os.environ.get("BP_MODEL_API_BASE")
            key = os.environ.get("BP_MODEL_API_KEY")
            try:
                if pin and key and re.fullmatch(r"[\x21-\x7e]{1,1024}", key) and _endpoint(pin) == profile["endpoint"]:
                    return key
            except ValueError:
                pass
        return None

    def status(self):
        with self._lock, closing(self._db()) as db, db:
            db.execute("BEGIN")
            default_id = db.execute("SELECT profile_id FROM model_defaults WHERE id=1").fetchone()[0]
            profiles = []
            for row in db.execute("SELECT id,label,provider,endpoint,model,credential FROM model_profiles ORDER BY rowid"):
                profile = dict(zip(self._fields, row))
                profile["public_dns"] = self._public_dns_policy(profile, db)
                profile.update(self._capabilities(profile, db))
                profile.update(self._gateway_capabilities(profile, db))
                parsed = urlsplit(profile["endpoint"])
                profile["public_dns_deployment"] = parsed.scheme == "https" and _deployment_public_dns(parsed.hostname)
                profile["key_configured"] = bool(self._credential(profile, db))
                profile["check"] = self._checks.get(profile["id"], {"status": "unchecked", "checked_at": None}).copy()
                profiles.append(profile)
            active = next((p for p in profiles if p["id"] == default_id), None)
            return {"profile": active, "profiles": profiles, "default_id": default_id,
                    "key_configured": bool(active and active["key_configured"]), "research_integration": "explicit_read_only",
                    "vault_state": self._vault.state, "local_cli": cli_runtime_status()}

    def _test(self, profile, key, version):
        result = []
        counts = []
        deadline = monotonic() + _PROBE_TIMEOUT
        def run():
            try:
                result.append(_probe(profile, key, reported_usage=counts) if self._probe is _probe
                              else self._probe(profile, key))
            except (OSError, HTTPException, ValueError):
                pass
            finally:
                _PROBE_WORKERS.release()
        if profile["credential"] != "none" and not key:
            state = "missing_key"
        elif not _PROBE_WORKERS.acquire(blocking=False):
            state = "unreachable"
        else:
            worker = Thread(target=run, daemon=True)
            try:
                worker.start()
            except RuntimeError:
                _PROBE_WORKERS.release()
                state = "unreachable"
            else:
                worker.join(max(0, deadline - monotonic()))
                state = ("timeout" if worker.is_alive() else
                         result[0] if result and result[0] in _PROBE_STATES else "unreachable")
        if state == "available" and len(counts) == 3:
            try:
                self.record_reported_usage(call_id="probe:" + uuid4().hex, provider=profile["provider"],
                                           model=profile["model"], input_tokens=counts[0],
                                           output_tokens=counts[1], total_tokens=counts[2])
            except (sqlite3.Error, OSError, ValueError):
                pass
        with self._lock:
            if self._versions.get(profile["id"]) is version:
                if _zhishu_local(profile):
                    with closing(self._db()) as db, db:
                        db.execute("BEGIN IMMEDIATE")
                        current = self._get(db, profile["id"])
                        if current and current["model_revision"] == profile["model_revision"]:
                            cap = profile.get("_zhishu_catalog")
                            if state == "available" and cap:
                                db.execute("INSERT OR REPLACE INTO model_gateway_capabilities VALUES(?,?,?,?,?)", (profile["id"], profile["model_revision"], int(cap["stream"]), cap["max_output_tokens"], cap["context_window"]))
                            else:
                                db.execute("DELETE FROM model_gateway_capabilities WHERE profile_id=?", (profile["id"],))
                self._checks[profile["id"]] = {"status": state, "checked_at": datetime.now(timezone.utc).isoformat()}

    def configure(self, payload):
        if not isinstance(payload, dict):
            raise ModelSettingsError()
        action = payload.get("action")
        test = saved = None
        with self._lock, closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            default_id = db.execute("SELECT profile_id FROM model_defaults WHERE id=1").fetchone()[0]
            profile_id = payload.get("id")
            if profile_id is not None and (not isinstance(profile_id, str) or
                                           not re.fullmatch(r"(?:legacy|[a-f0-9]{32})", profile_id)):
                raise ModelSettingsError()
            if action == "save":
                required = {"action", "provider", "endpoint", "model", "credential", "api_key"}
                if not required <= set(payload) <= required | {"id", "label", "public_dns", "context_window", "max_output_tokens"}:
                    raise ModelSettingsError()
                legacy = set(payload) == required
                if "id" not in payload:
                    profile_id = default_id
                old = self._get(db, profile_id)
                if profile_id and not old:
                    raise ModelSettingsError()
                if old and old["credential"] == "vault" and self._vault.state != "ready":
                    raise ModelSettingsError()
                if not old and db.execute("SELECT COUNT(*) FROM model_profiles").fetchone()[0] >= 32:
                    raise ModelSettingsError()
                provider, endpoint, model, credential, api_key = (
                    payload[k] for k in ("provider", "endpoint", "model", "credential", "api_key")
                )
                label = payload.get("label")
                if label in (None, ""):
                    label = model
                elif not _label(label, 80):
                    raise ModelSettingsError()
                if (provider not in _ALL_PROVIDERS or not _label(model, 160) or model in {".", ".."}
                        or not _label(label, 160) or credential not in ("session", "vault", "environment", "none")
                        or not isinstance(api_key, str) or (api_key and
                        (credential not in ("session", "vault") or not re.fullmatch(r"[\x21-\x7e]{1,1024}", api_key)))):
                    raise ModelSettingsError()
                if is_cli_provider(provider):
                    if credential != "none" or api_key:
                        raise ModelSettingsError()
                    expected_endpoint = canonical_cli_endpoint(provider)
                    if endpoint != expected_endpoint:
                        raise ModelSettingsError()
                else:
                    try:
                        endpoint = _endpoint(endpoint)
                    except ValueError:
                        raise ModelSettingsError() from None
                saved = profile_id or uuid4().hex
                same = old and (provider, endpoint, model) == (old["provider"], old["endpoint"], old["model"])
                identity_changed = not same or credential != old["credential"] or bool(api_key)
                direct = payload.get("public_dns", bool(old and old["public_dns"] and not identity_changed))
                if type(direct) is not bool:
                    raise ModelSettingsError()
                parsed_endpoint = urlsplit(endpoint)
                if direct and (credential == "environment" or provider != "openai_compatible" or parsed_endpoint.scheme != "https"
                               or not _public_dns_host(parsed_endpoint.hostname)):
                    raise ModelSettingsError()
                network_changed = old is not None and direct != old["public_dns"]
                context_window = _cap_number(payload.get("context_window", old["context_window"] if same else None), 1024, _MAX_CONTEXT_WINDOW)
                max_output = _cap_number(payload.get("max_output_tokens", old["max_output_tokens"] if same else None), 64, _MAX_PROVIDER_OUTPUT)
                if context_window is not None and max_output is not None and max_output >= context_window:
                    raise ModelSettingsError("context_invalid")
                caps_changed = not old or (context_window, max_output) != (old["context_window"], old["max_output_tokens"])
                revision = (uuid4().hex if identity_changed or network_changed or caps_changed else old["model_revision"]) or uuid4().hex
                key = (api_key or (self._keys.get(saved) if same else None)) if credential == "session" else None
                if credential == "vault":
                    if self._vault.state != "ready":
                        raise ModelSettingsError()
                    # New persistent storage always requires fresh explicit key entry;
                    # editing the label without changing identity can retain the old encrypted key.
                    vault_key = api_key or (self._credential(old, db) if same and old["credential"] == "vault" else None)
                    if not vault_key:
                        raise ModelSettingsError()
                    try:
                        sealed = self._vault.seal(self._binding(saved, provider, endpoint, model), vault_key)
                    except VaultError:
                        raise ModelSettingsError() from None
                    db.execute("INSERT INTO model_vault_secrets VALUES (?,?) ON CONFLICT(profile_id) DO UPDATE SET sealed=excluded.sealed",
                               (saved, sealed))
                else:
                    db.execute("DELETE FROM model_vault_secrets WHERE profile_id=?", (saved,))
                db.execute("INSERT INTO model_profiles VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                           "label=excluded.label,provider=excluded.provider,endpoint=excluded.endpoint,"
                           "model=excluded.model,credential=excluded.credential", (saved, label, provider, endpoint, model, credential))
                db.execute("INSERT OR REPLACE INTO model_capabilities VALUES(?,?,?,?,?,?,?)",
                           (saved, provider, endpoint, model, context_window, max_output, revision))
                if identity_changed or network_changed or caps_changed:
                    db.execute("DELETE FROM model_gateway_capabilities WHERE profile_id=?", (saved,))
                db.execute("DELETE FROM model_network_policy WHERE profile_id=?", (saved,))
                if direct:
                    db.execute("INSERT INTO model_network_policy VALUES(?,?,?,?,?)", (saved, provider, endpoint, model, credential))
                if not default_id:
                    db.execute("UPDATE model_defaults SET profile_id=? WHERE id=1", (saved,))
                db.commit()
                self._keys.pop(saved, None)
                if key:
                    self._keys[saved] = key
                if identity_changed or network_changed:
                    self._checks.pop(saved, None)
                    self._versions[saved] = object()
                # New credentials/identity retain the explicit save-and-test contract.
                # Label/network-only edit does not spend tokens or repeat last generation.
                if not legacy and (identity_changed or (caps_changed and provider == "openai_compatible" and endpoint == _ZHISHU_LOCAL_URL)):
                    self._versions[saved] = object()
                    profile = self._get(db, saved)
                    test = (profile, self._credential(profile, db), self._versions[saved])
            elif action in ("select", "clear", "delete", "test"):
                if action == "clear" and set(payload) == {"action"}:
                    profile_id = default_id
                    if not profile_id:
                        return self.status()
                elif set(payload) != {"action", "id"} or not profile_id:
                    raise ModelSettingsError()
                profile = self._get(db, profile_id)
                if not profile:
                    raise ModelSettingsError()
                if action == "select":
                    db.execute("UPDATE model_defaults SET profile_id=? WHERE id=1", (profile_id,))
                elif action == "test":
                    self._versions[profile_id] = object()
                    test = (profile, self._credential(profile, db), self._versions[profile_id])
                else:
                    if profile["credential"] == "vault" and self._vault.state != "ready":
                        raise ModelSettingsError()
                    db.execute("DELETE FROM model_vault_secrets WHERE profile_id=?", (profile_id,))
                    db.execute("DELETE FROM model_capabilities WHERE profile_id=?", (profile_id,))
                    db.execute("DELETE FROM model_gateway_capabilities WHERE profile_id=?", (profile_id,))
                    db.execute("DELETE FROM model_network_policy WHERE profile_id=?", (profile_id,))
                    db.execute("DELETE FROM model_profiles WHERE id=?", (profile_id,))
                    if default_id == profile_id:
                        db.execute("UPDATE model_defaults SET profile_id=(SELECT id FROM model_profiles ORDER BY rowid LIMIT 1) WHERE id=1")
                    db.commit()
                    for cache in (self._keys, self._checks, self._versions):
                        cache.pop(profile_id, None)
            else:
                raise ModelSettingsError()
        if test:
            self._test(*test)
        status = self.status()
        if saved:
            status["last_saved_id"] = saved
        return status


    def generate_research(self, profile_id, messages, call_id, *, on_delta=None, context_limit=None, model_revision=None, output_mode="planner"):
        """Generate once using the explicitly selected profile, with no fallback."""
        if context_limit is not None and model_revision is None:
            raise ModelSettingsError("profile_changed")
        if (not isinstance(profile_id, str) or not re.fullmatch(r"(?:legacy|[a-f0-9]{32})", profile_id)
                or not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", call_id)):
            raise ModelSettingsError()
        try:
            with self._lock, closing(self._db()) as db:
                db.execute("BEGIN")
                profile = self._get(db, profile_id)
                if profile is None or profile["provider"] not in _ALL_PROVIDERS:
                    raise ModelSettingsError()
                if model_revision is not None and model_revision != profile["model_revision"]:
                    raise ModelSettingsError("profile_changed")
                key = self._credential(profile, db)
                if profile["credential"] != "none" and not key:
                    raise ModelSettingsError("missing_key")
            gateway = _zhishu_local(profile)
            local_cli = is_cli_provider(profile["provider"])
            if gateway:
                if not _zhishu_key(key):
                    raise ModelSettingsError("auth_failed")
                profile = dict(profile, _zhishu_request_id=sha256(call_id.encode("utf-8")).hexdigest())
            wire_delta = None if gateway and profile.get("gateway_stream") is not True else on_delta
            body = _research_payload(profile, messages, stream=wire_delta is not None, context_limit=context_limit, output_mode=output_mode)
            request = json.loads(body)
            output_tokens = request.get("max_tokens") if profile["provider"] != "ollama" else request["options"]["num_predict"]
            effective_context, _ = _research_policy(profile, context_limit, output_mode)
        except ModelSettingsError:
            raise
        except (OSError, ValueError, sqlite3.Error):
            raise ModelSettingsError() from None
        if not _RESEARCH_WORKERS.acquire(blocking=False):
            raise ModelSettingsError("busy")
        result = []
        deadline = monotonic() + (45 if (gateway or local_cli) and on_delta is None else _RESEARCH_TIMEOUT if on_delta is None else _STREAM_RESEARCH_TIMEOUT)

        def run():
            try:
                kwargs = {} if wire_delta is None else {"on_delta": wire_delta}
                result.append(self._generate(profile, key, body, deadline, **kwargs))
            except ModelSettingsError as exc:
                result.append(exc)
            except TimeoutError:
                result.append(ModelSettingsError("timeout"))
            except (OSError, HTTPException):
                result.append(ModelSettingsError("timeout" if monotonic() >= deadline else "unreachable"))
            except Exception:
                result.append(ModelSettingsError())
            finally:
                _RESEARCH_WORKERS.release()

        worker = Thread(target=run, daemon=True, name="beyondprice-model-research")
        try:
            worker.start()
        except RuntimeError:
            _RESEARCH_WORKERS.release()
            raise ModelSettingsError("busy") from None
        worker.join(max(0, deadline - monotonic()))
        if not result or worker.is_alive():
            raise ModelSettingsError("timeout")
        response = result[0]
        failure = response if isinstance(response, ModelSettingsError) else None
        counts = failure.counts if failure else response[1]
        if any(count is not None for count in counts):
            try:
                self.record_reported_usage(call_id=call_id, provider=profile["provider"], model=profile["model"],
                                           input_tokens=counts[0], output_tokens=counts[1], total_tokens=counts[2])
            except (sqlite3.Error, OSError, ValueError):
                if not failure:
                    raise ModelSettingsError() from None
        if failure:
            # Do not propagate raw exceptions, provider text, or provider metadata to the API.
            raise ModelSettingsError(failure.state)
        if monotonic() >= deadline:
            raise ModelSettingsError("timeout")
        incomplete = len(response) >= 3 and response[2] is True
        # Older injected adapters may only report incomplete; never fabricate a stop.
        reason = response[3] if len(response) >= 4 else ("length" if incomplete else None)
        if reason not in (None, "stop", "length") or incomplete != (reason == "length"):
            raise ModelSettingsError("unsupported")
        # The gateway is non-streaming: emit the verified complete answer exactly once.
        if gateway and on_delta is not None and wire_delta is None:
            on_delta(response[0])
        return {"answer": response[0], "model": profile["model"],
                **({"transport":"zhishu_stream" if wire_delta is not None else "zhishu_nonstream", "gateway_request_id":profile["_zhishu_request_id"]} if gateway else {"transport": "local_cli:" + profile["provider"]} if local_cli else {}),
                "generation_limits": {"context_window": effective_context, "requested_output_tokens": output_tokens,
                                      "provider_output_tokens": counts[1],
                                      "finish_reason": reason},
                **({"incomplete": True} if incomplete else {})}


    def record_reported_usage(self, *, call_id, provider, model, input_tokens=None,
                              output_tokens=None, total_tokens=None, completed_at=None):
        """Internal caller hook. Normalize semantic fields in the eventual adapter; never estimate.

        Replay the same immutable receipt safely; a differing replay is rejected.
        Missing counts stay null. No prompts, URLs, user data or cost guesses are stored.
        """
        counts = (input_tokens, output_tokens, total_tokens)
        if (not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", call_id)
                or provider not in _ALL_PROVIDERS or not _label(model, 160)
                or all(v is None for v in counts)
                or any(v is not None and (type(v) is not int or not 0 <= v <= 1_000_000_000) for v in counts)):
            raise ModelSettingsError()
        stamp = completed_at if completed_at is not None else datetime.now(timezone.utc)
        if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
            raise ModelSettingsError()
        record = (call_id, stamp.astimezone(timezone.utc).date().isoformat(), provider, model, *counts)
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM model_usage WHERE call_id=?", (call_id,)).fetchone()
            if prior:
                if prior != record:
                    raise ModelSettingsError()
                return False
            db.execute("INSERT INTO model_usage VALUES(?,?,?,?,?,?,?)", record)
            return True

    def usage(self):
        today = datetime.now(timezone.utc).date()
        since = (today - timedelta(days=29)).isoformat()
        through = today.isoformat()
        group_columns = ("calls", "input_tokens", "output_tokens", "total_tokens",
                         "input_reported", "output_reported", "total_reported")
        aggregates = "COUNT(*), SUM(input_tokens), SUM(output_tokens), SUM(total_tokens), COUNT(input_tokens), COUNT(output_tokens), COUNT(total_tokens)"
        with closing(self._db()) as db, db:
            db.execute("BEGIN")
            total = db.execute("SELECT " + aggregates + " FROM model_usage WHERE day_utc BETWEEN ? AND ?",
                               (since, through)).fetchone()
            daily = db.execute("SELECT day_utc," + aggregates + " FROM model_usage WHERE day_utc BETWEEN ? AND ? "
                               "GROUP BY day_utc ORDER BY day_utc DESC", (since, through)).fetchall()
            models = db.execute("SELECT provider,model," + aggregates + " FROM model_usage WHERE day_utc BETWEEN ? AND ? "
                                "GROUP BY provider,model ORDER BY COUNT(*) DESC,provider,model LIMIT 12",
                                (since, through)).fetchall()
        return {"from_utc": since, "through_utc": through, "totals": dict(zip(group_columns, total)),
                "daily": [dict(zip(("day_utc", *group_columns), row)) for row in daily],
                "models": [dict(zip(("provider", "model", *group_columns), row)) for row in models],
                "source": "provider_reported"}
