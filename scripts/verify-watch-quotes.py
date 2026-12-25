"""Offline synthetic scheduler, cache retention, and actual HTTP boundary."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread, RLock
from http.client import HTTPConnection
from unittest.mock import patch
import json
import os
import socket
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.watch_quotes import WatchQuotes, normalize
from beyondprice.workspace import Workspace
from beyondprice.server import create_server
from beyondprice.live import LiveError, LiveSources
from beyondprice.market_alerts import MarketAlerts
from beyondprice.account_cache import AccountCache

A, B, C, D, BTC = "600000.SH", "000001.SZ", "600519.SH", "002415.SZ", "BTC-USDT"
START = datetime(2026,12,25,2,0,tzinfo=timezone.utc).timestamp()

class Clock:
    def __init__(self, wall=START):
        self.now, self.tick = wall, 1000
    def wall(self):return self.now
    def mono(self):return self.tick
    def advance(self,n):self.now+=n;self.tick+=n
    def iso(self,n=0):return datetime.fromtimestamp(self.now+n,timezone.utc).isoformat().replace("+00:00","Z")

class Feed:
    def __init__(self, clock, persist=False):
        self.clock=clock
        self._config_lock=RLock()
        self._config_revision=0
        self.policy=dict(hithink_market=True,okx_public=True,public_ashare_standby=False,
                         galaxy_quote_standby_configured=False,market_capture=persist)
        self.calls=[];self.fail={};self.hold=None
    def status(self):return dict(self.policy)
    def query(self,action,symbol=None,*,record_market=True):
        assert record_market is False,"background may not capture raw source response"
        key=symbol or BTC
        self.calls.append((self.clock.mono(),key))
        if self.hold:self.hold[0].set();self.hold[1].wait(3)
        if key in self.fail:raise LiveError(self.fail[key])
        if key==BTC:
            return dict(synthetic=False,source="OKX_PUBLIC",venue="OKX",product="SPOT",instrument=BTC,
                        kind="ticker",currency="USDT",last_price="94321.20",freshness="fresh",
                        ticker_generated_at=self.clock.iso(-1),retrieved_at=self.clock.iso())
        return dict(synthetic=False,source="HiThink Financial-API",venue="XSHG" if key.endswith(".SH") else "XSHE",
                    market="CN_A",instrument_id=key,kind="quote",currency="CNY",quote_state="reported",
                    last_price="12.58",symbol_time=None,provider_batch_at=self.clock.iso(-1),
                    received_at=self.clock.iso(),freshness="unverified")

def put(workspace,symbols):
    rev=workspace.get()["sections"]["watch"]["revision"]
    return workspace.write({"watch":{"revision":rev,"value":{"symbols":symbols,"names":{}}}})

def rows(cache):return {row["symbol"]:row for row in cache.view()["rows"]}

class Schedule(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.parent=Path(self.temp.name);self.workspace=Workspace(self.parent/"research.sqlite3")
        self.clock=Clock();self.feed=Feed(self.clock)
    def cache(self,**kwargs):
        return WatchQuotes(self.feed,self.workspace,self.parent,clock=self.clock.mono,wall=self.clock.wall,**kwargs)
    def test_round_robin_batch_reads_never_dispatch(self):
        put(self.workspace,[A,B,C,D,BTC]);cache=self.cache()
        for key in (A,BTC,B,C,D):
            self.assertTrue(cache.step())
            self.assertEqual(self.feed.calls[-1][1],key)
            self.assertFalse(cache.step())
            self.clock.advance(5)
        self.assertEqual(len(self.feed.calls),5)
        before=list(self.feed.calls)
        self.assertEqual(rows(cache)[A]["quote"]["price"],"12.58")
        self.assertEqual(rows(cache)[BTC]["quote"]["currency"],"USDT")
        self.assertEqual(rows(cache)[A]["state"],"unverified")
        for _ in range(20):cache.view()
        self.assertEqual(before,self.feed.calls)
        self.assertFalse(cache.step())
        self.assertFalse((self.parent/"watch_quotes.sqlite3").exists())
    def test_large_equity_list_does_not_starve_btc_or_reset_equity_cursor(self):
        stocks=[f"{600001+i:06d}.SH" for i in range(25)]
        put(self.workspace,stocks+[BTC]);cache=self.cache()
        for _ in range(17):
            cache.step();self.clock.advance(5)
        times=[t for t,k in self.feed.calls if k==BTC]
        self.assertGreaterEqual(len(times),3)
        self.assertLessEqual(max(b-a for a,b in zip(times,times[1:])),35)
        visited=[k for _,k in self.feed.calls if k!=BTC]
        self.assertEqual(visited,stocks[:len(visited)])
    def test_stale_and_failure_preserve_receipt_and_approval_gate(self):
        put(self.workspace,[A]);cache=self.cache();cache.step()
        before=rows(cache)[A]["quote"]
        self.clock.advance(61);self.feed.fail[A]="HITHINK_UNAVAILABLE";cache.step()
        self.assertEqual(rows(cache)[A]["state"],"failed")
        self.assertEqual(rows(cache)[A]["quote"],before)
        self.clock.advance(10);self.assertFalse(cache.step())
        self.feed.policy["hithink_market"]=False
        self.assertIsNone(rows(cache)[A]["quote"])
        self.assertEqual(rows(cache)[A]["state"],"disabled")
        self.clock.advance(900);self.assertFalse(cache.step())
        self.assertEqual(len(self.feed.calls),2)
        self.assertIsNone(rows(self.cache())[A]["quote"]) # session-only restart
    def test_rate_limit_blocks_stock_group_but_not_crypto(self):
        put(self.workspace,[A,B,BTC]);self.feed.fail[A]="HITHINK_RATE_LIMIT";cache=self.cache()
        self.assertTrue(cache.step());self.clock.advance(5)
        self.assertTrue(cache.step());self.assertEqual(self.feed.calls[-1][1],BTC)
        self.clock.advance(5);self.assertFalse(cache.step())
        self.clock.advance(51);self.assertTrue(cache.step())
        self.assertEqual(self.feed.calls[-1][1],BTC)
        self.clock.advance(5);self.assertTrue(cache.step())
        self.assertEqual(self.feed.calls[-1][1],B)
    def test_known_closed_warmup_once_and_unknown_fails_closed(self):
        put(self.workspace,[A,B]);self.clock.now=datetime(2026,12,26,2,tzinfo=timezone.utc).timestamp()
        cache=self.cache();cache.step();self.clock.advance(5);cache.step()
        self.assertEqual(rows(cache)[A]["state"],"closed")
        self.clock.advance(3600);self.assertFalse(cache.step())
        self.clock.now=datetime(2028,1,4,2,tzinfo=timezone.utc).timestamp();self.clock.tick+=7200
        self.assertFalse(cache.step());self.assertEqual(rows(cache)[A]["state"],"unknown_calendar")
    def test_lunch_close_and_single_close_receipt(self):
        put(self.workspace,[A]);cache=self.cache();cache.step()
        self.clock.advance(2*3600);self.assertFalse(cache.step())
        self.clock.advance(3*3600+1);self.assertTrue(cache.step())
        self.clock.advance(120);self.assertFalse(cache.step())
    def test_approved_minimal_persistence_and_prune(self):
        self.feed.policy["market_capture"]=True;put(self.workspace,[A,BTC])
        cache=self.cache();cache.step();self.clock.advance(5);cache.step()
        path=self.parent/"watch_quotes.sqlite3";self.assertTrue(path.exists())
        with closing(sqlite3.connect(path)) as db:
            saved=json.loads(db.execute("SELECT payload FROM watch_quote WHERE symbol=?",(A,)).fetchone()[0])
        self.assertEqual(set(saved),{"symbol","price","currency","source","source_at","time_kind","received_at"})
        recovered=self.cache();self.assertEqual(rows(recovered)[A]["quote"],saved);self.assertEqual(rows(recovered)[A]["state"],"stale")
        put(self.workspace,[BTC]);recovered.reconcile()
        with closing(sqlite3.connect(path)) as db:self.assertEqual(db.execute("SELECT symbol FROM watch_quote").fetchall(),[(BTC,)])
        self.feed.policy["market_capture"]=False
        self.assertIsNone(rows(self.cache())[BTC]["quote"])
    def test_config_generation_hides_disabled_and_marks_restored_old(self):
        put(self.workspace,[A]);cache=self.cache();self.assertTrue(cache.step());old=rows(cache)[A]["quote"]
        self.feed.policy["hithink_market"]=False;self.feed._config_revision+=1
        self.assertIsNone(rows(cache)[A]["quote"])
        self.feed.policy["hithink_market"]=True;self.feed._config_revision+=1
        self.assertEqual(rows(cache)[A]["state"],"stale");self.assertEqual(rows(cache)[A]["quote"],old)
        self.assertFalse(cache.step()) # global gap still applies
        self.clock.advance(5);self.assertTrue(cache.step())
        self.assertEqual(rows(cache)[A]["state"],"unverified");self.assertNotEqual(rows(cache)[A]["quote"],old)
    def test_changed_config_drops_inflight_observation(self):
        put(self.workspace,[A]);cache=self.cache();started,release=Event(),Event();self.feed.hold=(started,release)
        worker=Thread(target=cache.step);worker.start()
        try:
            self.assertTrue(started.wait(2));self.feed._config_revision+=1
        finally:release.set();worker.join(3)
        self.assertIsNone(rows(cache)[A]["quote"])
    def test_concurrent_step_and_removed_inflight(self):
        put(self.workspace,[A,B]);cache=self.cache()
        started,release=Event(),Event();self.feed.hold=(started,release)
        worker=Thread(target=cache.step);worker.start()
        try:
            self.assertTrue(started.wait(2));self.assertFalse(cache.step())
            put(self.workspace,[B]);cache.reconcile()
        finally:release.set();worker.join(3)
        self.assertNotIn(A,rows(cache));self.assertNotIn(A,cache.values)
        self.clock.advance(5);self.feed.hold=None;self.assertTrue(cache.step())
        self.assertEqual(self.feed.calls[-1][1],B)
    def test_pause_and_bad_scope(self):
        put(self.workspace,[A]);cache=self.cache(disabled=True);self.assertFalse(cache.step());self.assertEqual(rows(cache)[A]["state"],"paused")
        record=self.feed.query("a_quote",A,record_market=False)
        for change in (dict(instrument_id=B),dict(synthetic=True),dict(last_price="NaN"),dict(currency="USDT"),dict(stale=True),dict(fallback_source="last_good_memory")):
            self.assertIsNone(normalize(A,{**record,**change},self.clock.wall(),self.feed.status()))

class Http(unittest.TestCase):
    def test_actual_http_restart_with_retention_gate(self):
        clock=Clock();feed=Feed(clock)
        original_status=LiveSources.status
        def policy(live):return {**original_status(live),"hithink_market":True}
        env={k:v for k,v in os.environ.items() if not k.startswith("BP_")}
        env["BP_LIVE_MARKET_RETENTION_APPROVED"]="1"
        orig=socket.socket.connect
        def local(sock,address):
            assert isinstance(address,tuple) and address[0] in ("127.0.0.1","::1","localhost")
            return orig(sock,address)
        def query(self,action,symbol=None,**kwargs):return feed.query(action,symbol,**kwargs)
        with TemporaryDirectory() as folder,patch.dict(os.environ,env,clear=True),patch.object(socket.socket,"connect",local), \
             patch.object(WatchQuotes,"start",lambda self:None),patch.object(AccountCache,"start",lambda self:None), \
             patch.object(LiveSources,"status",policy),patch.object(LiveSources,"query",query):
            repo=Path(folder)/"research.sqlite3"
            put(Workspace(repo),[A])
            for attempt in range(3):
                if attempt==2:os.environ["BP_LIVE_MARKET_RETENTION_APPROVED"]="0"
                app,_=create_server(repo,0,desktop_only=True)
                cache=app.RequestHandlerClass.watch_quotes;cache.wall=clock.wall;cache.clock=clock.mono
                worker=Thread(target=app.serve_forever,daemon=True);worker.start()
                try:
                    if attempt==0:self.assertTrue(cache.step())
                    with closing(HTTPConnection("127.0.0.1",app.server_address[1],timeout=4)) as conn:
                        conn.request("GET","/api/v1/watch-quotes",headers={"X-BP-Local":"1"});response=conn.getresponse()
                        self.assertEqual(response.status,200);data=json.loads(response.read())
                    if attempt<2:
                        self.assertEqual(data["retention"],"approved")
                        self.assertEqual(data["rows"][0]["quote"]["price"],"12.58")
                        if attempt==1:self.assertEqual(data["rows"][0]["state"],"stale")
                    else:
                        self.assertEqual(data["retention"],"session")
                        self.assertIsNone(data["rows"][0]["quote"])
                finally:app.shutdown();app.server_close();worker.join(3)
            self.assertEqual(len(feed.calls),1)
    def test_actual_local_endpoint_and_scheduler_no_notification(self):
        clock=Clock();feed=Feed(clock)
        original=socket.socket.connect
        def local(sock,address):
            if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1","localhost"):raise AssertionError("external request")
            return original(sock,address)
        environment={k:v for k,v in os.environ.items() if not k.startswith("BP_")}
        def query(self,action,symbol=None,**kwargs):return feed.query(action,symbol,**kwargs)
        with TemporaryDirectory() as parent, patch.dict(os.environ,environment,clear=True), \
             patch.object(socket.socket,"connect",local), patch.object(WatchQuotes,"start",lambda self:None), \
             patch.object(AccountCache,"start",lambda self:None), patch.object(LiveSources,"status",lambda self:feed.status()), \
             patch.object(LiveSources,"query",query),patch.object(MarketAlerts,"observe",side_effect=AssertionError("background alert")):
            app,_=create_server(Path(parent)/"research.sqlite3",0,desktop_only=True)
            cache=app.RequestHandlerClass.watch_quotes;cache.wall=clock.wall;cache.clock=clock.mono
            thread=Thread(target=app.serve_forever,daemon=True);thread.start();port=app.server_address[1]
            def request(path,body=None,header=True):
                with closing(HTTPConnection("127.0.0.1",port,timeout=4)) as conn:
                    conn.request("POST" if body is not None else "GET",path,None if body is None else json.dumps(body),
                                 {"Content-Type":"application/json","Origin":f"http://127.0.0.1:{port}",**({"X-BP-Local":"1"} if header else {})})
                    r=conn.getresponse();return r.status,json.loads(r.read())
            try:
                self.assertEqual(request("/api/v1/watch-quotes",header=False)[0],403)
                self.assertEqual(request("/api/v1/watch-quotes",{})[0],403)
                self.assertEqual(request("/api/v1/watch-quotes?symbol="+A)[0],403)
                self.assertEqual(request("/api/v1/watch-quotes")[1]["rows"],[])
                self.assertEqual(request("/api/v1/workspace",{"version":1,"changes":{"watch":{"revision":0,"value":{"symbols":[A,BTC],"names":{}}}}})[0],200)
                cache.step();clock.advance(5);cache.step()
                data=request("/api/v1/watch-quotes")[1]
                self.assertEqual([r["quote"]["price"] for r in data["rows"]],["12.58","94321.20"])
                for _ in range(5):self.assertEqual(request("/api/v1/watch-quotes")[0],200)
                self.assertEqual(len(feed.calls),2)
                self.assertEqual(request("/api/v1/workspace",{"version":1,"changes":{"watch":{"revision":1,"value":{"symbols":[BTC],"names":{}}}}})[0],200)
                self.assertEqual([r["symbol"] for r in request("/api/v1/watch-quotes")[1]["rows"]],[BTC])
            finally:app.shutdown();app.server_close();thread.join(3)

if __name__=="__main__":unittest.main(verbosity=2)
