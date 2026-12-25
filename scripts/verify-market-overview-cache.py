"""Synthetic shared market-cache producer, actual loopback HTTP and fixed scopes."""
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock, Thread, Event
from http.client import HTTPConnection
from unittest.mock import patch
import os,sys,socket,json,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from beyondprice.market_overview import MarketOverview, INDICES, MACRO, clean
from beyondprice.watch_quotes import WatchQuotes
from beyondprice.workspace import Workspace
from beyondprice.server import create_server
from beyondprice.live import LiveSources, LiveError
from beyondprice.data.global_context import GlobalContext
from beyondprice.market_alerts import MarketAlerts
from beyondprice.account_cache import AccountCache

START=datetime(2026,12,25,2,tzinfo=timezone.utc).timestamp()
A="600000.SH"; BTC="BTC-USDT"
class Clock:
    def __init__(self):self.now=START;self.tick=1000
    def wall(self):return self.now
    def mono(self):return self.tick
    def advance(self,n):self.now+=n;self.tick+=n
    def iso(self,n=0):return datetime.fromtimestamp(self.now+n,timezone.utc).isoformat().replace("+00:00","Z")
class Feed:
    def __init__(self,clock):
        self.c=clock;self._config_lock=RLock();self._config_revision=0;self._market_revision=0
        self.policy=dict(hithink_market=True,public_ashare_standby=False,okx_public=True,market_capture=False,galaxy_quote_standby_configured=False)
        self.calls=[];self.fail={};self.partial=False;self.hold=None
    def status(self):return dict(self.policy)
    def mark(self,key):
        self.calls.append((self.c.mono(),key))
        if self.hold:self.hold[0].set();self.hold[1].wait(3)
        if key in self.fail:raise LiveError(self.fail[key])
    def query(self,action,symbol=None,*,record_market=True):
        assert record_market is False
        self.mark(symbol or "btc")
        if action=="btc_ticker":return dict(synthetic=False,source="OKX_PUBLIC",venue="OKX",product="SPOT",instrument=BTC,kind="ticker",currency="USDT",
            last_price="95000",open_24h="92000",high_24h="96000",low_24h="91000",volume_24h_btc="20",turnover_24h_usdt="1900000",
            ticker_generated_at=self.c.iso(-1),retrieved_at=self.c.iso(),freshness="fresh")
        assert action=="a_quote" and symbol==A
        return dict(synthetic=False,source="HiThink Financial-API",venue="XSHG",market="CN_A",instrument_id=A,kind="quote",currency="CNY",
                    last_price="12.58",quote_state="reported",provider_batch_at=self.c.iso(-1),received_at=self.c.iso(),freshness="unverified")
    def index_quotes(self,symbol):
        self.mark("index" if symbol is None else "daily:"+symbol)
        base=dict(synthetic=False,market="CN_A_INDEX",source="HiThink Financial-API",provider_batch_at=self.c.iso(-1),received_at=self.c.iso())
        if symbol is None:
            return dict(**base,kind="index_snapshot",items=[dict(thscode=k,venue=v,status="unavailable") if self.partial and i==0 else
                dict(thscode=k,venue=v,status="reported",last_price=str(3000+i),price_change="1.2",price_change_ratio_pct="0.04",volume="999",turnover="1000")
                for i,(k,v) in enumerate(INDICES.items())])
        return dict(**base,kind="index_daily",thscode=symbol,venue=INDICES[symbol],interval="1d",items=[
            dict(trading_date=(datetime.fromtimestamp(self.c.now,timezone.utc).date()-timedelta(days=1)).isoformat(),open="3000",high="3100",low="2900",close="3050")])
    def read(self):
        self.mark("macro")
        return dict(scope="local_latest_observations",retrieved_at=self.c.iso(),series=[
            dict(id=k,unit=v[0],source=v[1],source_url=v[2],status="unavailable" if self.partial and i==0 else "available",
                 observation_date=None if self.partial and i==0 else "2026-12-22",release_date=None if self.partial and i==0 else "2026-12-23",
                 value=None if self.partial and i==0 else str(100+i))
            for i,(k,v) in enumerate(MACRO.items())])

def put(workspace,symbols):
    rev=workspace.get()["sections"]["watch"]["revision"]
    workspace.write({"watch":{"revision":rev,"value":{"symbols":symbols,"names":{}}}})

