"""Fixed public BTC derivatives cache: synthetic feed + actual loopback HTTP only."""
from pathlib import Path
import importlib.util, unittest, json, os, socket
from contextlib import closing
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from threading import Thread, Event
from unittest.mock import patch
from beyondprice.derivatives_cache import KEY, clean
from beyondprice.market_overview import MarketOverview
from beyondprice.watch_quotes import WatchQuotes
from beyondprice.live import LiveSources, LiveError
from beyondprice.account_cache import AccountCache
from beyondprice.data.global_context import GlobalContext
from beyondprice.market_alerts import MarketAlerts
from beyondprice.server import create_server

spec=importlib.util.spec_from_file_location("existing_market_fixture",Path(__file__).with_name("verify-market-overview-cache.py"))
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
Clock=base.Clock;Feed=base.Feed;put=base.put
ID1="a"*32;ID2="b"*32
def lease(owner=ID1,active=True,generation=0):
    return {"section":KEY,"lease_id":owner,"active":active,"generation":generation}

class DerivativeFeed(Feed):
    def __init__(self,clock):
        super().__init__(clock);self.deriv_partial=False;self.deriv_limit=False;self.settlement=self.c.now+150
    def derivative(self):
        oi=dict(status="ok",source_at=self.c.iso(-1),retrieved_at=self.c.iso(),effective_available_at=None,contracts="123.25",btc="12.123",usd="456.7")
        f=dict(status="ok",source_at=self.c.iso(-1),retrieved_at=self.c.iso(),effective_available_at=None,forecast_rate="0.00000000000000000012345",
               settlement_at=self.c.iso(self.settlement-self.c.now),next_settlement_at=self.c.iso(self.settlement-self.c.now+3600),settlement_state="settled",last_settled_rate="-0.001")
        if self.deriv_partial:f={"status":"unavailable","error":"LIVE_PROVIDER_LIMITED" if self.deriv_limit else "LIVE_PROVIDER_UNAVAILABLE"}
        return dict(source="OKX_PUBLIC",venue="OKX",product="SWAP",instrument="BTC-USDT-SWAP",synthetic=False,status="partial" if self.deriv_partial else "ok",
                    retrieved_at=self.c.iso(),open_interest=oi,funding=f)
    def query(self,action,symbol=None,*,record_market=True):
        if action==KEY:
            assert symbol is None and record_market is False
            self.mark(KEY)
            return self.derivative()
        return super().query(action,symbol,record_market=record_market)

