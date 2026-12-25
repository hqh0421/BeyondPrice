"""Synthetic tests for published A-share scheduled closure data."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.data.exchange_calendar import market_day, coverage
from beyondprice.data.ttl_cache import is_ashare_trading_now
from beyondprice.market_alerts import sample

VENUES = ("XSHG", "XSHE")
SSE_2027 = "https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml"
SZSE_2027 = "https://stcn.com/xinpi/jg-detail.html?id=10140063"

# Published 2026-12-23: SSE 4229 and SZSE 492. Factual date boundaries only.
CLOSED = ("01-01", "01-02", "01-03", "01-31", "02-05", "02-06", "02-07",
          "02-08", "02-09", "02-10", "02-11", "02-12", "02-13", "02-14",
          "04-03", "04-04", "04-05", "05-01", "05-02", "05-03", "05-04",
          "05-05", "05-08", "06-09", "09-15", "09-26", "10-01", "10-02",
          "10-03", "10-04", "10-05", "10-06", "10-07", "10-09")
OPEN = ("01-04", "02-04", "02-15", "04-06", "05-06", "06-08", "06-10",
        "09-14", "09-16", "09-30", "10-08", "10-11")


def instant(day):
    return datetime.fromisoformat(day+"T02:00:00+00:00")


def synthetic_quote(venue, day):
    now = instant(day).timestamp()
    stamp = datetime.fromtimestamp(now-1, timezone.utc).isoformat()
    symbol = "600000.SH" if venue == "XSHG" else "000001.SZ"
    quote = dict(synthetic=False,source="Tencent Quote",market="CN_A",venue=venue,
                 currency="CNY",kind="quote",instrument_id=symbol,last_price="12.5",
                 symbol_time=stamp,received_at=datetime.fromtimestamp(now,timezone.utc).isoformat(),
                 freshness="source_timestamp_validated",quote_state="reported")
    return sample("a_quote",symbol,quote,now)


class ScheduledCalendar(unittest.TestCase):
    def test_2027_boundaries_for_both_venues(self):
        for venue in VENUES:
            for day in CLOSED:
                with self.subTest(venue=venue,day=day):
                    self.assertEqual("scheduled_closed",market_day(venue,"2027-"+day))
            for day in OPEN:
                with self.subTest(venue=venue,day=day):
                    self.assertEqual("scheduled_open",market_day(venue,"2027-"+day))

    def test_unknown_and_older_source_still_safe(self):
        for venue in VENUES:
            self.assertEqual("unknown",market_day(venue,"2028-01-04"))
            self.assertEqual("unknown",market_day(venue,"2024-12-31"))
            self.assertEqual("scheduled_closed",market_day(venue,"2026-01-01"))
            self.assertEqual("scheduled_open",market_day(venue,"2026-01-05"))
        self.assertEqual("unknown",market_day("OTHER","2027-01-04"))

    def test_mixed_year_coverage_and_disclosure_provenance(self):
        for venue, url in (("XSHG",SSE_2027),("XSHE",SZSE_2027)):
            data=coverage(venue,[{"trading_date":"2026-12-31"},{"trading_date":"2027-01-05"}])
            self.assertTrue(data["coverage_complete"])
            self.assertEqual(3,data["known_closure_between"])
            self.assertEqual(["2027-01-04"],data["candidate_missing_dates"])
            self.assertIn({"venue":venue,"year":2027,"published_on":"2026-12-23","url":url},data["notices"])
            self.assertIn(url,data["source_urls"])
            spring=coverage(venue,[{"trading_date":"2027-02-04"},{"trading_date":"2027-02-06"},{"trading_date":"2027-02-15"}])
            self.assertEqual(["2027-02-06"],spring["unexpected_dates"])
            self.assertEqual([],spring["candidate_missing_dates"])
            self.assertFalse(coverage(venue,[{"trading_date":"2027-12-31"},{"trading_date":"2028-01-04"}])["coverage_complete"])

    def test_real_consumers_of_calendar_without_network(self):
        for day in ("2027-01-04","2027-02-15","2027-06-10","2027-09-16","2027-10-08"):
            self.assertTrue(is_ashare_trading_now(instant(day)))
            for venue in VENUES:
                self.assertIsNotNone(synthetic_quote(venue,day))
        for day in ("2027-01-01","2027-01-31","2027-02-05","2027-02-14","2027-05-08",
                    "2027-06-09","2027-09-15","2027-09-26","2027-10-07","2027-10-09","2028-01-04"):
            self.assertFalse(is_ashare_trading_now(instant(day)))
            for venue in VENUES:
                self.assertIsNone(synthetic_quote(venue,day))

if __name__ == "__main__":
    unittest.main(verbosity=2)
