"""BeyondPrice desktop loopback transport and isolated research test harness."""
from __future__ import annotations

import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import BoundedSemaphore, Event, Thread
import re
import sqlite3
import sys
from time import perf_counter_ns
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4

from .data import DataError, get_snapshot, list_instruments, resolve_context
from .data.catalog import normalize_cutoff, validate_snapshot
from .data.local_pack import PackError, parse_pack, unique
from .data.local_repo import LocalPackError, LocalPackRepository, report_digest
from .data.local_service import preview_report
from .jobs import (
    ActiveResearchError, ConflictError, HistoryActiveError, HistoryConflictError, InvalidCursorError,
    JobRepository, NotFoundError,
)
from .operations import OperationalLogs, WARN, route_template
from .data.disclosure_versions import filing_version
from .live import BaoStockDailyError, COMPANY_ACTIONS, LiveSources, LiveError, HiThinkError, OKXPublicError, OKXAccountError
from .worker import ResearchWorker, SCOPE
from .data.global_context import GlobalContext
from .data.ashare_research import STANDALONE_ACTIONS as RESEARCH_ACTIONS
from .account_cache import AccountCache
from .data.hithink_ledger import LedgerAccounts, LedgerError
from .data.hithink_ledger_oauth import LedgerOAuth
from .model_settings import ModelSettings, ModelSettingsError
from .notifications import Notifications, NotificationError
from .market_alerts import MarketAlerts, MarketAlertError
from .credential_vault import VaultError
from .ai_research import AiResearch, ResearchProblem
from .factor_pool import FactorPool, FactorError
from .research_studio import ResearchStudio, StudioError
from .ai_intent import known_ashare_report, report_scope, resolve_intent
from .ai_attachments import AiAttachments, MAX_BODY as ATTACHMENT_BODY
from .local_voice import LocalVoice, VoiceError, MAX_WAV_BYTES
from .local_voice_stream import OnlineVoice, STREAM_MAX_CHUNK_BYTES
from .workspace import MAX_BYTES as WORKSPACE_BYTES, Workspace, WorkspaceConflict, WorkspaceInvalid
from .watch_quotes import WatchQuotes
from .market_overview import MarketOverview


ROOT = Path(__file__).resolve().parents[2]
MAX_BODY = 8 * 1024
LOCAL_SCOPE = 'local-owner'
LOCAL_INPUT_BYTES = 128 * 1024
LOCAL_BODY_BYTES = 1024 * 1024
STATIC = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
IDENT = re.compile(r"[a-zA-Z0-9._:-]{1,360}")
KEY = re.compile(r"[a-zA-Z0-9._:-]{1,128}")


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str, retryable: bool = False):
        self.status, self.code, self.message, self.retryable = status, code, message, retryable


DESKTOP_ASSETS = frozenset(
    f"/workbench/{name}" for name in (
        "ai-research.js", "turn-rail.js", "turn-rail.css", "ai-history.js", "ai-history.css", "ai-tools.js", "ai-tools.css",
        "factor-pool.js", "research-document.js",
        "ai-voice.js", "ai-voice-worklet.js", "ai-voice.css",
        "page-sections.js", "page-sections.css",
        "brand/mark-mono.svg", "styles.css", "connections.css", "connections.js",
        "display-preferences.js", "workspace.js", "global-context.js", "hithink-ledger.js", "model-settings.css", "model-settings.js", "inline-settings.css", "inline-settings.js", "inline-market.css", "market-chart.js", "index-quotes.js", "market-board.js", "market-board.css", "derivative-cache.js", "inline-market.js", "app.js", "notification-settings.js", "market-alert-settings.js",
    )
)


class LocalHTTPServer(ThreadingHTTPServer):
    def server_close(self):
        cache = getattr(self.RequestHandlerClass, "account_cache", None)
        if cache:
            cache.stop.set()
        watch_quotes = getattr(self.RequestHandlerClass, "watch_quotes", None)
        if watch_quotes:
            watch_quotes.close()
        notifications = getattr(self.RequestHandlerClass, "notifications", None)
        if notifications:
            notifications.close()
        super().server_close()

    def handle_error(self, request, client_address):
        # http.server otherwise prints full tracebacks (not an allowlisted log).
        return