class Scope(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)
        self.c=Clock();self.f=DerivativeFeed(self.c);self.ws=base.Workspace(self.p/"research.sqlite3")
        self.ov=MarketOverview(self.f,self.f,clock=self.c.mono,wall=self.c.wall)
        self.cache=WatchQuotes(self.f,self.ws,self.p,clock=self.c.mono,wall=self.c.wall,overview=self.ov)
    def cycle(self,n=1):
        for _ in range(n):self.cache.cycle();self.c.advance(5)
    def entry(self):return self.ov.view()["entries"][KEY]
    def test_default_off_no_lease_no_sources_then_only_authorized(self):
        self.f.policy["okx_public"]=False
        self.assertFalse(self.ov.interest(lease())["accepted"]);self.cycle(3);self.assertEqual(self.f.calls,[])
        self.assertEqual(self.entry()["state"],"disabled");self.assertIsNone(self.entry()["data"])
        self.f.policy["okx_public"]=True;self.f._config_revision+=1;self.f._market_revision+=1
        self.cycle(2);self.assertEqual(self.f.calls,[])
        self.assertFalse(self.ov.interest(lease())["accepted"])
        for _ in range(5):self.assertTrue(self.ov.interest(lease(generation=1))["accepted"])
        self.assertEqual(self.f.calls,[]);self.cycle(3)
        self.assertEqual([x[1] for x in self.f.calls],[KEY]);self.assertEqual(self.entry()["data"]["instrument"],"BTC-USDT-SWAP")
        self.assertEqual(self.entry()["data"]["open_interest"]["btc"],"12.123")
        for _ in range(20):self.ov.view()
        self.assertEqual(len(self.f.calls),1);self.assertFalse((self.p/"market_overview.sqlite3").exists())
    def test_multi_tab_release_tombstones_and_capacity(self):
        self.assertTrue(self.ov.interest(lease())["accepted"]);self.assertTrue(self.ov.interest(lease(ID2))["accepted"])
        self.assertTrue(self.ov.interest(lease(active=False))["accepted"])
        self.assertFalse(self.ov.interest(lease())["accepted"])
        self.cycle(1);self.assertEqual(len(self.f.calls),1)
        self.ov.interest(lease(ID2,False));self.c.advance(300);self.cycle(3);self.assertEqual(len(self.f.calls),1)
        for n in range(8):self.assertTrue(self.ov.interest(lease(f"{n:032x}"))["accepted"])
        self.assertFalse(self.ov.interest(lease("f"*32))["accepted"])
        self.c.advance(76);self.cycle(3);self.assertEqual(len(self.f.calls),1)
    def test_refresh_failure_keeps_time_and_forecast_expires(self):
        self.ov.interest(lease());self.cycle();old=self.entry()["data"]
        self.c.advance(120);self.ov.interest(lease());self.f.deriv_partial=True;self.f.deriv_limit=True
        self.cycle();self.assertEqual(self.entry()["state"],"failed")
        self.assertEqual(self.entry()["data"]["retrieved_at"],old["retrieved_at"])
        self.assertEqual(self.entry()["data"]["funding"]["source_at"],old["funding"]["source_at"])
        self.assertGreaterEqual(self.cache.group_due["crypto"],self.c.tick+50)
        self.c.advance(31)
        self.assertIsNone(self.entry()["data"]["funding"]["forecast_rate"])
        self.assertEqual(self.entry()["data"]["funding"]["last_settled_rate"],"-0.001")
        self.assertEqual(len(self.f.calls),2)
    def test_authorization_generation_revokes_snapshot_and_inflight(self):
        self.ov.interest(lease());self.cycle();self.assertIsNotNone(self.entry()["data"])
        self.f.policy["okx_public"]=False;self.f._config_revision+=1;self.f._market_revision+=1
        self.assertEqual(self.entry()["state"],"disabled");self.assertIsNone(self.entry()["data"])
        self.f.policy["okx_public"]=True;self.f._config_revision+=1;self.f._market_revision+=1
        self.assertIsNone(self.entry()["data"]);self.assertFalse(self.ov.interest(lease(generation=0))["accepted"])
        self.c.advance(10);self.ov.interest(lease(ID2,generation=2))
        started,release=Event(),Event();self.f.hold=(started,release)
        th=Thread(target=self.cache.cycle);th.start()
        try:
            self.assertTrue(started.wait(3));self.assertFalse(self.cache.cycle())
            self.f._config_revision+=1;self.f._market_revision+=1;self.f.policy["okx_public"]=False
        finally:release.set();th.join(3)
        self.assertIsNone(self.entry()["data"])
    def test_projection_rejects_wrong_scope_dates_and_unsettled(self):
        raw=self.f.derivative();raw["private_account"]="excluded";raw["open_interest"]["private_key"]="excluded"
        got=clean(raw,self.c.wall(),self.f.status())
        self.assertNotIn("private_account",got);self.assertNotIn("private_key",got["open_interest"])
        for mutate in (lambda d:d.update(instrument="ETH-USDT-SWAP"),lambda d:d.update(synthetic=True),
                       lambda d:d["funding"].update(forecast_rate="1.2"),lambda d:d["funding"].update(settlement_state="processing"),
                       lambda d:d["open_interest"].update(source_at=self.c.iso(100))):
            raw=self.f.derivative();mutate(raw)
            with self.assertRaises(ValueError):clean(raw,self.c.wall(),self.f.status())
        for payload in ({"section":KEY},dict(lease(),symbol="ETH"),dict(lease(),lease_id="../../x"),dict(lease(),generation=True),dict(lease(),active=1)):
            with self.assertRaises(ValueError):self.ov.interest(payload)
    def test_stale_on_original_source_time(self):
        self.ov.interest(lease());self.cycle();old=self.entry()["data"]
        self.ov.interest(lease(active=False));self.c.advance(301);self.cycle()
        self.assertEqual(self.entry()["state"],"stale")
        self.assertEqual(self.entry()["data"]["retrieved_at"],old["retrieved_at"])
        self.assertEqual(self.entry()["data"]["open_interest"]["status"],"stale")
        self.assertIsNone(self.entry()["data"]["funding"]["forecast_rate"])


