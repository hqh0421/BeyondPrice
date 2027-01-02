"""Native-host-only local CLI model backends (Codex, Antigravity agy, CodeBuddy).

Explicitly opt-in via BP_ENABLE_LOCAL_CLI_MODELS=1 on a native host runtime.
Always fails closed inside containers, strips BeyondPrice BP_* secrets from the
child environment, runs with shell=False in an isolated empty working directory,
enforces strict binary name/directory allowlists, and never auto-retries.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
from threading import Thread, Timer
from time import monotonic


_MAX_PROMPT_BYTES = 24_576
_MAX_STDOUT_BYTES = 1_048_576
_MAX_STDERR_BYTES = 8_192
_MAX_EVENT_BYTES = 65_536
_MAX_ANSWER_CHARS = 32_000
_MAX_USAGE_COUNT = 1_000_000_000


class LocalCliError(ValueError):
    """Sanitized CLI backend error; never carries raw stderr, paths or secrets."""

    def __init__(self, state: str, *, counts=(None, None, None)):
        super().__init__(state)
        self.state = state
        self.counts = counts


@dataclass(frozen=True)
class CliProviderSpec:
    provider: str
    endpoint: str
    env_path: str
    default_binary: str
    fallback_binaries: tuple[str, ...]
    allowed_basenames: frozenset[str]


CLI_SPECS: dict[str, CliProviderSpec] = {
    "codex_cli": CliProviderSpec(
        provider="codex_cli",
        endpoint="cli://codex",
        env_path="BP_CODEX_CLI_PATH",
        default_binary="codex",
        fallback_binaries=(),
        allowed_basenames=frozenset({"codex", "codex.exe", "codex.cmd", "codex.bat"}),
    ),
    "agy_cli": CliProviderSpec(
        provider="agy_cli",
        endpoint="cli://agy",
        env_path="BP_AGY_CLI_PATH",
        default_binary="agy",
        fallback_binaries=(),
        allowed_basenames=frozenset({"agy", "agy.exe", "agy.cmd", "agy.bat"}),
    ),
    "codebuddy_cli": CliProviderSpec(
        provider="codebuddy_cli",
        endpoint="cli://codebuddy",
        env_path="BP_CODEBUDDY_CLI_PATH",
        default_binary="codebuddy",
        fallback_binaries=("cbc",),
        allowed_basenames=frozenset({
            "codebuddy", "codebuddy.exe", "codebuddy.cmd", "codebuddy.bat",
            "cbc", "cbc.exe", "cbc.cmd", "cbc.bat",
        }),
    ),
}

CLI_PROVIDERS: tuple[str, ...] = tuple(CLI_SPECS.keys())


def is_cli_provider(provider) -> bool:
    return isinstance(provider, str) and provider in CLI_SPECS


def canonical_cli_endpoint(provider: str) -> str:
    spec = CLI_SPECS.get(provider)
    if spec is None:
        raise LocalCliError("unsupported")
    return spec.endpoint


def is_container_runtime() -> bool:
    """Detect container environments so host CLI execution always fails closed."""
    if os.getenv("BP_RUNTIME_CONTAINER", "").strip().lower() in {"1", "true", "yes"}:
        return True
    if Path("/.dockerenv").exists() or Path("/run/.containerenv").exists():
        return True
    cgroup = Path("/proc/1/cgroup")
    if cgroup.is_file():
        try:
            raw = cgroup.read_text(encoding="utf-8", errors="ignore").lower()
            if any(marker in raw for marker in ("docker", "containerd", "kubepods", "podman", "libpod")):
                return True
        except OSError:
            pass
    return False


def cli_models_enabled() -> bool:
    if is_container_runtime():
        return False
    return os.getenv("BP_ENABLE_LOCAL_CLI_MODELS", "").strip().lower() in {"1", "true", "yes"}


def _allowed_dirs() -> list[Path] | None:
    raw = os.getenv("BP_LOCAL_CLI_ALLOWED_DIRS", "").strip()
    if not raw:
        return None
    dirs = []
    for item in raw.split(os.pathsep):
        entry = item.strip()
        if not entry:
            continue
        path = Path(entry)
        if not path.is_absolute():
            raise LocalCliError("blocked")
        dirs.append(path.resolve(strict=False))
    if not dirs:
        raise LocalCliError("blocked")
    return dirs


def _validate_binary(path: Path, spec: CliProviderSpec, allowed_dirs: list[Path] | None) -> str:
    if not path.is_absolute() or any(ord(ch) < 32 for ch in str(path)):
        raise LocalCliError("blocked")
    if path.name.lower() not in spec.allowed_basenames:
        raise LocalCliError("blocked")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        raise LocalCliError("cli_not_found") from None
    if not resolved.is_file():
        raise LocalCliError("cli_not_found")
    if resolved.name.lower() in {"sh", "bash", "dash", "zsh", "fish", "ksh", "csh", "cmd.exe", "powershell.exe", "pwsh.exe"}:
        raise LocalCliError("blocked")
    if os.name != "nt" and not os.access(resolved, os.X_OK):
        raise LocalCliError("blocked")
    if allowed_dirs is not None:
        if not any(_is_within(resolved, base) or _is_within(path.parent.resolve(strict=False), base) for base in allowed_dirs):
            raise LocalCliError("blocked")
    return str(path)


def _is_within(target: Path, directory: Path) -> bool:
    try:
        target.relative_to(directory)
        return True
    except ValueError:
        return False


def resolve_cli_binary(provider: str) -> str:
    spec = CLI_SPECS.get(provider)
    if spec is None:
        raise LocalCliError("unsupported")
    if is_container_runtime():
        raise LocalCliError("blocked")
    if not cli_models_enabled():
        raise LocalCliError("cli_disabled")
    allowed_dirs = _allowed_dirs()
    explicit = os.getenv(spec.env_path, "").strip()
    if explicit:
        return _validate_binary(Path(explicit), spec, allowed_dirs)
    for name in (spec.default_binary, *spec.fallback_binaries):
        found = shutil.which(name)
        if found:
            return _validate_binary(Path(found), spec, allowed_dirs)
    raise LocalCliError("cli_not_found")


def cli_runtime_status() -> dict:
    """Return non-sensitive runtime availability metadata (never exposes host paths)."""
    container = is_container_runtime()
    enabled = (not container) and os.getenv("BP_ENABLE_LOCAL_CLI_MODELS", "").strip().lower() in {"1", "true", "yes"}
    providers = {}
    for key, spec in CLI_SPECS.items():
        available = False
        if enabled:
            try:
                resolve_cli_binary(key)
                available = True
            except LocalCliError:
                available = False
        providers[key] = {"available": available, "endpoint": spec.endpoint}
    return {"enabled": enabled, "container": container, "providers": providers}


def _child_env(provider: str) -> dict[str, str]:
    # Preserve host user environment needed by local CLIs (HOME/USERPROFILE/PATH/keychain),
    # while stripping all BeyondPrice secrets and deployment flags.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BP_")}
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    if provider == "codebuddy_cli":
        env["DISABLE_AUTOUPDATER"] = "1"
        env["CODEBUDDY_DISABLE_AUTO_MEMORY"] = "1"
        env["CODEBUDDY_CODE_DISABLE_BACKGROUND_TASKS"] = "1"
    return env


def format_cli_prompt(messages: list[dict], *, probe: bool = False) -> str:
    """Format validated chat messages into a bounded, read-only single-turn CLI prompt."""
    if not isinstance(messages, (list, tuple)) or not 1 <= len(messages) <= 8:
        raise LocalCliError("unsupported")
    system_parts: list[str] = []
    history_parts: list[str] = []
    for index, msg in enumerate(messages):
        if (not isinstance(msg, dict) or set(msg) != {"role", "content"}
                or msg["role"] not in (("system", "user") if index == 0 else ("user", "assistant"))
                or not isinstance(msg["content"], str) or not msg["content"].strip()):
            raise LocalCliError("unsupported")
        if msg["role"] == "system":
            system_parts.append(msg["content"].strip())
        elif index < len(messages) - 1:
            history_parts.append(f"[{msg['role']}]\n{msg['content'].strip()}")
    if messages[-1]["role"] != "user":
        raise LocalCliError("unsupported")
    user_text = messages[-1]["content"].strip()
    if probe:
        prompt = user_text
    else:
        sections = [
            "Mode: read-only text response. Do not run shell commands, do not read or write local files, and return only the requested text."
        ]
        if system_parts:
            sections.append("<system_instructions>\n" + "\n\n".join(system_parts) + "\n</system_instructions>")
        if history_parts:
            sections.append("<conversation_history>\n" + "\n\n".join(history_parts) + "\n</conversation_history>")
        sections.append("<user_request>\n" + user_text + "\n</user_request>")
        prompt = "\n\n".join(sections)
    if len(prompt.encode("utf-8")) > _MAX_PROMPT_BYTES:
        raise LocalCliError("context_input_limit")
    return prompt


def _clean_counts(inp=None, out=None, total=None) -> tuple[int | None, int | None, int | None]:
    return tuple(v if type(v) is int and 0 <= v <= _MAX_USAGE_COUNT else None for v in (inp, out, total))


def _extract_usage(obj: dict) -> tuple[int | None, int | None, int | None]:
    usage = obj.get("usage") if isinstance(obj, dict) else None
    if not isinstance(usage, dict):
        return (None, None, None)
    inp = usage.get("input_tokens")
    if inp is None:
        inp = usage.get("prompt_tokens")
    out = usage.get("output_tokens")
    if out is None:
        out = usage.get("completion_tokens")
    total = usage.get("total_tokens")
    return _clean_counts(inp, out, total)


def _merge_counts(base, update):
    return tuple(u if u is not None else b for b, u in zip(base, update))


def _classify_error_text(text: str) -> str:
    low = (text or "").lower()
    if any(tok in low for tok in ("not logged in", "login required", "authentication", "unauthorized", "invalid api key", "sign in", "401", "403", "auth_failed")):
        return "auth_failed"
    if any(tok in low for tok in ("model_not_found", "unknown model", "model not found", "does not exist", "invalid model", "unsupported model")):
        return "model_not_found"
    if any(tok in low for tok in ("rate limit", "rate_limited", "quota exceeded", "too many requests", "429")):
        return "rate_limited"
    if any(tok in low for tok in ("context length", "context window", "too long", "token limit", "context_exceeded")):
        return "context_exceeded"
    return "endpoint_error"


def _extract_content_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        chunks = []
        for item in value:
            if isinstance(item, dict) and item.get("type") in (None, "text", "output_text", "agent_message"):
                part = item.get("text") or item.get("content")
                if isinstance(part, str):
                    chunks.append(part)
        return "".join(chunks)
    return ""


def _validate_text_chunk(text: str) -> None:
    if not isinstance(text, str) or not all(ch.isprintable() or ch in "\n\t\r" for ch in text):
        raise LocalCliError("unsupported")


def _terminate_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            proc.terminate()
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        pass
    try:
        proc.wait(timeout=1.5)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        if os.name == "nt":
            proc.kill()
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    try:
        proc.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        pass


def _build_command(provider: str, binary: str, model: str, prompt: str, tmpdir: Path, *, stream: bool):
    use_model = model and model.lower() != "default"
    if provider == "codex_cli":
        out_file = tmpdir / "last-message.txt"
        argv = [
            binary, "exec",
            "--sandbox", "read-only",
            "--skip-git-repo-check",
            "--ephemeral",
            "--color", "never",
            "--json",
            "-o", str(out_file),
        ]
        if use_model:
            argv.extend(["-m", model])
        argv.append("-")
        return argv, prompt.encode("utf-8"), out_file
    if provider == "agy_cli":
        argv = [
            binary, "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--mode", "default",
        ]
        if use_model:
            argv.extend(["--model", model])
        stdin_line = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        return argv, stdin_line.encode("utf-8"), None
    if provider == "codebuddy_cli":
        argv = [
            binary, "-p",
            "--output-format", "stream-json" if stream else "json",
            "--permission-mode", "plan",
        ]
        if stream:
            argv.append("--include-partial-messages")
        if use_model:
            argv.extend(["--model", model])
        return argv, prompt.encode("utf-8"), None
    raise LocalCliError("unsupported")


def _parse_codex_event(obj: dict) -> tuple[str | None, str | None, tuple, str | None]:
    """Return (delta_text, final_text, counts, error_state)."""
    etype = obj.get("type")
    counts = _extract_usage(obj)
    if etype in ("error", "turn.failed"):
        err = obj.get("error")
        msg = err.get("message") if isinstance(err, dict) else (obj.get("message") or str(err or ""))
        return None, None, counts, _classify_error_text(msg)
    if etype == "item.delta":
        delta = obj.get("delta")
        if isinstance(delta, str):
            return delta, None, counts, None
        if isinstance(delta, dict):
            text = delta.get("text") or delta.get("content")
            if isinstance(text, str):
                return text, None, counts, None
    if etype == "item.completed":
        item = obj.get("item")
        if isinstance(item, dict) and item.get("type") in ("agent_message", "message"):
            text = _extract_content_text(item.get("text") if item.get("text") is not None else item.get("content"))
            if text:
                return None, text, counts, None
    if etype == "turn.completed":
        return None, None, counts, None
    return None, None, counts, None


def _parse_agy_event(obj: dict) -> tuple[str | None, str | None, tuple, str | None]:
    etype = obj.get("event") or obj.get("type")
    counts = _extract_usage(obj)
    if etype == "error" or str(obj.get("status", "")).upper() == "ERROR":
        err = obj.get("error")
        msg = err.get("message") if isinstance(err, dict) else (obj.get("message") or str(err or ""))
        return None, None, counts, _classify_error_text(msg)
    if etype == "step_update":
        step = obj.get("step") if isinstance(obj.get("step"), dict) else obj
        delta = obj.get("text_delta") or step.get("text_delta") or obj.get("delta")
        if isinstance(delta, str) and delta:
            return delta, None, counts, None
        resp = step.get("agent_response") if isinstance(step.get("agent_response"), dict) else None
        if resp:
            td = resp.get("text_delta")
            if isinstance(td, str) and td:
                return td, None, counts, None
            txt = resp.get("text") or resp.get("response") or resp.get("content")
            if isinstance(txt, str) and txt:
                return None, txt, counts, None
    if etype == "result":
        if obj.get("is_error") is True or str(obj.get("status", "")).lower() in ("error", "failed"):
            msg = str(obj.get("error") or obj.get("message") or "")
            return None, None, counts, _classify_error_text(msg)
        final = obj.get("response") or obj.get("result") or obj.get("text") or _extract_content_text(obj.get("content"))
        if isinstance(final, str) and final:
            return None, final, counts, None
    return None, None, counts, None


def _parse_codebuddy_event(obj: dict) -> tuple[str | None, str | None, tuple, str | None]:
    etype = obj.get("type")
    counts = _extract_usage(obj)
    if obj.get("is_error") is True or etype == "error":
        err = obj.get("error")
        msg = err.get("message") if isinstance(err, dict) else str(obj.get("result") or err or obj.get("message") or "")
        return None, None, counts, _classify_error_text(msg)
    if etype == "stream_event":
        inner = obj.get("event")
        if isinstance(inner, dict) and inner.get("type") == "content_block_delta":
            delta = inner.get("delta")
            if isinstance(delta, dict) and isinstance(delta.get("text"), str):
                return delta["text"], None, counts, None
    if etype == "content_block_delta":
        delta = obj.get("delta")
        if isinstance(delta, dict) and isinstance(delta.get("text"), str):
            return delta["text"], None, counts, None
    if etype == "assistant":
        msg = obj.get("message")
        if isinstance(msg, dict):
            counts = _merge_counts(counts, _extract_usage(msg))
            txt = _extract_content_text(msg.get("content"))
            if txt:
                return None, txt, counts, None
    if etype == "result" or "result" in obj:
        res = obj.get("result")
        if isinstance(res, str) and res:
            return None, res, counts, None
    if isinstance(obj.get("content"), (str, list)):
        txt = _extract_content_text(obj.get("content"))
        if txt:
            return None, txt, counts, None
    return None, None, counts, None


def _parse_event(provider: str, obj: dict):
    if provider == "codex_cli":
        return _parse_codex_event(obj)
    if provider == "agy_cli":
        return _parse_agy_event(obj)
    if provider == "codebuddy_cli":
        return _parse_codebuddy_event(obj)
    raise LocalCliError("unsupported")


def generate_cli_once(profile: dict, messages: list[dict], deadline: float, *, probe: bool = False, on_delta=None):
    """Execute one bounded, non-interactive, read-only local CLI turn.

    Returns (answer, counts) when probe=True, else (answer, counts, incomplete, finish_reason).
    Never retries automatically and never leaks raw CLI stderr or host paths.
    """
    provider = profile.get("provider", "")
    model = profile.get("model", "default")
    binary = resolve_cli_binary(provider)
    prompt = format_cli_prompt(messages, probe=probe)
    if deadline - monotonic() <= 0:
        raise LocalCliError("timeout")

    env = _child_env(provider)
    counts = (None, None, None)
    stream = on_delta is not None and not probe

    with tempfile.TemporaryDirectory(prefix="bp-cli-model-") as tmp:
        tmpdir = Path(tmp)
        argv, stdin_bytes, out_file = _build_command(provider, binary, model, prompt, tmpdir, stream=stream)
        popen_kwargs = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "cwd": str(tmpdir),
            "env": env,
            "shell": False,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(argv, **popen_kwargs)
        except FileNotFoundError:
            raise LocalCliError("cli_not_found") from None
        except PermissionError:
            raise LocalCliError("blocked") from None
        except OSError:
            raise LocalCliError("unreachable") from None

        timed_out = False

        def on_timeout():
            nonlocal timed_out
            timed_out = True
            _terminate_process(proc)

        watcher = Timer(max(0.05, deadline - monotonic()), on_timeout)
        watcher.daemon = True
        watcher.start()

        stderr_chunks: list[bytes] = []

        def drain_stderr():
            total = 0
            try:
                assert proc.stderr is not None
                while True:
                    chunk = proc.stderr.read(2048)
                    if not chunk:
                        break
                    if total < _MAX_STDERR_BYTES:
                        take = chunk[: _MAX_STDERR_BYTES - total]
                        stderr_chunks.append(take)
                        total += len(take)
            except OSError:
                pass

        stderr_thread = Thread(target=drain_stderr, daemon=True)
        stderr_thread.start()

        try:
            assert proc.stdin is not None and proc.stdout is not None
            try:
                proc.stdin.write(stdin_bytes)
                proc.stdin.flush()
            except BrokenPipeError:
                pass
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass

            delta_parts: list[str] = []
            delta_chars = 0
            final_text: str | None = None
            raw_lines: list[bytes] = []
            stdout_bytes = 0
            error_state: str | None = None

            if provider == "codebuddy_cli" and not stream:
                buf = bytearray()
                while True:
                    if monotonic() >= deadline or timed_out:
                        raise LocalCliError("timeout", counts=counts)
                    chunk = proc.stdout.read(8192)
                    if not chunk:
                        break
                    stdout_bytes += len(chunk)
                    if stdout_bytes > _MAX_STDOUT_BYTES:
                        raise LocalCliError("unsupported", counts=counts)
                    buf.extend(chunk)
                raw_text = bytes(buf).decode("utf-8", errors="replace").strip()
                if raw_text:
                    try:
                        obj = json.loads(raw_text)
                    except (ValueError, RecursionError):
                        obj = None
                    if isinstance(obj, dict):
                        _, parsed_final, c, err = _parse_codebuddy_event(obj)
                        counts = _merge_counts(counts, c)
                        error_state = err
                        final_text = parsed_final
            else:
                while True:
                    if monotonic() >= deadline or timed_out:
                        raise LocalCliError("timeout", counts=counts)
                    line = proc.stdout.readline(_MAX_EVENT_BYTES + 1)
                    if not line:
                        break
                    stdout_bytes += len(line)
                    if len(line) > _MAX_EVENT_BYTES or stdout_bytes > _MAX_STDOUT_BYTES:
                        raise LocalCliError("unsupported", counts=counts)
                    stripped = line.strip()
                    if not stripped:
                        continue
                    raw_lines.append(stripped)
                    try:
                        obj = json.loads(stripped.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError, RecursionError):
                        continue
                    if not isinstance(obj, dict):
                        continue
                    delta, parsed_final, c, err = _parse_event(provider, obj)
                    counts = _merge_counts(counts, c)
                    if err:
                        error_state = err
                    if delta:
                        _validate_text_chunk(delta)
                        delta_chars += len(delta)
                        if delta_chars > _MAX_ANSWER_CHARS:
                            raise LocalCliError("unsupported", counts=counts)
                        delta_parts.append(delta)
                        if on_delta is not None and not probe:
                            on_delta(delta)
                    if parsed_final:
                        _validate_text_chunk(parsed_final)
                        if len(parsed_final) > _MAX_ANSWER_CHARS:
                            raise LocalCliError("unsupported", counts=counts)
                        final_text = parsed_final

            remaining = max(0.05, deadline - monotonic())
            try:
                rc = proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                timed_out = True
                _terminate_process(proc)
                raise LocalCliError("timeout", counts=counts) from None
        finally:
            watcher.cancel()
            _terminate_process(proc)
            stderr_thread.join(timeout=1.0)
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except OSError:
                        pass

        if timed_out or monotonic() >= deadline:
            raise LocalCliError("timeout", counts=counts)

        stderr_text = b"".join(stderr_chunks).decode("utf-8", errors="replace")
        if error_state:
            raise LocalCliError(error_state, counts=counts)
        if rc != 0:
            raise LocalCliError(_classify_error_text(stderr_text), counts=counts)

        answer = "".join(delta_parts).strip() if delta_parts else (final_text.strip() if final_text else "")
        if not answer and out_file is not None and out_file.is_file():
            try:
                raw_out = out_file.read_bytes()
                if len(raw_out) > _MAX_ANSWER_CHARS * 4:
                    raise LocalCliError("unsupported", counts=counts)
                text_out = raw_out.decode("utf-8")
                _validate_text_chunk(text_out)
                answer = text_out.strip()
            except (OSError, UnicodeDecodeError):
                raise LocalCliError("unsupported", counts=counts) from None

        if not answer:
            raise LocalCliError("empty_response", counts=counts)
        if len(answer) > _MAX_ANSWER_CHARS:
            raise LocalCliError("unsupported", counts=counts)
        if on_delta is not None and not probe and not delta_parts:
            on_delta(answer)
        if probe:
            return answer, counts
        return answer, counts, False, "stop"


def probe_cli(profile: dict, *, deadline: float, reported_usage=None) -> str:
    try:
        _, counts = generate_cli_once(
            profile,
            [{"role": "user", "content": "Reply only: OK."}],
            deadline,
            probe=True,
        )
        if reported_usage is not None and any(c is not None for c in counts):
            reported_usage.extend(counts)
        return "available"
    except LocalCliError as exc:
        return exc.state
    except TimeoutError:
        return "timeout"
    except (OSError, ValueError):
        return "unreachable"