def make_handler(
    repo: JobRepository,
    worker: ResearchWorker,
    static_root: Path,
    operational: OperationalLogs | None = None,
    *, desktop_only: bool = False, desktop_port: int = 0, notification_transport=None,
):
    static_root = static_root.resolve()
    local_data = LocalPackRepository(repo.path)
    live = LiveSources(repo.path.parent, allow_demo=not desktop_only)
    models = ModelSettings(repo.path)
    global_context = GlobalContext()
    notifications = Notifications(repo.path.parent, transport=notification_transport) if desktop_only else None
    ai_research = AiResearch(repo.path.parent, live, models, global_context=global_context if desktop_only else None,
                             notifications=notifications)
    factor_pool = FactorPool(repo.path.parent, history_reader=live.factor_history) if desktop_only else None
    ai_attachments = AiAttachments()
    local_voice = LocalVoice()
    online_voice = OnlineVoice()
    voice_ingest = BoundedSemaphore(1)
    research_streams = BoundedSemaphore(4)
    workspace = Workspace(repo.path)
    refresh_disabled = os.getenv('BP_DISABLE_WATCH_REFRESH') == '1'
    studio = ResearchStudio(live, ai_research) if desktop_only else None
    market_overview = MarketOverview(live, global_context, disabled=refresh_disabled) if desktop_only else None
    watch_quotes = WatchQuotes(live, workspace, repo.path.parent, disabled=refresh_disabled, overview=market_overview) if desktop_only else None
    market_alerts = MarketAlerts(notifications, workspace) if desktop_only else None
    ledger_oauth = LedgerOAuth(repo.path.parent, desktop_port) if desktop_only and desktop_port else None
    ledger = LedgerAccounts(token_getter=ledger_oauth.access_key) if ledger_oauth else LedgerAccounts()
    cache = AccountCache(live, ledger, ledger_oauth) if desktop_only else None
    class Handler(BaseHTTPRequestHandler):
        server_version = "BeyondPriceLocal/0.1"
        sys_version = ""

        def log_message(self, _format, *_args):
            return  # Queries and tracker data must never enter default access logs.

        def do_GET(self):
            self._serve("GET")

        def do_HEAD(self):
            self._serve("HEAD")

        def do_POST(self):
            self._serve("POST")

        def _serve(self, method):
            self.request_id = uuid4().hex
            started = perf_counter_ns()
            self._op_route, self._op_status, self._op_code = "unmatched", 500, None
            self._op_ids = {}
            try:
                uri = urlsplit(self.path)
                ledger_callback = (ledger_oauth is not None and method == "GET"
                                   and uri.path == "/bp-tzzb-callback")
                ledger_result = (desktop_only and method == "GET" and not uri.query
                                 and uri.path in {"/bp-tzzb-complete", "/bp-tzzb-incomplete"})
                self._boundary(method, ledger_callback=ledger_callback or ledger_result)
                if uri.scheme or uri.netloc or uri.fragment:
                    raise Problem(400, "INVALID_TARGET", "只接受本机相对请求。")
                path = unquote(uri.path, errors="strict")
                self._op_route = route_template(path, method)
                if ledger_callback:
                    done = False
                    if len(uri.query) <= 8192 and self.headers.get("Host") == f"127.0.0.1:{desktop_port}":
                        try:
                            query = parse_qs(uri.query, keep_blank_values=True, max_num_fields=8, errors="strict")
                            done = ledger_oauth.callback(query)
                        except (LedgerError, ValueError, UnicodeError):
                            pass
                    self._op_status = 303
                    self.send_response(303)
                    self.send_header("Location", "/bp-tzzb-complete" if done else "/bp-tzzb-incomplete")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if ledger_result:
                    message = ("同花顺授权完成。请返回价格之外的账户连接页面，点击读取账本账户。"
                               if path == "/bp-tzzb-complete" else
                               "未完成同花顺授权。请回到账户连接页面重试。")
                    self._reply(200, "text/plain; charset=utf-8", message.encode("utf-8"))
                    return
                if path.startswith("/api/"):
                    if (path == "/api/v1/local-data" or path.startswith("/api/v1/local-data/")) and uri.query:
                        raise Problem(400, "UNEXPECTED_QUERY", "本机资料接口不接受查询参数。")
                    if path.rstrip("/") in {"/api/v1/notifications", "/api/v1/market-alerts"} and uri.query:
                        raise Problem(400, "UNEXPECTED_QUERY", "Notifications do not accept query parameters.")
                    if path.rstrip("/") == "/api/v1/workspace" and uri.query:
                        raise Problem(400, "UNEXPECTED_QUERY", "Workspace does not accept query parameters.")
                    if method == "HEAD":
                        raise Problem(405, "METHOD_NOT_ALLOWED", "此接口不支持 HEAD。")
                    if method == "GET" and path.rstrip("/") in {"/api/v1/research-runs", "/api/v1/research-workspace"} and uri.query:
                        raise Problem(400, "UNEXPECTED_QUERY", "本机研究列表不支持查询参数。")
                    if method == "POST" and path.startswith("/api/v1/research-history/") and uri.query:
                        raise Problem(400, "UNEXPECTED_QUERY", "历史编辑不支持查询参数。")
                    query = parse_qs(uri.query, keep_blank_values=path.rstrip("/") in {"/api/v1/research-history", "/api/v1/filing-version", "/api/v1/ticker-search", "/api/v1/ticker-labels", "/api/v1/index-daily", "/api/v1/index-quotes"},
                                     max_num_fields=8, errors="strict")
                    if desktop_only and path == "/api/v1/ai-research/stream":
                        if method != "POST" or query or uri.query:
                            raise Problem(422, "AI_RESEARCH_INVALID", "Invalid research stream request.")
                        self._stream_research(self._read_research_request())
                        return
                    status, data = self._route(method, path, query)
                    self._json(status, data)
                elif method in {"GET", "HEAD"}:
                    self._static(path, method == "HEAD")
                else:
                    raise Problem(405, "METHOD_NOT_ALLOWED", "仅支持本机只读研究。")
            except Problem as exc:
                self._error(exc.status, exc.code, exc.message, exc.retryable)
            except DataError as exc:
                status = 404 if exc.code.startswith("UNKNOWN_") else 422
                self._error(status, exc.code, "找不到演示资料或资料范围有误。")
            except InvalidCursorError:
                self._error(422, "INVALID_CURSOR", "游标与当前列表或作业不匹配，或格式不正确。")
            except NotFoundError:
                self._error(404, "NOT_FOUND", "找不到本地记录。")
            except ActiveResearchError:
                self._error(409, "INSTRUMENT_BUSY", "该标的已有未结束的任务；可继续查看原任务。")
            except HistoryConflictError:
                self._error(409, "HISTORY_CONFLICT", "历史记录已在其他窗口更新，请刷新后再修改。")
            except HistoryActiveError:
                self._error(409, "HISTORY_ACTIVE", "未结束的研究不能重命名或归档。")
            except ConflictError:
                self._error(409, "CONFLICT", "请求与已有幂等键或作业状态冲突。")
            except (UnicodeError, ValueError):
                self._error(400, "INVALID_REQUEST", "请求格式不正确。")
            except (BrokenPipeError, ConnectionResetError):
                self._op_status, self._op_code = 499, "CLIENT_DISCONNECTED"
            except Exception:
                self._error(500, "LOCAL_ERROR", "本地服务暂时无法处理请求。", True)
            finally:
                routine_read = self._op_route in {"/", "/static/*", "/api/v1/health", "/api/v1/ready",
                                                 "/api/v1/ai-voice/stream/{id}/chunk", "/api/v1/ai-research/turn"} or (
                    method == "GET" and self._op_route in {"/api/v1/jobs/{job_id}", "/api/v1/jobs/{job_id}/events"}
                )
                if operational and (self._op_status >= 400 or not routine_read):
                    operational.emit(
                        "http", "request", request_id=self.request_id, route=self._op_route,
                        status=self._op_status, method=method, error_code=self._op_code,
                        duration_ms=(perf_counter_ns()-started)//1_000_000, **self._op_ids,
                    )

        def _correlate(self, authorized_record):
            self._op_ids.update((key, authorized_record[key]) for key in ("run_id", "job_id")
                                if key in authorized_record)

        def _boundary(self, method, *, ledger_callback=False):
            port = self.server.server_address[1]
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            host = self.headers.get("Host", "").lower()
            if len(self.headers.get_all("Host", [])) != 1 or host not in allowed:
                raise Problem(403, "NON_LOCAL_HOST", "仅支持 localhost 或 127.0.0.1。")
            origin = self.headers.get("Origin")
            if origin is not None and (len(self.headers.get_all("Origin")) != 1 or origin.lower() != f"http://{host}"):
                raise Problem(403, "CROSS_ORIGIN", "不支持跨站请求。")
            if self.headers.get("Sec-Fetch-Site") == "cross-site" and not (
                ledger_callback and self.headers.get("Sec-Fetch-Mode") == "navigate"
            ):
                raise Problem(403, "CROSS_SITE", "不支持跨站请求。")
            if method == "POST" and self.headers.get("Transfer-Encoding"):
                raise Problem(400, "INVALID_BODY", "不支持分块写入。")

        def _read_json(self, required=True, *, max_bytes=MAX_BODY, strict=False):
            raw = self.headers.get("Content-Length", "0")
            if not raw.isdigit() or len(raw) > max(7, len(str(max_bytes))):
                raise Problem(400, "INVALID_BODY", "无效的请求长度。")
            size = int(raw)
            if size > max_bytes:
                raise Problem(413, "BODY_TOO_LARGE", "研究请求过长。")
            if not size and not required:
                return {}
            if not size or self.headers.get_content_type() != "application/json":
                raise Problem(415, "JSON_REQUIRED", "请提交 JSON 请求。")
            try:
                payload = self.rfile.read(size).decode("utf-8")
                obj = json.loads(payload, object_pairs_hook=unique if strict else None)
            except (PackError, RecursionError):
                raise Problem(400, "INVALID_JSON", "请求 JSON 格式不正确。") from None
            if not isinstance(obj, dict):
                raise Problem(422, "INVALID_JSON", "请求必须是一个 JSON 对象。")
            return obj

        def _local_data(self, method, tail, qs):
            if qs:
                raise Problem(400, "UNEXPECTED_QUERY", "本机资料接口不接受查询参数。")
            try:
                if method == "GET" and tail == ["packages"]:
                    return 200, {"items": local_data.list(LOCAL_SCOPE)}
                if method == "GET" and len(tail) == 2 and tail[0] == "packages":
                    saved = local_data.get(LOCAL_SCOPE, tail[1])
                    report = saved.pop("report")
                    return 200, {**report, **saved}
                if method != "POST" or tail not in (["preview"], ["packages"]):
                    raise Problem(404, "NOT_FOUND", "没有此接口。")
                saving = tail == ["packages"]
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "需要一个有效的请求长度。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(8)
                    body = self._read_json(max_bytes=LOCAL_BODY_BYTES, strict=True)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取本机资料请求超时。") from None
                finally:
                    self.connection.settimeout(timeout)
                keys = {"raw", "authorized"} | ({"expected_sha256", "expected_report_sha256"} if saving else set())
                if (set(body) != keys or body.get("authorized") is not True
                        or not isinstance(body.get("raw"), str)):
                    raise Problem(422, "LOCAL_DATA_INVALID", "需要选择有权使用的 UTF-8 JSON 资料包。")
                raw = body["raw"].encode("utf-8")
                if not 0 < len(raw) <= LOCAL_INPUT_BYTES:
                    raise Problem(413, "BODY_TOO_LARGE", "单个文件须在 128 KiB 以内。")
                if saving and not all(isinstance(body[k], str) and re.fullmatch(r"[a-f0-9]{64}", body[k])
                                      for k in ("expected_sha256", "expected_report_sha256")):
                    raise Problem(409, "LOCAL_DATA_PREVIEW_STALE", "请重新预览，再保存。")
                pack = parse_pack(raw, authorized=True)
                report = preview_report(pack)
                if not saving:
                    return 200, {**report, "preview_sha256": report_digest(report)}
                result = local_data.save(LOCAL_SCOPE, pack, report, sha256(raw).hexdigest(),
                                         expected_sha256=body["expected_sha256"],
                                         expected_report_sha256=body["expected_report_sha256"])
                return (200 if result["reused"] else 201), result
            except PackError as exc:
                row = f"第 {exc.row} 条：" if isinstance(exc.row, int) else ""
                raise Problem(422, "LOCAL_DATA_INVALID", f"{row}资料格式不符（{exc.code}）。") from None
            except LocalPackError as exc:
                errors = {
                    "LOCAL_DATA_UNAVAILABLE": (404, "找不到可读取的原资料，或资料校验未通过。"),
                    "LOCAL_DATA_PREVIEW_STALE": (409, "资料或预览已经变化，请重新选择文件并预览。"),
                    "LOCAL_DATA_CONFLICT": (409, "本机已有与本次保存冲突的资料。"),
                    "LOCAL_DATA_LIMIT": (409, "本机已保存 25 份资料或超过存储限额。"),
                    "LOCAL_DATA_INVALID": (422, "资料格式无效。"),
                }
                status, message = errors.get(exc.code, errors["LOCAL_DATA_INVALID"])
                raise Problem(status, exc.code if exc.code in errors else "LOCAL_DATA_INVALID", message) from None

        def _route(self, method, path, qs):
            parts = path.strip("/").split("/")
            if parts[:2] != ["api", "v1"]:
                raise Problem(404, "NOT_FOUND", "没有此接口。")
            tail = parts[2:]
            if market_overview and tail in (["market-cache"], ["market-cache-interest"]):
                if qs or self.headers.get("X-BP-Local") != "1":
                    raise Problem(403, "LOCAL_ONLY", "仅限本机工作台。")
                if tail == ["market-cache"]:
                    if method != "GET":
                        raise Problem(405, "METHOD_NOT_ALLOWED", "仅支持读取本机快照。")
                    return 200, market_overview.view()
                if method != "POST" or self.headers.get("Origin", "").lower() != f"http://{self.headers.get('Host','').lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "仅限同源本机工作台。")
                if len(self.headers.get_all("Content-Length", []))!=1 or self.headers.get("Transfer-Encoding"):
                    raise Problem(400,"INVALID_BODY","Invalid request framing")
                timeout=self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    return 200, market_overview.interest(self._read_json(strict=True, max_bytes=512))
                except TimeoutError:
                    raise Problem(408,"INVALID_BODY","Request timeout") from None
                except (ValueError, TypeError):
                    raise Problem(422, "MARKET_SCOPE_INVALID", "行情范围无效。") from None
                finally:self.connection.settimeout(timeout)
            if watch_quotes and tail == ["watch-quotes"]:
                if method != "GET" or qs or self.headers.get("X-BP-Local") != "1":
                    raise Problem(403, "LOCAL_ONLY", "仅限本机工作台。")
                return 200, watch_quotes.view()
            if tail in (["live", "detail-cache"], ["live", "detail"]):
                # The legacy route is a local-only alias, never another producer.
                if not cache or method != "POST" or qs or self.headers.get("X-BP-Local") != "1" or self.headers.get("Origin", "").lower() != f"http://{self.headers.get('Host','').lower()}":
                    raise Problem(403, "LOCAL_ONLY", "本机同源工作台。")
                if len(self.headers.get_all("Content-Length", [])) != 1 or self.headers.get("Transfer-Encoding"):
                    raise Problem(400, "INVALID_BODY", "需要一个有效的请求长度。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    return 200, cache.detail_view(self._read_json(strict=True,max_bytes=512))
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取请求超时。") from None
                except LiveError as exc:
                    status, code = {
                        "LIVE_INVALID_ACTION": (422, "DETAIL_SCOPE_INVALID"),
                        "OKX_READ_NOT_CONFIGURED": (403, "DETAIL_AUTH_REQUIRED"),
                        "LIVE_PROVIDER_LIMITED": (429, "DETAIL_CAPACITY"),
                    }.get(exc.code, (503, "DETAIL_UNAVAILABLE"))
                    raise Problem(status, code, "明细范围或读取授权不可用。") from None
                finally:
                    self.connection.settimeout(timeout)
            if cache and tail in (["live", "snapshots"], ["ledger", "snapshot"]):
                if method != "GET" or qs or self.headers.get("X-BP-Local") != "1":
                    raise Problem(403, "LOCAL_ONLY", "仅限本机工作台。")
                if tail[0] == "live":
                    return 200, cache.overview()
                with cache.lock:
                    cache.reconcile()
                    return 200, {**ledger.status(), **cache.ledger_view()}
            if tail == ["research-studio"]:
                if not desktop_only:
                    raise Problem(404, "NOT_FOUND", "仅限桌面版。")
                if method != "POST" or urlsplit(self.path).query:
                    raise Problem(405, "METHOD_NOT_ALLOWED", "仅支持无参数的 POST。")
                if (self.headers.get_all("X-BeyondPrice-Desktop") != ["1"]
                        or self.headers.get("Origin", "").lower() != "http://" + self.headers.get("Host", "").lower()):
                    raise Problem(403, "CROSS_ORIGIN", "请在本机研报工作台操作。")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "缺少请求长度。")
                if not studio.slots.acquire(blocking=False):
                    raise Problem(429, "STUDIO_BUSY", "研报工作台忙，请稍后重试。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(12)
                    body = self._read_json(strict=True, max_bytes=24 * 1024 * 1024)
                    self.connection.settimeout(timeout)
                    if body.get("action") != "sec_import" and int(self.headers["Content-Length"]) > 256 * 1024:
                        raise Problem(413, "BODY_TOO_LARGE", "研究输入超过上限。")
                    return 200, studio.apply(body)
                except StudioError as exc:
                    raise Problem(exc.status, "STUDIO_INVALID", str(exc)) from None
                except ResearchProblem as exc:
                    raise Problem(exc.status, exc.code, "模型未返回可保存的报告，请检查配置、用量或历史记录。不会自动重新发送。") from None
                except (ArithmeticError, TypeError, ValueError, RecursionError):
                    raise Problem(422, "STUDIO_INVALID", "请核对行业、历史数据及假设的格式和范围。") from None
                except TimeoutError:
                    raise Problem(408, "STUDIO_TIMEOUT", "请求超时，未自动重试。") from None
                finally:
                    self.connection.settimeout(timeout)
                    studio.slots.release()
            stream_route = desktop_only and tail[:2] == ["ai-voice", "stream"]
            if desktop_only and not stream_route and tail not in (
                ["workspace"], ["notifications"], ["market-alerts"], ["factors"], ["factors", "validate"], ["factors", "mine"], ["factors", "composite"], ["factors", "correlate"], ["factors", "delete"], ["ai-research"], ["ai-research", "turn"], ["ai-research", "conversation"], ["ai-research", "history"], ["ai-research", "review"], ["ai-research", "intent"], ["ai-research", "capabilities"], ["ai-attachments"], ["ai-voice", "status"], ["ai-voice", "transcribe"], ["index-quotes"], ["index-daily"], ["global-context"], ["ledger", "status"], ["ledger", "authorize"], ["ledger", "read"], ["models", "settings"], ["models", "usage"], ["health"], ["ready"], ["filing-version"], ["ticker-search"], ["ticker-labels"], ["live", "settings"], ["live", "accounts"], ["live", "detail"], ["live", "status"], ["live", "query"],
            ):
                raise Problem(404, "NOT_FOUND", "没有此接口。")
            if stream_route:
                if qs or method != "POST":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "此语音操作只支持本机 POST 请求。")
                host = self.headers.get("Host", "")
                if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请从本机投研页面发起语音转写。")
                start = tail == ["ai-voice", "stream", "start"]
                if not start and (len(tail) != 4 or tail[-1] not in {"chunk", "finish", "cancel"}):
                    raise Problem(404, "NOT_FOUND", "没有此语音操作。")
                action = "start" if start else tail[-1]
                lengths = self.headers.get_all("Content-Length", [])
                lengths = lengths or (["0"] if action in {"finish", "cancel"} else [])
                size = lengths[0] if len(lengths) == 1 else ""
                if not size.isascii() or not size.isdecimal() or len(size) > 6:
                    raise Problem(400, "INVALID_BODY", "语音请求缺少有效长度。")
                size = int(size)
                timeout = self.connection.gettimeout()
                try:
                    if start:
                        self.connection.settimeout(5)
                        if self._read_json(strict=True, max_bytes=64):
                            raise Problem(422, "INVALID_BODY", "启动转写无需附加参数。")
                        self.connection.settimeout(timeout)
                        return 200, online_voice.start()
                    if action == "chunk":
                        if self.headers.get_all("Content-Type", []) != ["application/octet-stream"]:
                            raise Problem(415, "VOICE_INVALID_AUDIO", "只支持本机 PCM 录音片段。")
                        if not 0 < size <= STREAM_MAX_CHUNK_BYTES or size % 2:
                            raise Problem(413, "VOICE_INVALID_AUDIO", "录音片段超过允许大小或长度无效。")
                        if not voice_ingest.acquire(blocking=False):
                            raise Problem(429, "VOICE_BUSY", "已有语音正在读取。")
                        try:
                            started = perf_counter_ns()
                            pcm = bytearray()
                            while len(pcm) < size:
                                remaining = 5 - (perf_counter_ns() - started) / 1_000_000_000
                                if remaining <= 0:
                                    raise TimeoutError()
                                self.connection.settimeout(remaining)
                                part = self.rfile.read1(size - len(pcm))
                                if not part:
                                    break
                                pcm.extend(part)
                            self.connection.settimeout(timeout)
                            if len(pcm) != size:
                                raise Problem(400, "VOICE_INVALID_AUDIO", "录音片段不完整。")
                            return 200, online_voice.chunk(tail[2], bytes(pcm))
                        finally:
                            voice_ingest.release()
                    if size:
                        raise Problem(422, "INVALID_BODY", "结束转写无需附加内容。")
                    return 200, (online_voice.finish(tail[2]) if action == "finish" else online_voice.cancel(tail[2]))
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取录音超时。") from None
                except VoiceError as exc:
                    raise Problem(exc.status, exc.code, "语音转写未完成。") from None
                finally:
                    self.connection.settimeout(timeout)
            if desktop_only and tail in (["ai-voice", "status"], ["ai-voice", "transcribe"]):
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "语音接口不接收查询参数。")
                if tail[-1] == "status" and method == "GET":
                    return 200, {**local_voice.status(), **online_voice.status()}
                if tail[-1] != "transcribe" or method != "POST":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "不支持此语音请求。")
                host = self.headers.get("Host", "")
                if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请从本机投研页面发起语音转写。")
                lengths = self.headers.get_all("Content-Length", [])
                size = lengths[0] if len(lengths) == 1 else ""
                if not size.isascii() or not size.isdecimal() or len(size) > 7:
                    raise Problem(400, "INVALID_BODY", "语音请求缺少有效长度。")
                if self.headers.get_all("Content-Type", []) != ["audio/wav"]:
                    raise Problem(415, "VOICE_INVALID_WAV", "仅支持本机 WAV 录音。")
                size = int(size)
                if not 44 < size <= MAX_WAV_BYTES:
                    raise Problem(413, "VOICE_INVALID_WAV", "录音超过允许的大小或为空。")
                if not voice_ingest.acquire(blocking=False):
                    raise Problem(429, "VOICE_BUSY", "已有语音正在转写。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(10)
                    raw = self.rfile.read(size)
                    self.connection.settimeout(timeout)
                    if len(raw) != size:
                        raise Problem(400, "VOICE_INVALID_WAV", "录音不完整。")
                    return 200, local_voice.transcribe(raw)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取录音超时。") from None
                except VoiceError as exc:
                    raise Problem(exc.status, exc.code, "本机转写未完成。") from None
                finally:
                    self.connection.settimeout(timeout)
                    voice_ingest.release()
            if tail == ["ai-research", "turn"] and desktop_only:
                try:
                    if method != "GET" or qs.keys() != {"turn_id"} or len(qs["turn_id"]) != 1:
                        raise ResearchProblem(422, "AI_RESEARCH_INVALID")
                    return 200, ai_research.turn_status(qs["turn_id"][0])
                except ResearchProblem as exc:
                    raise Problem(exc.status, exc.code, "未能读取投研请求状态。") from None
            if tail == ["ai-research", "conversation"] and desktop_only:
                try:
                    if method != "GET" or qs.keys() != {"tail_id"} or len(qs["tail_id"]) != 1:
                        raise ResearchProblem(422, "AI_RESEARCH_INVALID")
                    return 200, ai_research.conversation(qs["tail_id"][0])
                except ResearchProblem as exc:
                    raise Problem(exc.status, exc.code, "未能读取投研对话。") from None
            if tail == ["ai-research", "history"] and desktop_only:
                if method != "GET" or qs not in ({}, {"saved": ["1"]}):
                    raise Problem(422, "AI_RESEARCH_INVALID", "只支持读取本机历史。")
                return 200, ai_research.recent_conversations(saved_only=bool(qs))
            if tail == ["ai-research", "intent"] and desktop_only:
                if method != "POST" or qs:
                    raise Problem(422, "AI_RESEARCH_INVALID", "请通过本机对话识别研究对象。")
                host = self.headers.get("Host", "")
                if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请从本机对话发起识别。")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "需要一个有效请求长度。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    data = self._read_json(strict=True, max_bytes=4096)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取请求超时。") from None
                finally:
                    self.connection.settimeout(timeout)
                if (not {"question", "hint"} <= data.keys() <= {"question", "hint", "report_tools", "agent_auto"}
                        or not isinstance(data["question"], str) or not 0 < len(data["question"]) <= 500
                        or (data["hint"] is not None and not isinstance(data["hint"], str))
                        or type(data.get("report_tools", False)) is not bool or type(data.get("agent_auto", False)) is not bool):
                    raise Problem(422, "AI_RESEARCH_INVALID", "研究问题格式不正确。")
                def intent_reply(value):
                    if data.get("agent_auto"):
                        from .agent_research import recommend_agent_mode
                        value = {**value, "agent_recommendation": recommend_agent_mode(data["question"], value)}
                    return 200, value
                if data.get("report_tools"):
                    usa = report_scope(data["question"], data["hint"], allow_macro=False)
                    if usa is not None:
                        if usa["status"] == "us_report" and known_ashare_report(data["question"]):
                            return intent_reply({"status": "ambiguous", "reason": "report_asset_limit"})
                        return intent_reply(usa)
                    known = known_ashare_report(data["question"])
                    if known is not None:
                        return intent_reply(known)
                resolved = resolve_intent(data["question"], data["hint"], live.search_stocks)
                if data.get("report_tools") and resolved.get("status") == "unresolved":
                    macro = report_scope(data["question"], data["hint"])
                    if macro is not None:
                        return intent_reply(macro)
                return intent_reply(resolved)
            if tail == ["ai-research", "capabilities"] and desktop_only:
                if method != "GET" or qs:
                    raise Problem(422, "AI_RESEARCH_INVALID", "Invalid capabilities request")
                from .agent_research import harness_available, MAX_ROUNDS, MAX_TOOLS, MAX_INPUT_BUDGET
                return 200, {"fast": True, "standard": True, "deep": harness_available(),
                             "max_planning_rounds": MAX_ROUNDS, "max_tools": MAX_TOOLS,
                             "max_input_units": MAX_INPUT_BUDGET, "currency_budget": False}
            if tail == ["ai-research", "review"] and desktop_only:
                if method != "POST" or qs:
                    raise Problem(422, "AI_RESEARCH_INVALID", "只支持更新本机复盘保存状态。")
                host = self.headers.get("Host", "")
                if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请从本机对话更新复盘。")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "需要一个有效请求长度。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    data = self._read_json(strict=True, max_bytes=512)
                    self.connection.settimeout(timeout)
                    return 200, ai_research.save_review(data)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取请求超时。") from None
                except ResearchProblem as exc:
                    raise Problem(exc.status, exc.code, "未更新复盘保存状态。") from None
                finally:
                    self.connection.settimeout(timeout)
            if tail == ["ai-attachments"] and desktop_only:
                if method != "POST" or qs:
                    raise Problem(422, "AI_ATTACHMENT_INVALID", "附件仅支持本机上传和移除。")
                host = self.headers.get("Host", "")
                if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请从本机投研界面添加附件。")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "需要一个有效请求长度。")
                if not ai_attachments.ingest.acquire(blocking=False):
                    raise Problem(429, "AI_ATTACHMENT_LIMIT", "附件请求过多。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(6)
                    return 200, ai_attachments.apply(self._read_json(strict=True, max_bytes=ATTACHMENT_BODY))
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取附件超时。") from None
                except ResearchProblem as exc:
                    raise Problem(exc.status, exc.code, "未能添加附件。") from None
                finally:
                    self.connection.settimeout(timeout)
                    ai_attachments.ingest.release()
            if tail[:1] == ["factors"] and factor_pool is not None:
                try:
                    if tail == ["factors"] and method == "GET" and not qs:
                        return 200, factor_pool.list_factors()
                    if method != "POST" or qs:
                        raise Problem(405, "METHOD_NOT_ALLOWED", "不支持此因子操作。")
                    host = self.headers.get("Host", "")
                    if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                        raise Problem(403, "CROSS_ORIGIN", "请从本机策略页面发起操作。")
                    body = self._read_json(strict=True, max_bytes=8192)
                    fields = {
                        "factors": {"code", "name", "category", "direction", "expression", "hypothesis"},
                        "validate": {"code", "symbol", "horizon"},
                        "composite": {"code", "name", "symbol", "horizon", "hypothesis", "components", "weight_mode"},
                        "correlate": {"codes", "symbol"},
                        "delete": {"code"},
                        "mine": {"symbol", "horizon"},
                    }
                    if "profile_id" in body:
                        raise FactorError(403, "FACTOR_MODEL_DISABLED", "因子模型调用已禁用。")
                    if (set(body) - fields[tail[-1]] or any(
                            not isinstance(value, str) or not value.strip()
                            for key, value in body.items()
                            if key not in {"components", "codes", "direction", "horizon", "category", "hypothesis"})
                            or any(not isinstance(body.get(k, ""), str) for k in ("category", "hypothesis"))
                            or (tail[-1] in ("mine", "validate", "correlate") and "symbol" not in body)):
                        raise FactorError(422, "FACTOR_INVALID", "请核对因子参数。")
                    if tail == ["factors"]:
                        return 200, factor_pool.create_single(body)
                    if tail == ["factors", "composite"]:
                        return 200, factor_pool.create_composite(body)
                    if tail == ["factors", "validate"]:
                        return 200, factor_pool.validate_factor(
                            str(body.get("code") or ""),
                            str(body.get("symbol") or "600000.SH"),
                            horizon=body.get("horizon", 5),
                        )
                    if tail == ["factors", "correlate"]:
                        return 200, factor_pool.correlation_matrix(
                            body.get("codes") or [],
                            str(body.get("symbol") or "600000.SH"),
                        )
                    if tail == ["factors", "delete"]:
                        return 200, factor_pool.delete_factor(str(body.get("code") or ""))
                    if tail == ["factors", "mine"]:
                        return 200, factor_pool.mine_templates(
                            symbol=body["symbol"], horizon=body.get("horizon", 5),
                        )
                    raise Problem(404, "NOT_FOUND", "没有此因子接口。")
                except FactorError as exc:
                    raise Problem(exc.status, exc.code, str(exc)) from None
                except (TypeError, ValueError, ArithmeticError):
                    raise Problem(422, "FACTOR_INVALID", "请核对因子参数。") from None
            if tail == ["ai-research"] and desktop_only:
                try:
                    if method == "GET":
                        if qs.keys() != {"symbol"} or len(qs["symbol"]) != 1:
                            raise ResearchProblem(422, "AI_RESEARCH_INVALID")
                        return 200, ai_research.history(qs["symbol"][0])
                    if method != "POST" or qs:
                        raise ResearchProblem(422, "AI_RESEARCH_INVALID")
                    request = self._read_research_request()
                    result = self._run_research(request)
                    if result.get("state") == "pending":
                        return 202, result
                    self._correlate({"run_id": result["item"]["id"]})
                    return 200, result
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "读取请求超时。") from None
                except ResearchProblem as exc:
                    raise Problem(exc.status, exc.code, "未生成投研报告。") from None
            if tail in (["notifications"], ["market-alerts"]) and desktop_only:
                service = notifications if tail[0] == "notifications" else market_alerts
                if qs or self.headers.get_all("X-BP-Local", []) != ["1"]:
                    raise Problem(403, "LOCAL_ONLY", "Notifications require the local workbench.")
                if method == "GET":
                    return 200, service.status()
                if method != "POST":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "Notifications support GET and POST.")
                if self.headers.get("Origin", "").lower() != f"http://{self.headers.get('Host', '').lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "Notifications require the local Origin.")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "Expected one Content-Length header.")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    body = self._read_json(max_bytes=2048, strict=True)
                    return 200, service.apply(body)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "Notification request timed out.") from None
                except (NotificationError, MarketAlertError) as exc:
                    raise Problem(exc.status, exc.code, "Notification settings not changed.") from None
                except VaultError:
                    raise Problem(409, "IM_VAULT_LOCKED", "Notification credentials unavailable.") from None
                finally:
                    self.connection.settimeout(timeout)
            if tail == ["workspace"] and desktop_only:
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "Workspace does not accept query parameters.")
                if method == "GET":
                    return 200, workspace.get()
                if method != "POST":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "Workspace supports GET and POST.")
                if self.headers.get("Origin", "").lower() != f"http://{self.headers.get('Host', '').lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "Workspace writes require the local Origin.")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "Expected one Content-Length header.")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(8)
                    body = self._read_json(max_bytes=2 * WORKSPACE_BYTES, strict=True)
                    if body.keys() != {"version", "changes"} or type(body["version"]) is not int or body["version"] != 1:
                        raise WorkspaceInvalid()
                    result = workspace.write(body["changes"])
                    if watch_quotes is not None and "watch" in body["changes"]:
                        try:
                            watch_quotes.reconcile()
                        except (ValueError, sqlite3.Error):
                            pass  # Workspace already committed; cache never changes write success.
                    if market_alerts is not None and "watch" in body["changes"]:
                        try:
                            market_alerts.reconcile_watch(set(result["sections"]["watch"]["value"]["symbols"]))
                        except (sqlite3.Error, ValueError):
                            # Watchlist remains saved; dispatch and evaluation recheck membership.
                            pass
                    return 200, result
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "Workspace request timed out.") from None
                except WorkspaceInvalid:
                    raise Problem(422, "WORKSPACE_INVALID", "Workspace format or size is invalid.") from None
                except WorkspaceConflict:
                    raise Problem(409, "WORKSPACE_CONFLICT", "Workspace was changed in another window.") from None
                finally:
                    self.connection.settimeout(timeout)
            if tail in (["index-quotes"], ["index-daily"]):
                if not desktop_only:
                    raise Problem(404, "NOT_FOUND", "指数行情目前仅用于本机桌面版。")
                if method != "GET":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "指数仅支持读取。")
                is_daily = tail[0] == "index-daily"
                if (is_daily and (set(qs) != {"symbol"} or len(qs["symbol"]) != 1)) or (not is_daily and qs):
                    raise Problem(400, "UNEXPECTED_QUERY", "需要一个已接入的指数代码。")
                try:
                    return 200, live.index_quotes(qs["symbol"][0] if is_daily else None)
                except (LiveError, HiThinkError) as exc:
                    states = {"HITHINK_NOT_CONFIGURED": 503, "HITHINK_INVALID_SCOPE": 422,
                              "HITHINK_NOT_AUTHORIZED": 403, "HITHINK_RATE_LIMIT": 429,
                              "HITHINK_NO_DATA": 404, "HITHINK_UNAVAILABLE": 503,
                              "LIVE_SETTINGS_CHANGED": 409}
                    status = states.get(exc.code, 502)
                    raise Problem(status, exc.code, "无法确认指数行情。", status in (429, 502, 503)) from None
            if tail == ["global-context"]:
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "全球宏观接口不接受查询参数。")
                if method != "GET":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "全球宏观仅支持读取。")
                if not desktop_only:
                    raise Problem(404, "NOT_FOUND", "全球宏观仅在本机桌面版启用。")
                return 200, global_context.read()
            if tail in (["ledger", "status"], ["ledger", "authorize"], ["ledger", "read"]):
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "账本接口不接受查询参数。")
                if tail[-1] == "status" and method == "GET":
                    return 200, {**ledger.status(), **(ledger_oauth.status() if ledger_oauth else {})}
                if tail[-1] not in {"read", "authorize"} or method != "POST":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "不支持账本操作。")
                origin, host = self.headers.get("Origin", ""), self.headers.get("Host", "")
                if not origin or origin.lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请在本机账户连接页操作。")
                if len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Problem(400, "INVALID_BODY", "需要一个有效的请求长度。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    body = self._read_json(strict=True, max_bytes=512)
                    if tail[-1] == "authorize":
                        if body != {}:
                            raise Problem(422, "LEDGER_INVALID", "授权请求格式不正确。")
                        if not ledger_oauth:
                            raise Problem(503, "LEDGER_NOT_CONFIGURED", "授权仅可在本机工作台发起。")
                        return 200, ledger_oauth.start()
                    if cache and isinstance(body, dict) and body.get("action") in ("open", "switch", "report", "resume"):
                        return 200, cache.ledger_action(body)
                    if cache and body in ({"action": "forget"}, {"action": "disconnect"}):
                        cache.choose(body)
                        return 200, ledger.status()
                    if cache and isinstance(body, dict) and body.get("action") == "positions":
                        return 200, cache.choose(body)
                    return 200, ledger.read(body)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "本机账本请求超时。") from None
                except LedgerError as exc:
                    statuses = {"LEDGER_INVALID": 422, "LEDGER_NOT_CONFIGURED": 503,
                                "LEDGER_AUTH_REQUIRED": 503, "LEDGER_SELECTION_EXPIRED": 409,
                                "LEDGER_LIMITED": 429, "LEDGER_UNAVAILABLE": 502,
                                "LEDGER_BAD_RESPONSE": 502}
                    raise Problem(statuses.get(exc.code, 502), exc.code, "无法完成同花顺账本读取。") from None
                finally:
                    self.connection.settimeout(timeout)
            if tail in (["models", "settings"], ["models", "usage"]):
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "模型设置与用量不接受查询参数。")
                if method == "GET":
                    return 200, models.status() if tail[-1] == "settings" else models.usage()
                if method != "POST" or tail[-1] != "settings":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "不支持此模型操作。")
                host = self.headers.get("Host", "")
                if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                    raise Problem(403, "CROSS_ORIGIN", "请在本机设置页操作。")
                timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(5)
                    settings = self._read_json(strict=True, max_bytes=4096)
                    return 200, models.configure(settings)
                except TimeoutError:
                    raise Problem(408, "INVALID_BODY", "本机设置请求超时。") from None
                except ModelSettingsError:
                    raise Problem(422, "MODEL_SETTINGS_INVALID", "模型配置格式无效。") from None
                finally:
                    self.connection.settimeout(timeout)
            if tail in (["ticker-search"], ["ticker-labels"]):
                if method != "POST":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "标的搜索使用本机搜索表单。")
                if qs or not self.headers.get("Origin"):
                    raise Problem(400, "INVALID_REQUEST", "请使用本机标的搜索表单。")
                data = self._read_json(strict=True, max_bytes=512)
                labels = tail == ["ticker-labels"]
                key, kind = ("symbols", list) if labels else ("query", str)
                if set(data) != {key} or not isinstance(data[key], kind):
                    raise Problem(422, "INVALID_REQUEST", "请输入股票代码或名称。")
                try:
                    return 200, live.ticker_labels(data[key]) if labels else live.search_stocks(data[key])
                except (LiveError, HiThinkError) as exc:
                    status = {"HITHINK_INVALID_SCOPE": 422, "HITHINK_NOT_CONFIGURED": 503,
                              "HITHINK_RATE_LIMIT": 429, "HITHINK_NOT_AUTHORIZED": 403,
                              "LIVE_SETTINGS_CHANGED": 409}.get(exc.code, 502)
                    raise Problem(status, exc.code, "标的搜索暂时无法返回结果。", status in (429, 502)) from None
            if tail == ["filing-version"]:
                if method != "GET":
                    raise Problem(405, "METHOD_NOT_ALLOWED", "披露版本只支持读取。")
                if set(qs) != {"symbol", "as_of"} or any(len(v) != 1 for v in qs.values()):
                    raise Problem(422, "INVALID_REQUEST", "需要一个标的和一个截止日期。")
                try:
                    return 200, filing_version(qs["symbol"][0], qs["as_of"][0])
                except ValueError:
                    raise Problem(422, "INVALID_REQUEST", "标的或截止日期无效。") from None
            if tail in (["live", "settings"], ["live", "accounts"]):
                accounts = tail[1] == "accounts"
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "设置接口不接受查询参数。")
                if method == "GET":
                    return 200, (live.accounts() if accounts else live.settings())
                if method == "POST":
                    origin = self.headers.get("Origin", "")
                    host = self.headers.get("Host", "")
                    if not origin or origin.lower() != f"http://{host.lower()}":
                        raise Problem(403, "CROSS_ORIGIN", "请在本机工作台的设置页操作。")
                    if len(self.headers.get_all("Content-Length", [])) != 1:
                        raise Problem(400, "INVALID_BODY", "需要一个有效的请求长度。")
                    timeout = self.connection.gettimeout()
                    try:
                        self.connection.settimeout(5)
                        body = self._read_json(strict=True, max_bytes=4096)
                        if cache and accounts:
                            with cache.lock:
                                result = live.configure_account(body)
                                cache.reconcile()
                                return 200, result
                        return 200, (live.configure_account(body) if accounts else live.configure(body))
                    except TimeoutError:
                        raise Problem(408, "INVALID_BODY", "本机设置请求超时。") from None
                    except LiveError:
                        raise Problem(422, "LIVE_SETTINGS_INVALID", "配置格式或权限类型无效。不会显示凭据。") from None
                    finally:
                        self.connection.settimeout(timeout)
                raise Problem(405, "METHOD_NOT_ALLOWED", "不支持此设置操作。")
            if tail == ["live", "status"] and method == "GET":
                return 200, live.status()
            if tail == ["live", "query"] and method == "POST":
                if qs:
                    raise Problem(400, "UNEXPECTED_QUERY", "实时接口不接受查询参数。")
                body = self._read_json(strict=True)
                action = body.get("action")
                symbol_actions = {"a_quote", "a_daily", "a_baostock_daily"} | COMPANY_ACTIONS | (RESEARCH_ACTIONS - {"a_sectors"})
                if (not isinstance(action, str) or set(body) !=
                        ({"action", "symbol"} if action in symbol_actions else {"action", "account_id"} if action == "okx_balance" and "account_id" in body
                         else {"action"})):
                    raise Problem(422, "LIVE_INVALID_ACTION", "没有这个只读查询。")
                account_id = body.get("account_id")
                if "account_id" in body:
                    host = self.headers.get("Host", "")
                    if self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                        raise Problem(403, "CROSS_ORIGIN", "请在本机账户连接页操作。")
                    if not isinstance(account_id, str) or len(account_id) > 32 or not account_id:
                        raise Problem(422, "LIVE_INVALID_ACTION", "账户标识无效。")
                public_market = action in ({"a_quote", "a_daily", "btc_spot", "btc_spot_1m", "btc_ticker", "btc_derivatives", "a_baostock_daily"} | COMPANY_ACTIONS | RESEARCH_ACTIONS)
                if public_market:
                    self._op_ids.update(market_action=action, market_quality="failure")
                try:
                    if cache and action == "okx_balance" and account_id:
                        result = cache.balance(account_id, cache.accounts().get(account_id, {}).get("version"))
                    else:
                        result = live.query(action, body.get("symbol"), account_id=account_id)
                    if public_market:
                        quality = ("failure" if result.get("status") == "unavailable" else
                                   "partial" if result.get("status") == "partial" else
                                   "last_good" if result.get("stale") is True else
                                   "no_quote" if result.get("quote_state") == "no_quote" else
                                   "old" if result.get("freshness") == "stale" else
                                   "standby" if result.get("fallback_source") == "provider_failover" else
                                   "gap" if result.get("gaps") else "returned")
                        self._op_ids.update(market_quality=quality, market_endpoint=result.get("provider_endpoint"),
                                            market_source=result.get("source"),
                                            market_switch_reason=(result.get("fallback_reason")
                                                                  if quality == "standby" else None))
                    if market_alerts is not None and action in {"a_quote", "btc_ticker"} and (
                        self.headers.get("Origin", "").lower() == f"http://{self.headers.get('Host', '').lower()}"
                    ):
                        try:
                            market_alerts.observe(action, body.get("symbol"), result)
                        except (sqlite3.Error, ValueError, TypeError):
                            # Optional alert evaluation cannot discard an authorized quote.
                            result = {**result, "market_alert_check": "unavailable"}
                    return 200, result
                except (LiveError, HiThinkError, OKXPublicError, OKXAccountError, BaoStockDailyError) as exc:
                    descriptions = {
                        "PUBLIC_ASHARE_NOT_ENABLED": (403, "未授权或未启用 A 股公开备源。"),
                        "BAOSTOCK_DAILY_UNAVAILABLE": (404, "没有当前标的的 BaoStock 日线文件。"),
                        "BAOSTOCK_DAILY_STALE": (410, "本机 BaoStock 日线取数超过三天，请更新文件。"),
                        "BAOSTOCK_DAILY_INVALID": (422, "本机 BaoStock 文件未通过标的、日期或不复权口径校验。"),
                        "HITHINK_NOT_CONFIGURED": (503, "没有配置同花顺行情密钥。"),
                        "HITHINK_NOT_AUTHORIZED": (403, "同花顺拒绝了本次数据授权。"),
                        "HITHINK_INVALID_SCOPE": (422, "A 股标的应使用带交易所后缀的 6 位代码。"),
                        "HITHINK_NO_DATA": (404, "同花顺未返回该范围的数据。"),
                        "HITHINK_RATE_LIMIT": (429, "同花顺限制了请求，请稍后再查。"),
                        "OKX_PUBLIC_NOT_ENABLED": (503, "本机未启用 OKX 公开行情。"),
                        "OKX_READ_NOT_CONFIGURED": (503, "未配置专用 OKX 只读凭据，没有访问真实账户。"),
                        "OKX_ACCOUNT_READ_PERMISSION_REQUIRED": (403, "OKX 未返回 Read 权限，未读取余额。"),
                        "OKX_ACCOUNT_ENVIRONMENT": (403, "站点或环境不匹配"),
                        "OKX_ACCOUNT_IP": (403, "IP 未获此 Key 授权。检查 OKX 的绑定设置和本机实际出网 IP。"),
                        "OKX_ACCOUNT_PASSPHRASE": (403, "OKX 拒绝了 Passphrase。请核对创建 API Key 时设置的 Passphrase。"),
                        "OKX_ACCOUNT_KEY": (403, "OKX 不识别此 API Key，或密钥已失效。请核对站点和密钥状态。"),
                        "OKX_ACCOUNT_SIGNATURE": (403, "OKX 拒绝了签名。请核对 API Key 与 Secret Key 是否配对。"),
                        "OKX_ACCOUNT_CLOCK": (422, "OKX 拒绝了请求时间。请同步本机时间再试。"),
                        "OKX_ACCOUNT_DENIED": (403, "OKX 未批准此账号域名或权限；不会切换域名重试。"),
                        "OKX_ACCOUNT_RATE_LIMIT": (429, "OKX 限制了查询，请稍后再试。"),
                        "LIVE_PROVIDER_REJECTED": (403, "官方接口拒绝该请求；不会尝试绕过限制。"),
                        "LIVE_PROVIDER_LIMITED": (429, "查询太频繁，请稍后重试。"),
                        "LIVE_INVALID_ACTION": (422, "没有这个只读查询。"),
                        "LIVE_SETTINGS_CHANGED": (409, "取数期间配置发生变更，已弃用旧回执。请重试。"),
                    }
                    status, message = descriptions.get(exc.code, (502, "官方接口暂未返回可识别的数据；不会以样例代替。"))
                    raise Problem(status, exc.code, message, status in (429, 502)) from None
            if tail and tail[0] == "local-data":
                return self._local_data(method, tail[1:], qs)
            if method == "GET" and tail == ["health"]:
                return 200, {"status": "ok", "version": "0.1.0", "synthetic": not desktop_only, "scope": "loopback"}
            if method == "GET" and tail == ["ready"]:
                try:
                    if not desktop_only and not worker.thread.is_alive():
                        raise RuntimeError("worker not started")
                    repo.pending(SCOPE, limit=1)
                except Exception:
                    raise Problem(503, "NOT_READY", "本地服务尚未就绪。", True) from None
                return 200, {"status": "ready", "synthetic": not desktop_only}
            if method == "GET" and tail == ["instruments"]:
                return 200, {"instruments": list_instruments(), "synthetic": True}
            if method == "GET" and len(tail) == 2 and tail[0] == "snapshots":
                sid = self._id(tail[1])
                try:
                    stored = repo.snapshot_record(SCOPE, sid, legacy=True)
                    return 200, validate_snapshot(get_snapshot(sid) if stored is None else stored, sid)
                except (DataError, NotFoundError, ValueError):
                    raise Problem(404, "FROZEN_SNAPSHOT_UNAVAILABLE", "找不到可核对的原始资料快照。") from None
            if method == "GET" and tail == ["research-history"]:
                if set(qs) - {"view", "q", "after"} or any(len(values) != 1 for values in qs.values()):
                    raise Problem(400, "UNEXPECTED_QUERY", "历史列表只支持 view、q、after，且不得重复。")
                view = qs.get("view", ["recent"])[0]
                query = qs.get("q", [""])[0]
                cursor = qs.get("after", [None])[0]
                return 200, {**repo.history_page(SCOPE, view, query, cursor), "synthetic": True}
            if method == "POST" and len(tail) == 2 and tail[0] == "research-history":
                record = repo.edit_history(SCOPE, self._id(tail[1]), self._read_json())
                self._correlate(record)
                return 200, {"run": record, "synthetic": True}
            if method == "GET" and tail == ["research-workspace"]:
                known = {item["id"] for item in list_instruments()}
                return 200, {**repo.workspace_runs(SCOPE, known), "synthetic": True}
            if method == "GET" and tail == ["research-runs"]:
                return 200, {"runs": repo.recent_runs(SCOPE), "synthetic": True}
            if method == "POST" and tail == ["research-runs"]:
                return self._new_run()
            if method == "GET" and len(tail) in (2, 3) and tail[0] == "research-runs":
                run = repo.get_run(SCOPE, self._id(tail[1]))
                self._correlate(run)
                save = run.get("result") or {}
                report = save.get("report")
                if len(tail) == 3 and tail[2] == "evidence":
                    return 200, {"run_id": run["run_id"], "evidence": (report or {}).get("evidence", []), "synthetic": True}
                if len(tail) == 2:
                    return 200, {
                        "run_id": run["run_id"], "job_id": run["job_id"], "status": run["status"],
                        "report": report, "error_code": save.get("error_code"), "synthetic": True,
                    }
            if len(tail) in (2, 3) and tail[0] == "jobs":
                job_id = self._id(tail[1])
                if method == "GET" and len(tail) == 2:
                    record = repo.get_job(SCOPE, job_id)
                    self._correlate(record)
                    return 200, {**record, "synthetic": True}
                if len(tail) == 3 and method == "GET" and tail[2] == "events":
                    events = repo.events(SCOPE, job_id, after=qs.get("after", [None])[0])
                    self._correlate({"job_id": job_id})
                    return 200, events
                if len(tail) == 3 and method == "POST" and tail[2] == "cancel":
                    if self._read_json(required=False):
                        raise Problem(422, "UNEXPECTED_FIELDS", "取消请求无需额外字段。")
                    record = repo.request_cancel(SCOPE, job_id)
                    self._correlate(record)
                    return 200, {**record, "synthetic": True}
            raise Problem(404, "NOT_FOUND", "没有此接口。")

        def _new_run(self):
            key = self.headers.get("Idempotency-Key", "")
            if not KEY.fullmatch(key):
                raise Problem(422, "INVALID_IDEMPOTENCY_KEY", "请提供有效的 Idempotency-Key。")
            obj = self._read_json()
            if set(obj) - {"instrument_id", "question", "as_of", "venue"}:
                raise Problem(422, "UNEXPECTED_FIELDS", "请求含不支持的字段。")
            question = obj.get("question")
            instrument = obj.get("instrument_id")
            point = obj.get("as_of")
            venue = obj.get("venue")
            if (not isinstance(question, str) or not question.strip() or len(question.strip()) > 500
                    or any(0xD800 <= ord(ch) <= 0xDFFF for ch in question)):
                raise Problem(422, "INVALID_QUESTION", "问题长度须为 1–500 字。")
            if not isinstance(instrument, str) or not IDENT.fullmatch(instrument):
                raise Problem(422, "INVALID_INSTRUMENT", "无效的研究标的。")
            if point is not None and (not isinstance(point, str) or not 1 <= len(point) <= 64):
                raise Problem(422, "INVALID_AS_OF", "资料时点须为带时区的 ISO 时间。")
            if venue is not None and (not isinstance(venue, str) or not IDENT.fullmatch(venue)):
                raise Problem(422, "INVALID_SCOPE", "无效的研究场所。")
            point = normalize_cutoff(point)
            receipt = repo.create(SCOPE, key, {
                "instrument_id": instrument,
                "question": question.strip(),
                "as_of": point,
                "venue": venue,
            }, exclusive_instrument=True,
                snapshot_factory=lambda: resolve_context(instrument, point, venue=venue))
            self._correlate(receipt)
            worker.wake.set()
            return 202, {**receipt, "synthetic": True}

        @staticmethod
        def _id(value):
            if not IDENT.fullmatch(value):
                raise Problem(422, "INVALID_IDENTIFIER", "记录标识格式不正确。")
            return value

        def _static(self, path, head):
            if desktop_only and path == "/workbench/research-studio.html":
                try:
                    draft = parse_qs(urlsplit(self.path).query, max_num_fields=8, keep_blank_values=True).get("draft", [])
                except ValueError:
                    draft = []
                query = "?research_draft=" + draft[0] if len(draft) == 1 and re.fullmatch(r"[0-9a-f]{32}", draft[0]) else ""
                self._reply(302, "text/plain; charset=utf-8", b"", head=head, location="/workbench/" + query)
                return
            if desktop_only:
                if path in {"/", "/index.html", "/research", "/workbench", "/workbench/", "/workbench/index.html"}:
                    rel = "workbench/index.html"
                elif path in DESKTOP_ASSETS:
                    rel = path.removeprefix("/")
                else:
                    raise Problem(404, "NOT_FOUND", "没有此页面。")
            elif path in {"/", "/workbench", "/workbench/"}:
                rel = "workbench/index.html"
                if path == "/" and not (static_root / rel).is_file():
                    rel = "index.html"
            elif path == "/research":
                rel = "index.html"
            else:
                rel = path.removeprefix("/")
            if "\\" in rel or any(part in {"", ".", ".."} or part.startswith(".") for part in rel.split("/")):
                raise Problem(404, "NOT_FOUND", "没有此页面。")
            file = (static_root / rel).resolve()
            if not file.is_relative_to(static_root) or file.suffix.lower() not in STATIC or not file.is_file():
                raise Problem(404, "NOT_FOUND", "没有此页面。")
            self._reply(200, STATIC[file.suffix.lower()], file.read_bytes(), head=head)

        def _error(self, status, code, message, retryable=False):
            self._op_code = code
            self._json(status, {"code": code, "message": message, "retryable": retryable, "request_id": self.request_id})

        def _read_research_request(self):
            host = self.headers.get("Host", "")
            if not host or self.headers.get("Origin", "").lower() != f"http://{host.lower()}":
                raise Problem(403, "CROSS_ORIGIN", "请从本机研究界面发起分析。")
            if len(self.headers.get_all("Content-Length", [])) != 1:
                raise Problem(400, "INVALID_BODY", "需要一个有效请求长度。")
            timeout = self.connection.gettimeout()
            try:
                self.connection.settimeout(5)
                data = self._read_json(strict=True, max_bytes=4096)
            except TimeoutError:
                raise Problem(408, "INVALID_BODY", "读取请求超时。") from None
            finally:
                self.connection.settimeout(timeout)
            turn_id = data.get("turn_id")
            if isinstance(turn_id, str) and re.fullmatch(r"[0-9a-f]{32}", turn_id):
                self._correlate({"run_id": turn_id})
            return data

        def _run_research(self, request, *, stream=None):
            if "research_draft_id" not in request and "research_consent" not in request:
                # Quick and standard explicit modes may resolve an international issuer or macro query
                # without invoking the legacy deep-report path or a second provider request.
                if (request.get("agent_mode") in ("fast", "standard") and request.get("mode", "brief") == "brief"
                        and request.get("symbol") == "GENERAL"):
                    resolved = report_scope(request.get("question"), None)
                    if resolved and resolved["status"] in ("us_report", "macro_report") and not known_ashare_report(request.get("question")):
                        context = studio.automatic_context(resolved["status"], resolved["symbol"], request["question"],
                                                           fast=request.get("agent_mode") == "fast", brief=True)
                        return ai_research.run(request, stream=stream, studio=context)
                if request.get("report_tools") is not True or request.get("mode") != "report":
                    return ai_research.run(request, stream=stream)
                symbol = request.get("symbol")
                if symbol == "GENERAL":
                    hint = None
                    parent = request.get("parent_id")
                    if isinstance(parent, str) and re.fullmatch(r"[0-9a-f]{32}", parent):
                        item = ai_research.turn_status(parent).get("item") or {}
                        hint = item.get("quality_meta", {}).get("studio_subject")
                    resolved = report_scope(request.get("question"), hint)
                    if (not resolved or resolved["status"] not in ("us_report", "macro_report")
                            or known_ashare_report(request.get("question"))):
                        raise ResearchProblem(422, "AI_RESEARCH_INVALID")
                    params = {key: value for key, value in request.items() if key != "report_tools"}
                    context = studio.automatic_context(resolved["status"], resolved["symbol"], params["question"])
                    return ai_research.run(params, stream=stream, studio=context)
                extras = {"public_macro": ("官方宏观观察，仅作研究背景", studio.macro_observations)}
                if isinstance(symbol, str) and re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", symbol):
                    reference = studio.public_reference(symbol)
                    if reference:
                        extras["issuer_reference"] = ("同标的公开披露校录数据，带原文和披露时间", lambda: reference)
                return ai_research.run(request, stream=stream, report_extras=extras)
            params = dict(request)
            now = params.pop("research_draft_id", None)
            consent = params.pop("research_consent", None)
            if (not studio or not isinstance(now, str) or not re.fullmatch(r"[0-9a-f]{32}", now)
                    or params.get("symbol") != "GENERAL" or params.get("symbols") not in (None, [])
                    or params.get("mode") != "report"):
                raise ResearchProblem(422, "AI_RESEARCH_INVALID")
            try:
                _, context = studio.research_context(now, consent)
            except StudioError as exc:
                raise ResearchProblem(exc.status, "AI_RESEARCH_DRAFT_UNAVAILABLE") from None
            question = params.get("question")
            if isinstance(question, str):
                target = report_scope(question, allow_macro=False) or known_ashare_report(question)
                named = set(re.findall(r"(?<![A-Z0-9])\d{6}\.(?:SH|SZ)(?![A-Z0-9])", question.upper()))
                if (target and (target.get("status") == "ambiguous" or target.get("symbol") != context["symbol"])
                        or named - {context["symbol"]}):
                    raise ResearchProblem(422, "AI_RESEARCH_DRAFT_SCOPE")
            return ai_research.run(params, stream=stream, studio=context)

        def _stream_research(self, request):
            turn_id = request.get("turn_id")
            if not isinstance(turn_id, str) or not re.fullmatch(r"[0-9a-f]{32}", turn_id):
                raise Problem(422, "AI_RESEARCH_INVALID", "A durable turn identifier is required.")
            if not research_streams.acquire(blocking=False):
                raise Problem(429, "AI_RESEARCH_BUSY", "Research is busy.")
            # Provider output is bounded. The request socket is never written from
            # model threads; a disconnected/slow browser cannot block final persistence.
            events, detached = SimpleQueue(), Event()

            def emit(event, status=200):
                if not detached.is_set():
                    events.put((event, status))

            def produce():
                try:
                    result = self._run_research(request, stream=emit)
                    emit({"type": "result", **result}, 202 if result.get("state") == "pending" else 200)
                except ResearchProblem as exc:
                    emit({"type": "error", "code": exc.code}, exc.status)
                except Exception:
                    emit({"type": "error", "code": "AI_RESEARCH_TURN_UNCERTAIN"}, 500)
                finally:
                    research_streams.release()

            try:
                Thread(target=produce, daemon=True, name="beyondprice-research-stream").start()
            except RuntimeError:
                research_streams.release()
                raise Problem(429, "AI_RESEARCH_BUSY", "Research is busy.") from None
            # EOF delimits the HTTP response; NDJSON lines delimit events.
            self.close_connection = True
            self._op_status = 200
            try:
                self.connection.settimeout(3)
                self.send_response(200)
                self.send_header("X-Request-ID", self.request_id)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store, no-transform")
                self.send_header("Connection", "close")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.end_headers()
                while True:
                    try:
                        event, status = events.get(timeout=150)
                    except Empty:
                        # No fabricated terminal state: client must recover by turn ID.
                        break
                    self.wfile.write((json.dumps(event, ensure_ascii=False, allow_nan=False,
                                                 separators=(",", ":")) + "\n").encode("utf-8"))
                    self.wfile.flush()
                    if event["type"] in {"result", "error"}:
                        self._op_status = status
                        self._op_code = event.get("code")
                        break
            except OSError:
                self._op_status, self._op_code = 499, "CLIENT_DISCONNECTED"
            finally:
                detached.set()

        def _json(self, status, obj):
            data = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            self._reply(status, "application/json; charset=utf-8", data, head=self.command == "HEAD")

        def _reply(self, status, content_type, data, head=False, *, location=None):
            self._op_status = status
            self.send_response(status)
            self.send_header("X-Request-ID", self.request_id)
            if location is not None:
                self.send_header("Location", location)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "microphone=(self), camera=()")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            if not head:
                self.wfile.write(data)

    Handler.account_cache = cache
    Handler.watch_quotes = watch_quotes
    Handler.market_overview = market_overview
    Handler.notifications = notifications
    return Handler


