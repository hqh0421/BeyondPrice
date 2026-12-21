"""Mock-only BTC minute market verification: python scripts/verify-okx-spot-minute.py."""
from datetime import datetime, timedelta, timezone
from email.message import Message
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.data.okx_public import (
    HOST, MINUTE_LIMIT, MINUTE_PATH, OKXPublicError, OKXPublicMarket, _request,
    parse_candles, parse_minute_candles,
)
from beyondprice.server import create_server


NOW = datetime(2026, 12, 21, 5, 43, 5, tzinfo=timezone.utc)
MINUTE = NOW.replace(second=0)


def candle(at, confirm="1", close="84000"):
    return [str(int(at.timestamp() * 1000)), "83000", "85000", "82000", close,
            "3.1", "260400", "260400", confirm]


def payload(*rows, code="0"):
    return json.dumps({"code": code, "data": rows}).encode()


class MinuteMarket(unittest.TestCase):
    def test_orders_only_confirmed_bars_and_reports_real_gap(self):
        open_ = candle(MINUTE, "0")
        latest = candle(MINUTE - timedelta(minutes=1))
        early = candle(MINUTE - timedelta(minutes=3))
        data = parse_minute_candles(payload(open_, latest, early, open_, latest), NOW)
        self.assertEqual((data["source"], data["instrument"], data["product"],
                          data["currency"], data["interval"], data["synthetic"]),
                         ("OKX_PUBLIC", "BTC-USDT", "SPOT", "USDT", "1m", False))
        self.assertEqual(data["latest_closed_at"], "2026-12-21T05:43:00Z")
        self.assertEqual(data["freshness"], "fresh")
        self.assertEqual(data["open_bars_excluded"], 1)
        self.assertEqual(data["gaps"], [{"after": "2026-12-21T05:41:00Z",
                                         "before": "2026-12-21T05:42:00Z"}])
        self.assertEqual([b["bar_start_at"] for b in data["bars"]],
                         ["2026-12-21T05:40:00Z", "2026-12-21T05:42:00Z"])
        self.assertTrue(all(b["confirmation"] == "1" and b["effective_available_at"] is None
                            for b in data["bars"]))
        self.assertEqual((data["bars"][0]["volume_btc"], data["bars"][0]["turnover_usdt"]),
                         ("3.1", "260400"))
        self.assertEqual(parse_minute_candles(payload(early), NOW + timedelta(minutes=1))["freshness"],
                         "stale")

    def test_invalid_rows_never_become_valid_or_fallback(self):
        mature = MINUTE - timedelta(minutes=1)
        good = candle(mature)
        cases = [
            (payload(candle(mature + timedelta(seconds=1))), "LIVE_PROVIDER_INVALID"),
            (payload(candle(MINUTE)), "LIVE_PROVIDER_INVALID"),
            (payload(candle(MINUTE + timedelta(minutes=1), "0")), "LIVE_PROVIDER_INVALID"),
            (payload(candle(MINUTE, "0")), "LIVE_PROVIDER_NO_CLOSED_BARS"),
            (payload(good, candle(mature, "0")), "LIVE_PROVIDER_INVALID"),
            (payload(good, candle(mature, close="84500")), "LIVE_PROVIDER_INVALID"),
            (payload(candle(mature, close="1")), "LIVE_PROVIDER_INVALID"),
            (payload(*([good] * (MINUTE_LIMIT + 1))), "LIVE_PROVIDER_INVALID"),
            (payload(code="50011"), "LIVE_PROVIDER_LIMITED"),
            (b'{"code":"0","code":"0","data":[]}', "LIVE_PROVIDER_INVALID"),
        ]
        for raw, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(OKXPublicError) as err:
                    parse_minute_candles(raw, NOW)
                self.assertEqual(err.exception.code, code)
        with self.assertRaises(OKXPublicError):
            parse_candles(payload(good), NOW)

    def test_exact_fixed_public_read_transport(self):
        raw = payload(candle(MINUTE - timedelta(minutes=1)))
        with patch("beyondprice.data.okx_public.HTTPSConnection") as connection:
            obj = connection.return_value
            response = obj.getresponse.return_value
            response.status = 200
            response.headers = Message()
            response.headers["Content-Type"] = "application/json"
            response.getheader.return_value = "identity"
            response.read.return_value = raw
            self.assertEqual(_request(MINUTE_PATH), raw)
            connection.assert_called_once_with(HOST, timeout=5)
            self.assertEqual(MINUTE_PATH, "/api/v5/market/candles?instId=BTC-USDT&bar=1m&limit=120")
            obj.request.assert_called_once_with("GET", MINUTE_PATH,
                                               headers={"Accept": "application/json", "Accept-Encoding": "identity"})
            obj.close.assert_called_once()
        with patch("beyondprice.data.okx_public.HTTPSConnection") as connection:
            with self.assertRaises(OKXPublicError):
                _request(MINUTE_PATH.replace("BTC-USDT", "ETH-USDT"))
            connection.assert_not_called()

    def test_isolates_hour_cache_backoff_and_injected_transport(self):
        hour = Mock(return_value=payload(candle(NOW.replace(hour=4, minute=0, second=0))))
        minute = Mock(side_effect=[payload(candle(MINUTE - timedelta(minutes=1))),
                                  OKXPublicError("LIVE_PROVIDER_LIMITED")])
        time = [100]
        market = OKXPublicMarket(fetch=hour, fetch_minute=minute, utc_now=lambda: NOW,
                                 clock=lambda: time[0])
        self.assertEqual(market.spot_1h()["interval"], "1H")
        self.assertEqual(market.spot_1m()["interval"], "1m")
        self.assertEqual(market.spot_1m()["provider_endpoint"], "candles")
        minute.assert_called_once()
        hour.assert_called_once()
        time[0] += 15
        for _ in range(2):
            with self.assertRaises(OKXPublicError) as err:
                market.spot_1m()
            self.assertEqual(err.exception.code, "LIVE_PROVIDER_LIMITED")
        self.assertEqual(minute.call_count, 2)
        hour.assert_called_once()
        with patch("beyondprice.data.okx_public.HTTPSConnection") as connection:
            with self.assertRaises(OKXPublicError):
                OKXPublicMarket(fetch=hour).spot_1m()
            connection.assert_not_called()

    def test_http_desktop_api_validates_scope_and_existing_opt_in(self):
        minute = Mock(return_value=payload(candle(MINUTE - timedelta(minutes=1))))
        hour = Mock(side_effect=AssertionError("minute API must not request 1H"))

        for enabled in ("0", "1"):
            with self.subTest(enabled=enabled), TemporaryDirectory() as directory:
                fake = OKXPublicMarket(fetch=hour, fetch_minute=minute, utc_now=lambda: NOW)
                with (patch.dict(os.environ, {"BP_ENABLE_OKX_PUBLIC": enabled}, clear=True),
                      patch("beyondprice.live.OKXPublicMarket", return_value=fake),
                      patch("beyondprice.data.okx_public.HTTPSConnection",
                            side_effect=AssertionError("verify script must not use the network"))):
                    server, _ = create_server(Path(directory) / "research.sqlite3", 0, desktop_only=True)
                    port = server.server_address[1]
                    thread = Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        def call(body):
                            client = HTTPConnection("127.0.0.1", port, timeout=5)
                            try:
                                client.request("POST", "/api/v1/live/query", json.dumps(body),
                                               {"Content-Type": "application/json",
                                                "Origin": f"http://127.0.0.1:{port}"})
                                response = client.getresponse()
                                return response.status, json.loads(response.read())
                            finally:
                                client.close()

                        self.assertEqual(call({"action": "btc_spot_1m", "symbol": "BTC-USDT"})[0], 422)
                        self.assertEqual(call({"action": "btc_spot_1m", "interval": "5m"})[0], 422)
                        status, result = call({"action": "btc_spot_1m"})
                        if enabled == "0":
                            self.assertEqual(status, 503)
                            self.assertEqual(result["code"], "OKX_PUBLIC_NOT_ENABLED")
                            minute.assert_not_called()
                        else:
                            self.assertEqual(status, 200)
                            self.assertEqual(result["interval"], "1m")
                            self.assertNotIn("capture_id", result)
                            minute.assert_called_once()
                            hour.assert_not_called()
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join()


if __name__ == "__main__":
    unittest.main(verbosity=2)
