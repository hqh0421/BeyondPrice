"""Mock-only HTTP regression: python scripts/verify-research-stream.py."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.server import create_server


STREAM = "/api/v1/ai-research/stream"


class MockProvider:
    def __init__(self):
        self.calls = []
        self.started = Event()
        self.finish = Event()
        self.variant = "success"
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mock.calls.append((self.path, body))
                ollama = self.path == "/api/chat"
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson" if ollama else "text/event-stream")
                self.end_headers()

                def write(obj):
                    raw = json.dumps(obj, ensure_ascii=False).encode() if isinstance(obj, dict) else obj
                    binary = raw + b"\n" if ollama else b"data: " + raw + b"\r\n\r\n"
                    index = binary.find(bytes.fromhex("e4"))
                    if index >= 0:
                        self.wfile.write(binary[:index+1])
                        self.wfile.flush()
                        sleep(0.02)
                        binary = binary[index+1:]
                    self.wfile.write(binary)
                    self.wfile.flush()

                def delta(content, finish=None):
                    msg = {"role": "assistant", "content": content, "reasoning_content": "PRIVATE-TRACE",
                           "thinking": "PRIVATE-TRACE"}
                    if ollama:
                        return {"message": msg, "done": finish is not None, "done_reason": finish,
                                "prompt_eval_count": 7, "eval_count": 3}
                    return {"choices": [{"index": 0, "delta": msg, "finish_reason": finish}]}

                write(delta("中文"))
                mock.started.set()
                if not mock.finish.wait(8):
                    return
                if mock.variant == "truncated":
                    return
                text = {"invalid-citation": " test [E99]", "valid-citation": " test [E1]"}.get(mock.variant, " test")
                write(delta(text, "length" if mock.variant == "length" else "stop"))
                if not ollama:
                    write({"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}})
                    write(b"[DONE]")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]

    def pin(self, profile):
        parsed = urlsplit(profile["endpoint"])
        if parsed.hostname != "127.0.0.1" or parsed.port != self.port:
            raise AssertionError("fixture refused a non-mock model endpoint")
        return parsed, "127.0.0.1", self.port, "127.0.0.1"


class HttpResearchStream(unittest.TestCase):
    def setUp(self):
        self.mock = MockProvider()
        self.addCleanup(self.mock.server.server_close)
        Thread(target=self.mock.server.serve_forever, daemon=True).start()
        self.addCleanup(self.mock.server.shutdown)
        self.addCleanup(self.mock.finish.set)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "research.sqlite3"
        self.pin = patch("beyondprice.model_settings._pinned_target", self.mock.pin)
        self.pin.start()
        self.addCleanup(self.pin.stop)
        self.app, _ = create_server(self.db, 0, desktop_only=True)
        Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.port = self.app.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.turn = uuid4().hex

    def connect(self, path, data=None, *, origin=True):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(conn.close)
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = self.origin
        conn.request("GET" if data is None else "POST", path, None if data is None else json.dumps(data), headers)
        result = conn.getresponse()
        self.addCleanup(result.close)
        return conn, result

    def json(self, path, data=None, *, status=200, origin=True):
        _, resp = self.connect(path, data, origin=origin)
        self.assertEqual(status, resp.status)
        return json.loads(resp.read())

    def profile(self, provider):
        config = {"action": "save", "provider": provider, "endpoint": f"http://127.0.0.1:{self.mock.port}",
                  "model": "test-stream", "credential": "none", "api_key": ""}
        body = self.json("/api/v1/models/settings", config)
        return body["last_saved_id"]

    def payload(self, provider="openai_compatible"):
        return {"turn_id": self.turn, "symbol": "EDUCATION", "profile_id": self.profile(provider),
                "question": "How does inflation work?"}

    def begin(self, payload):
        conn, resp = self.connect(STREAM, payload)
        self.assertEqual("application/x-ndjson; charset=utf-8", resp.getheader("Content-Type"))
        self.assertEqual({"type": "status", "stage": "evidence"}, json.loads(resp.readline()))
        self.assertEqual({"type": "status", "stage": "generating"}, json.loads(resp.readline()))
        self.assertEqual({"type": "delta", "text": "中文"}, json.loads(resp.readline()))
        self.assertFalse(self.mock.finish.is_set(), "first delta must arrive before upstream finishes")
        return conn, resp

    def recovered(self):
        return self.json("/api/v1/ai-research/turn?turn_id=" + self.turn)

    def test_report_stream_replay_citations_and_mode_conflict(self):
        payload = {**self.payload(), "mode": "report", "symbol": "600000.SH", "symbols": ["600000.SH"]}
        self.mock.variant = "valid-citation"
        quote = dict(synthetic=False, source="HiThink Financial-API", instrument_id="600000.SH",
                     market="CN_A", kind="quote", quote_state="reported", currency="CNY",
                     last_price="10", received_at="2026-01-05T08:00:00Z")
        with patch("beyondprice.live.LiveSources.query", side_effect=[quote, {}, {}, {}, {}]) as reads:
            _, response = self.begin(payload)
            self.mock.finish.set()
            terminal = [json.loads(line) for line in response][-1]
            self.assertEqual(terminal["type"], "result")
            self.assertEqual(terminal["item"]["report_mode"], "report")
            self.assertIn("[E1]", terminal["item"]["answer"])
            review = terminal["item"]["quality_meta"]["report_review"]
            self.assertFalse(review["aligned"])
            self.assertEqual(len(review["missing_sections"]), 8)
            self.assertEqual(self.recovered()["item"]["quality_meta"]["report_review"], review)
            self.assertEqual(self.recovered()["item"]["evidence"][0]["value"], "10 CNY")
            _, replay = self.connect(STREAM, payload)
            self.assertEqual(json.loads(replay.readline())["item"]["id"], self.turn)
            _, conflict = self.connect(STREAM, {**payload, "mode": "brief"})
            self.assertEqual(json.loads(conflict.readline())["code"], "AI_RESEARCH_TURN_CONFLICT")
            self.assertEqual(reads.call_count, 5)
            self.assertEqual(len(self.mock.calls), 1)

    def test_explicit_brief_replays_legacy_fingerprint(self):
        payload = self.payload()
        self.mock.finish.set()
        for data in (payload, {**payload, "mode": "brief"}):
            _, response = self.connect(STREAM, data)
            self.assertEqual([json.loads(line) for line in response][-1]["item"]["id"], self.turn)
        self.assertEqual(len(self.mock.calls), 1)

    def test_last_report_slot_is_reserved_before_any_paid_request(self):
        from beyondprice.ai_research import AiResearch
        from contextlib import closing

        payload = self.payload()
        store = AiResearch(self.db.parent, None, None)
        with closing(store._db()) as conn, conn:
            conn.executemany("INSERT INTO ai_reports VALUES (?,?,?)",
                             ((uuid4().hex, "EDUCATION", "{}") for _ in range(1999)))
        first_conn, first = self.begin(payload)
        second_id = uuid4().hex
        _, second = self.connect(STREAM, {**payload, "turn_id": second_id})
        terminal = json.loads(second.readline())
        self.assertEqual({"type": "error", "code": "AI_RESEARCH_STORAGE_FULL"}, terminal)
        self.assertEqual(b"", second.readline())
        self.assertEqual(1, len(self.mock.calls), "capacity denial must happen before model dispatch")
        # An old non-streaming caller must participate in exactly the same quota.
        legacy = {k: v for k, v in payload.items() if k != "turn_id"}
        self.json("/api/v1/ai-research", legacy, status=409)
        self.assertEqual(1, len(self.mock.calls))
        self.mock.finish.set()
        self.assertEqual("result", [json.loads(line) for line in first][-1]["type"])
        first_conn.close()
        self.assertEqual("completed", self.recovered()["state"])
        with closing(store._db()) as conn:
            self.assertEqual(2000, conn.execute("SELECT count(*) FROM ai_reports").fetchone()[0])
            self.assertEqual(0, conn.execute("SELECT count(*) FROM ai_report_reservations").fetchone()[0])
        _, replay = self.connect(STREAM, payload)
        self.assertEqual("result", [json.loads(line) for line in replay][-1]["type"])
        self.assertEqual(1, len(self.mock.calls))

    def test_failed_generation_releases_slot_but_preserves_original_receipt(self):
        from beyondprice.ai_research import AiResearch
        from contextlib import closing

        payload = self.payload()
        store = AiResearch(self.db.parent, None, None)
        with closing(store._db()) as conn, conn:
            conn.executemany("INSERT INTO ai_reports VALUES (?,?,?)",
                             ((uuid4().hex, "EDUCATION", "{}") for _ in range(1999)))
        self.mock.variant = "invalid-citation"
        self.mock.finish.set()
        _, first = self.connect(STREAM, payload)
        self.assertEqual("AI_RESEARCH_INVALID_RESULT", [json.loads(line) for line in first][-1].get("code"))
        with closing(store._db()) as conn:
            self.assertEqual(1999, conn.execute("SELECT count(*) FROM ai_reports").fetchone()[0])
            self.assertEqual(0, conn.execute("SELECT count(*) FROM ai_report_reservations").fetchone()[0])
        self.mock.variant = "success"
        _, second = self.connect(STREAM, {**payload, "turn_id": uuid4().hex})
        self.assertEqual("result", [json.loads(line) for line in second][-1]["type"])
        _, replay = self.connect(STREAM, payload)
        self.assertEqual("AI_RESEARCH_INVALID_RESULT", [json.loads(line) for line in replay][-1].get("code"))
        self.assertEqual(2, len(self.mock.calls))

    def test_reopened_store_retains_unresolved_slot_without_model_dispatch(self):
        from beyondprice.ai_research import AiResearch
        from contextlib import closing

        payload = self.payload()
        store = AiResearch(self.db.parent, None, None)
        orphan = uuid4().hex
        with closing(store._db()) as conn, conn:
            conn.executemany("INSERT INTO ai_reports VALUES (?,?,?)",
                             ((uuid4().hex, "EDUCATION", "{}") for _ in range(1999)))
        # Simulate another process persisting a reservation then disappearing.
        with closing(store._db()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            store._reserve_report(conn, orphan)
        del store
        with closing(AiResearch(self.db.parent, None, None)._db()) as conn:
            self.assertEqual(orphan, conn.execute("SELECT id FROM ai_report_reservations").fetchone()[0])
        _, response = self.connect(STREAM, payload)
        self.assertEqual({"type": "error", "code": "AI_RESEARCH_STORAGE_FULL"},
                         [json.loads(line) for line in response][-1])
        self.assertEqual([], self.mock.calls)

    def test_conversation_restores_ancestry_and_sends_only_bounded_context(self):
        import beyondprice.ai_research as research

        initial = self.payload()
        self.mock.finish.set()

        def generate(question, parent=None, turn_id=None):
            data = {**initial, "question": question, "turn_id": turn_id or uuid4().hex}
            if parent is not None:
                data["parent_id"] = parent
            _, response = self.connect(STREAM, data)
            return data, [json.loads(line) for line in response][-1]

        first, _ = generate("Root question")
        other, _ = generate("Unrelated private fixture")
        tail = first["turn_id"]
        chain = [tail]
        for i in range(4):
            child, result = generate(f"Followup {i}", tail)
            self.assertEqual("result", result["type"], result)
            self.assertEqual(tail, result["item"]["parent_id"])
            self.assertEqual(chain[0], result["item"]["conversation_id"])
            tail = child["turn_id"]
            chain.append(tail)
        old, current = self.mock.calls[1][1], self.mock.calls[-1][1]
        self.assertNotIn("previous_turns", json.loads(old["messages"][-1]["content"]))
        payload = json.loads(current["messages"][-1]["content"])
        self.assertEqual(["Followup 0", "Followup 1", "Followup 2"],
                         [row["question"] for row in payload["previous_turns"]])
        self.assertNotIn("Unrelated private fixture", str(payload))
        self.assertEqual(6, len(self.mock.calls))
        path = "/api/v1/ai-research/conversation?tail_id=" + tail
        self.assertEqual(chain, [r["id"] for r in self.json(path)["items"]])
        rebuilt = research.AiResearch(self.db.parent, None, None)
        self.assertEqual(chain, [r["id"] for r in rebuilt.conversation(tail)["items"]])
        _, replay = generate("Followup 3", chain[-2], tail)
        self.assertEqual("result", replay["type"])
        _, conflict = generate("Followup 3", other["turn_id"], tail)
        self.assertEqual("AI_RESEARCH_TURN_CONFLICT", conflict["code"])
        _, invalid = generate("Unknown", uuid4().hex)
        self.assertEqual("AI_RESEARCH_NOT_FOUND", invalid["code"])
        self.assertEqual(6, len(self.mock.calls))
        self.json("/api/v1/ai-research/conversation?tail_id=" + uuid4().hex, status=404)

    def test_frozen_evidence_replays_after_source_changes_and_reopen(self):
        from beyondprice.ai_research import AiResearch

        self.mock.variant = "valid-citation"
        self.mock.finish.set()
        payload = {**self.payload(), "symbol": "GENERAL", "question": "What is the dollar index?"}
        old_source = {"id": "E1", "label": "Broad dollar index", "source": "FRED",
                      "value": "101.2 index points", "as_of": "2026-12-18",
                      "time_kind": "official_macro_observation",
                      "source_url": "https://fred.stlouisfed.org/series/DTWEXBGS"}
        new_source = {**old_source, "value": "105.3 index points", "as_of": "2026-12-21"}
        conversation = "/api/v1/ai-research/conversation?tail_id="

        def generate(data):
            _, response = self.connect(STREAM, data)
            return [json.loads(line) for line in response][-1]

        with patch("beyondprice.ai_macro_tools.collect_macro_evidence",
                   side_effect=[([old_source], ["global_context"]), ([new_source], ["global_context"])]) as source:
            original = generate(payload)
            self.assertEqual("result", original["type"], original)
            self.assertEqual([old_source], original["item"]["evidence"])
            self.assertIn("[E1]", original["item"]["answer"])
            self.assertEqual([old_source], json.loads(self.mock.calls[0][1]["messages"][-1]["content"])["evidence"])

            duplicate = generate(payload)
            self.assertEqual([old_source], duplicate["item"]["evidence"])
            self.assertEqual([old_source], self.recovered()["item"]["evidence"])
            self.assertEqual(1, source.call_count)
            self.assertEqual(1, len(self.mock.calls))

            second = uuid4().hex
            followup = generate({**payload, "turn_id": second, "parent_id": self.turn})
            self.assertEqual("result", followup["type"], followup)
            self.assertEqual([new_source], followup["item"]["evidence"])
            reopened = AiResearch(self.db.parent, None, None)
            for items in (self.json(conversation + second)["items"], reopened.conversation(second)["items"]):
                self.assertEqual([self.turn, second], [item["id"] for item in items])
                self.assertEqual([[old_source], [new_source]], [item["evidence"] for item in items])
            self.assertEqual(2, source.call_count)
            self.assertEqual(2, len(self.mock.calls))

    def test_openai_delivers_delta_before_completion_then_saves_usage_and_answer(self):
        payload = self.payload()
        _, resp = self.begin(payload)
        self.assertEqual({"state": "pending"}, self.recovered())
        _, duplicate = self.connect(STREAM, payload)
        self.assertEqual({"type": "result", "state": "pending"}, json.loads(duplicate.readline()))
        self.mock.finish.set()
        frames = [json.loads(line) for line in resp]
        self.assertEqual({"type": "delta", "text": " test"}, frames[0])
        self.assertEqual("result", frames[-1]["type"])
        self.assertEqual("中文 test", frames[-1]["item"]["answer"])
        self.assertEqual({"state": "completed", "item": frames[-1]["item"]}, self.recovered())
        self.assertEqual(1, len(self.mock.calls))
        path, request = self.mock.calls[0]
        self.assertEqual("/chat/completions", path)
        self.assertIs(request["stream"], True)
        self.assertEqual({"include_usage": True}, request["stream_options"])
        usage = self.json("/api/v1/models/usage")
        self.assertIn('"total_tokens": 10', json.dumps(usage))
        self.assertNotIn("PRIVATE-TRACE", json.dumps(frames))

    def test_recovered_and_replayed_report_keep_current_saved_review_mark(self):
        from beyondprice.ai_research import AiResearch

        payload = self.payload()
        self.mock.finish.set()
        _, response = self.connect(STREAM, payload)
        initial = [json.loads(line) for line in response][-1]["item"]
        self.assertIsNone(initial["review_saved_at"])
        review = "/api/v1/ai-research/review"
        history = "/api/v1/ai-research/history?saved=1"
        conversation = "/api/v1/ai-research/conversation?tail_id=" + self.turn

        def assert_readers(expected):
            self.assertEqual({"state": "completed", "item": expected}, self.recovered())
            self.assertEqual(expected, self.json(conversation)["items"][-1])
            _, replay = self.connect(STREAM, payload)
            self.assertEqual({"type": "result", "state": "completed", "item": expected},
                             json.loads(replay.readline()))
            # The legacy JSON endpoint may also replay a registered turn.
            self.assertEqual({"state": "completed", "item": expected},
                             self.json("/api/v1/ai-research", payload))
            self.assertEqual({"state": "completed", "item": expected},
                             AiResearch(self.db.parent, None, None).turn_status(self.turn))
            self.assertEqual(1, len(self.mock.calls))

        marked = self.json(review, {"id": self.turn, "action": "save"})["item"]
        self.assertIsNotNone(marked["review_saved_at"])
        self.assertEqual(initial, {**marked, "review_saved_at": None})
        self.assertEqual([marked], self.json(history)["items"])
        assert_readers(marked)

        unmarked = self.json(review, {"id": self.turn, "action": "unmark"})["item"]
        self.assertEqual(initial, unmarked)
        self.assertEqual([], self.json(history)["items"])
        assert_readers(unmarked)

    def test_disconnected_ollama_client_recovers_without_resending(self):
        payload = self.payload("ollama")
        conn, resp = self.begin(payload)
        resp.close()
        conn.close()
        self.mock.finish.set()
        deadline = monotonic() + 3
        while (result := self.recovered()).get("state") == "pending" and monotonic() < deadline:
            sleep(0.02)
        self.assertEqual("中文 test", result["item"]["answer"])
        self.assertEqual("/api/chat", self.mock.calls[0][0])
        _, replay = self.connect(STREAM, payload)
        self.assertEqual("completed", json.loads(replay.readline())["state"])
        self.assertEqual(1, len(self.mock.calls))

    def test_incomplete_length_is_labeled(self):
        self.mock.variant = "length"
        _, resp = self.begin(self.payload())
        self.mock.finish.set()
        terminal = [json.loads(line) for line in resp][-1]
        self.assertIs(terminal["item"]["incomplete"], True)
        self.assertIs(self.recovered()["item"]["incomplete"], True)

    def test_transport_truncation_never_saves_preview(self):
        self.mock.variant = "truncated"
        _, resp = self.begin(self.payload())
        self.mock.finish.set()
        terminal = [json.loads(line) for line in resp][-1]
        self.assertEqual({"type": "error", "code": "AI_RESEARCH_MODEL_TRUNCATED_RESPONSE"}, terminal)
        self.assertEqual("failed", self.recovered()["state"])
        self.assertEqual(1, len(self.mock.calls))

    def test_invalid_citations_never_save_preview(self):
        self.mock.variant = "invalid-citation"
        payload = self.payload()
        _, resp = self.begin(payload)
        self.mock.finish.set()
        self.assertEqual({"type": "error", "code": "AI_RESEARCH_INVALID_RESULT"},
                         [json.loads(line) for line in resp][-1])
        self.assertEqual("failed", self.recovered()["state"])
        _, replay = self.connect(STREAM, payload)
        self.assertEqual("error", json.loads(replay.readline())["type"])
        self.assertEqual(1, len(self.mock.calls))

    def test_same_origin_and_turn_id_are_required(self):
        payload = self.payload()
        self.assertEqual("CROSS_ORIGIN", self.json(STREAM, payload, status=403, origin=False)["code"])
        payload.pop("turn_id")
        self.assertEqual("AI_RESEARCH_INVALID", self.json(STREAM, payload, status=422)["code"])
        self.assertFalse(self.mock.calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