def create_server(
    db: Path, port: int = 8765, *, static_root: Path | None = None,
    demo_wait: float = 0.4, bind_host: str = "127.0.0.1",
    operational: OperationalLogs | None = None,
    desktop_only: bool = False, notification_transport=None,
):
    db.parent.mkdir(parents=True, exist_ok=True)
    repo = JobRepository(db)
    worker = ResearchWorker(repo, demo_wait, operational=operational)
    server = LocalHTTPServer((bind_host, port), BaseHTTPRequestHandler)
    try:
        server.RequestHandlerClass = make_handler(repo, worker, static_root or ROOT / "frontend", operational,
            desktop_only=desktop_only, desktop_port=server.server_address[1], notification_transport=notification_transport)
    except Exception:
        server.server_close()
        raise
    if server.RequestHandlerClass.account_cache:
        server.RequestHandlerClass.account_cache.start()
    if server.RequestHandlerClass.watch_quotes:
        server.RequestHandlerClass.watch_quotes.start()
    if server.RequestHandlerClass.notifications:
        server.RequestHandlerClass.notifications.start()
    return server, worker


def main(argv=None):
    parser = argparse.ArgumentParser(description="BeyondPrice 0.1 desktop (loopback only)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path, default=ROOT / ".local" / "research.sqlite3")
    parser.add_argument("--log-dir", type=Path, help="parent directory for local operational-v1 journals")
    parser.add_argument("--no-operational-logs", action="store_true", help="disable operational logs, not research data")
    args = parser.parse_args(argv)
    serve(args.db.resolve(), args.port, log_dir=args.log_dir, logs_enabled=not args.no_operational_logs)


def serve(db: Path, port: int, *, bind_host: str = "127.0.0.1",
          log_dir: Path | None = None, logs_enabled: bool = True, logs_console: bool = False):
    operational = None
    if logs_enabled:
        try:
            operational = OperationalLogs(log_dir or (db.parent / "logs"), console=logs_console)
        except Exception:
            try:
                sys.stderr.write(WARN)
            except (OSError, AttributeError, ValueError):
                pass
    try:
        server, _ = create_server(db, port, bind_host=bind_host, operational=operational,
                                  desktop_only=True)
        print(f"BeyondPrice 0.1.0 · desktop · http://127.0.0.1:{server.server_address[1]}", flush=True)
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    finally:
        if operational:
            operational.close()


if __name__ == "__main__":
    main()