class ActualConfig(unittest.TestCase):
    def test_existing_okx_client_reset_cannot_reuse_prior_opt_in_cache(self):
        env={k:v for k,v in os.environ.items() if not k.startswith("BP_")}
        with TemporaryDirectory() as folder,patch.dict(os.environ,env,clear=True):
            live=LiveSources(Path(folder),allow_demo=False)
            self.assertFalse(live.status()["okx_public"])
            old=live._okx_derivatives
            live.configure({"action":"set_okx_public","enabled":True})
            first=live._okx_derivatives;self.assertIsNot(first,old)
            started,release=Event(),Event();errors=[];output=[]
            def delayed():
                started.set();release.wait(3);return {"fixture":"prior authorized client"}
            def worker():
                try:output.append(live.query(KEY,record_market=False))
                except LiveError as e:errors.append(e.code)
            with patch.object(first,"snapshot",delayed):
                th=Thread(target=worker);th.start()
                try:
                    self.assertTrue(started.wait(2))
                    live.configure({"action":"set_okx_public","enabled":False})
                    self.assertIsNot(live._okx_derivatives,first)
                    with self.assertRaises(LiveError):live.query(KEY,record_market=False)
                    live.configure({"action":"set_okx_public","enabled":True})
                    self.assertIsNot(live._okx_derivatives,first)
                finally:release.set();th.join(3)
            self.assertFalse(output);self.assertEqual(len(errors),1)
            second=live._okx_derivatives
            with patch.object(second,"snapshot",return_value={"fixture":"new authorized client"}):
                self.assertEqual(live.query(KEY,record_market=False),{"fixture":"new authorized client"})

class Http(unittest.TestCase):
    def test_real_loopback_guard_and_cache_only(self):
        c=Clock();f=DerivativeFeed(c);orig=socket.socket.connect
        def local(sock,address):
            assert isinstance(address,tuple) and address[0] in ("127.0.0.1","::1","localhost")
            return orig(sock,address)
        env={k:v for k,v in os.environ.items() if not k.startswith("BP_")}
        with TemporaryDirectory() as folder,patch.dict(os.environ,env,clear=True),patch.object(socket.socket,"connect",local), \
            patch.object(WatchQuotes,"start",lambda self:None),patch.object(AccountCache,"start",lambda self:None), \
            patch.object(LiveSources,"status",lambda self:f.status()),patch.object(LiveSources,"query",lambda self,action,symbol=None,**kw:f.query(action,symbol,**kw)), \
            patch.object(GlobalContext,"read",side_effect=AssertionError("unexpected macro")),patch.object(MarketAlerts,"observe",side_effect=AssertionError("unexpected alert")):
            app,_=create_server(Path(folder)/"research.sqlite3",0,desktop_only=True)
            handler=app.RequestHandlerClass;cache=handler.watch_quotes;overview=handler.market_overview
            cache.wall=overview.wall=c.wall;cache.clock=overview.clock=c.mono
            th=Thread(target=app.serve_forever,daemon=True);th.start();port=app.server_address[1];origin=f"http://127.0.0.1:{port}"
            def req(path,body=None,localhead=True,same=True):
                with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
                    conn.request("GET" if body is None else "POST",path,None if body is None else json.dumps(body),
                        {"Content-Type":"application/json","Origin":origin if same else "http://example.invalid",**({"X-BP-Local":"1"} if localhead else {})})
                    r=conn.getresponse();return r.status,json.loads(r.read())
            try:
                with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
                    conn.request("GET","/workbench/derivative-cache.js")
                    r=conn.getresponse();self.assertEqual(r.status,200);self.assertIn(b"MakeDerivativeCache",r.read())
                with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
                    conn.request("GET","/workbench/workspace.js")
                    r=conn.getresponse();self.assertEqual(r.status,200);self.assertIn(b"'derivative-cache.js','inline-market.js'",r.read())
                self.assertEqual(req("/api/v1/market-cache",localhead=False)[0],403)
                self.assertEqual(req("/api/v1/market-cache-interest",lease(),same=False)[0],403)
                self.assertEqual(req("/api/v1/market-cache-interest",dict(lease(),account_id="private"))[0],422)
                for _ in range(7):self.assertEqual(req("/api/v1/market-cache-interest",lease())[0],200)
                self.assertEqual(f.calls,[]);cache.cycle();c.advance(5)
                result=req("/api/v1/market-cache")[1]
                self.assertEqual(result["generation"],0);self.assertEqual(result["entries"][KEY]["data"]["instrument"],"BTC-USDT-SWAP")
                self.assertEqual([x[1] for x in f.calls],[KEY])
                for _ in range(5):req("/api/v1/market-cache")
                self.assertEqual(len(f.calls),1)
                self.assertEqual(req("/api/v1/market-cache-interest",lease(active=False))[0],200)
                c.advance(300);cache.cycle();self.assertEqual(len(f.calls),1)
            finally:app.shutdown();app.server_close();th.join(3)

if __name__=="__main__":unittest.main()