class Scope(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.parent=Path(self.tmp.name)
        self.c=Clock();self.f=Feed(self.c);self.ws=Workspace(self.parent/"research.sqlite3")
        self.ov=MarketOverview(self.f,self.f,clock=self.c.mono,wall=self.c.wall)
        self.cache=WatchQuotes(self.f,self.ws,self.parent,clock=self.c.mono,wall=self.c.wall,overview=self.ov)
    def cycle(self,n=1):
        for _ in range(n):self.cache.cycle();self.c.advance(5)
    def lease(self,index="000001.SH"):self.ov.interest(dict(section="overview",index=index))
    def data(self,key):return self.ov.view()["entries"][key]
    def test_no_interest_no_calls_and_fixed_scope(self):
        self.cycle(3);self.assertEqual(self.f.calls,[])
        self.lease();self.cycle(4)
        self.assertEqual([k for _,k in self.f.calls],["index","btc","daily:000001.SH"])
        self.assertEqual(self.data("index")["data"]["items"][0]["last_price"],"3000")
        self.assertEqual(self.data("daily:000001.SH")["data"]["items"][0]["close"],"3050")
        self.assertIsNone(self.data("daily:000300.SH")["data"])
        for _ in range(8):self.ov.view()
        self.assertEqual(len(self.f.calls),3)
        with self.assertRaises(ValueError):self.ov.interest(dict(section="overview",index="999999.SH"))
        with self.assertRaises(ValueError):self.ov.interest(dict(section="macro",symbol=A))
        self.c.advance(100);self.cycle(3);self.assertEqual(len(self.f.calls),3)
    def test_btc_self_selected_shares_one_scheduler_and_global_gap(self):
        put(self.ws,[A,BTC]);self.lease();self.cycle(9)
        calls=self.f.calls
        self.assertTrue(all(b[0]-a[0]>=5 for a,b in zip(calls,calls[1:])))
        self.assertEqual(self.data("btc")["data"]["last_price"],"95000")
        row=next(x for x in self.cache.view()["rows"] if x["symbol"]==BTC)
        self.assertEqual(row["quote"]["price"],"95000")
        times=[t for t,k in calls if k=="btc"];self.assertTrue(all(b-a>=30 for a,b in zip(times,times[1:])))
        self.assertIn(A,[k for _,k in calls]);self.assertIn("index",[k for _,k in calls])
    def test_add_btc_reuses_recent_overview_receipt(self):
        self.lease();self.cycle(2);self.assertEqual([k for _,k in self.f.calls],["index","btc"])
        put(self.ws,[BTC]);self.cycle(1)
        row=self.cache.view()["rows"][0]
        self.assertEqual(row["quote"]["price"],"95000")
        self.assertEqual(sum(k=="btc" for _,k in self.f.calls),1)
    def test_generation_failure_and_partial_preserve_source_time(self):
        self.lease();self.cycle(3);old=self.data("index")["data"]
        self.c.advance(61);self.lease();self.f.partial=True;self.cycle(4)
        item=self.data("index")["data"]["items"][0]
        self.assertTrue(item["cache_previous"]);self.assertEqual(item["last_price"],old["items"][0]["last_price"])
        self.assertEqual(item["cache_received_at"],old["received_at"])
        self.f.policy["hithink_market"]=False;self.f._market_revision+=1;self.f._config_revision+=1
        self.assertIsNone(self.data("index")["data"])
        self.f.policy["hithink_market"]=True;self.f._market_revision+=1;self.f._config_revision+=1
        self.assertEqual(self.data("index")["state"],"stale")
        self.f.partial=False;self.f.fail["index"]="HITHINK_UNAVAILABLE"
        self.lease();self.cycle(4);self.assertEqual(self.data("index")["state"],"failed")
        self.assertEqual(self.data("index")["data"]["items"][0]["last_price"],"3000")
    def test_macro_partial_uses_old_item_without_fake_observation_date(self):
        self.ov.interest(dict(section="macro"));self.cycle()
        original=self.data("macro")["data"]["series"][0]
        self.c.advance(901);self.ov.interest(dict(section="macro"));self.f.partial=True;self.cycle()
        row=self.data("macro")["data"]["series"][0]
        self.assertTrue(row["cache_previous"]);self.assertEqual(row["observation_date"],original["observation_date"]);self.assertEqual(row["status"],"stale")
        self.assertEqual([k for _,k in self.f.calls],["macro","macro"])
    def test_known_closed_no_repeated_index_unknown_no_fetch(self):
        self.c.now=datetime(2026,12,26,2,tzinfo=timezone.utc).timestamp()
        self.f.policy["okx_public"]=False;self.lease();self.cycle(5)
        self.assertEqual([k for _,k in self.f.calls],["index","daily:000001.SH"]);self.assertEqual(self.data("index")["state"],"closed")
        self.c.advance(3600);self.lease();self.cycle(4)
        self.assertEqual(len(self.f.calls),2)
        self.c.now=datetime(2028,1,4,2,tzinfo=timezone.utc).timestamp();self.c.tick+=2*86400
        self.lease();self.cycle(4);self.assertEqual(len(self.f.calls),2)
        self.assertEqual(self.data("index")["state"],"unknown_calendar")
    def test_index_limit_shares_stock_embargo_but_btc_works(self):
        put(self.ws,[A]);self.lease();self.f.fail["index"]="HITHINK_RATE_LIMIT";self.cycle(3)
        self.assertEqual([k for _,k in self.f.calls],["index","btc"])
        self.c.advance(61);self.lease();self.cycle(4)
        self.assertIn(A,[k for _,k in self.f.calls])
    def test_inflight_config_fence_and_singleflight(self):
        self.lease();started,release=Event(),Event();self.f.hold=(started,release)
        worker=Thread(target=self.cache.cycle);worker.start()
        try:
            self.assertTrue(started.wait(2));self.assertFalse(self.cache.cycle())
            self.f._market_revision+=1;self.f._config_revision+=1
        finally:release.set();worker.join(3)
        self.assertIsNone(self.data("index")["data"])
    def test_backward_same_source_batch_and_old_generation_not_reaccepted(self):
        self.lease();self.cycle(3)
        old=self.data("index")["data"];self.c.advance(60)
        raw=self.f.index_quotes(None);raw["provider_batch_at"]=self.c.iso(-100)
        self.assertFalse(self.ov.accept("index",raw,self.f.status(),0,self.c.wall()))
        self.assertEqual(self.data("index")["data"],old)
        self.f._market_revision=1;self.f._config_revision=1
        self.assertEqual(self.data("index")["state"],"stale")
        self.assertFalse(self.ov.accept("index",self.f.index_quotes(None),self.f.status(),0,self.c.wall()))
    def test_schema_rejects_today_and_scope(self):
        d=self.f.index_quotes("000001.SH")
        d["items"][0]["trading_date"]="2026-12-25"
        with self.assertRaises(ValueError):clean("daily:000001.SH",d,self.c.wall(),self.f.status())
        with self.assertRaises(ValueError):clean("daily:000300.SH",d,self.c.wall(),self.f.status())
        with self.assertRaises(ValueError):clean("index",{"bad":"scope"},self.c.wall(),self.f.status())
    def test_no_new_disk_even_when_retention_is_approved(self):
        self.f.policy["market_capture"]=True
        self.lease();self.cycle(4)
        self.assertFalse((self.parent/"market_overview.sqlite3").exists())
        fresh=MarketOverview(self.f,self.f,clock=self.c.mono,wall=self.c.wall)
        self.assertIsNone(fresh.view()["entries"]["index"]["data"])
class Http(unittest.TestCase):
    def test_loopback_lease_and_get_never_fetch_provider(self):
        c=Clock();f=Feed(c);orig=socket.socket.connect
        def local(sock,address):
            assert isinstance(address,tuple) and address[0] in ("127.0.0.1","::1","localhost")
            return orig(sock,address)
        env={k:v for k,v in os.environ.items() if not k.startswith("BP_")}
        with TemporaryDirectory() as folder,patch.dict(os.environ,env,clear=True),patch.object(socket.socket,"connect",local), \
            patch.object(WatchQuotes,"start",lambda self:None),patch.object(AccountCache,"start",lambda self:None), \
            patch.object(LiveSources,"status",lambda self:f.status()),patch.object(LiveSources,"index_quotes",lambda self,symbol:f.index_quotes(symbol)), \
            patch.object(LiveSources,"query",lambda self,action,symbol=None,**kw:f.query(action,symbol,**kw)), \
            patch.object(GlobalContext,"read",lambda self:f.read()),patch.object(MarketAlerts,"observe",side_effect=AssertionError("unexpected alert")):
            app,_=create_server(Path(folder)/"research.sqlite3",0,desktop_only=True)
            handler=app.RequestHandlerClass;cache=handler.watch_quotes;overview=handler.market_overview
            cache.wall=overview.wall=c.wall;cache.clock=overview.clock=c.mono
            th=Thread(target=app.serve_forever,daemon=True);th.start();port=app.server_address[1];origin=f"http://127.0.0.1:{port}"
            def request(path,body=None,localhead=True,same=True):
                with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
                    conn.request("GET" if body is None else "POST",path,None if body is None else json.dumps(body),
                        {"Content-Type":"application/json","Origin":origin if same else "http://example.invalid",**({"X-BP-Local":"1"} if localhead else {})})
                    r=conn.getresponse();return r.status,json.loads(r.read())
            try:
                self.assertEqual(request("/api/v1/market-cache",localhead=False)[0],403)
                self.assertEqual(request("/api/v1/market-cache-interest",{"section":"macro"},same=False)[0],403)
                self.assertEqual(request("/api/v1/market-cache-interest",{"section":"overview","index":"wrong"})[0],422)
                for _ in range(4):self.assertEqual(request("/api/v1/market-cache-interest",{"section":"overview","index":"000001.SH"})[0],200)
                self.assertEqual(f.calls,[])
                for _ in range(6):cache.cycle();c.advance(5)
                result=request("/api/v1/market-cache")[1]
                self.assertEqual(result["entries"]["index"]["data"]["items"][0]["last_price"],"3000")
                self.assertEqual(result["entries"]["btc"]["data"]["last_price"],"95000")
                self.assertEqual(result["entries"]["daily:000001.SH"]["data"]["items"][0]["close"],"3050")
                before=list(f.calls)
                for _ in range(4):self.assertEqual(request("/api/v1/market-cache")[0],200)
                self.assertEqual(before,f.calls)
                self.assertEqual(request("/api/v1/market-cache-interest",{"section":"macro"})[0],200)
                cache.cycle();self.assertEqual(request("/api/v1/market-cache")[1]["entries"]["macro"]["data"]["series"][0]["value"],"100")
            finally:app.shutdown();app.server_close();th.join(5)
if __name__=="__main__":unittest.main(verbosity=2)
