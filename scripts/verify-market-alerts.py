"""Loopback, synthetic market alert acceptance. No provider or external network."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4
import json
import os
import socket
import sqlite3
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from beyondprice.server import create_server
from beyondprice.market_alerts import sample,quiet
from beyondprice.notifications import MESSAGES,payload_for

RULE="/api/v1/market-alerts"
IM="/api/v1/notifications"
WATCH="/api/v1/workspace"
LIVE="/api/v1/live/query"
START=datetime(2026,12,25,2,0,tzinfo=timezone.utc).timestamp()
URLS={"dingtalk":"https://oapi.dingtalk.com/robot/send?access_token=SYNTHETIC_MARKET_TEST",
      "feishu":"https://open.feishu.cn/open-apis/bot/v2/hook/SYNTHETIC_MARKET_TEST"}

def stamp(t):return datetime.fromtimestamp(t,timezone.utc).isoformat().replace("+00:00","Z")
def stock(now):
    return dict(synthetic=False,source="Tencent Quote",market="CN_A",venue="XSHG",currency="CNY",
                kind="quote",instrument_id="600000.SH",last_price="12.5",symbol_time=stamp(now-1),
                received_at=stamp(now),freshness="source_timestamp_validated",quote_state="reported")
def btc(now):
    return dict(synthetic=False,source="OKX_PUBLIC",venue="OKX",product="SPOT",instrument="BTC-USDT",
                currency="USDT",kind="ticker",last_price="108",open_24h="100",ticker_generated_at=stamp(now-1),
                retrieved_at=stamp(now),freshness="fresh")

class Scope(unittest.TestCase):
    def test_contracts_and_quiet(self):
        self.assertEqual(str(sample("a_quote","600000.SH",stock(START),START)[1]),"12.5")
        self.assertEqual(sample("btc_ticker",None,btc(START),START)[2],8)
        for changed in ({"synthetic":True},{"source":"HiThink Financial-API","symbol_time":None,"provider_batch_at":stamp(START)},
                        {"instrument_id":"000001.SZ"},{"currency":"USD"},{"kind":"daily"},{"stale":True},
                        {"symbol_time":stamp(START-60)},{"symbol_time":stamp(START+1)},{"received_at":stamp(START+1)},
                        {"last_price":"NaN"},{"quote_state":"no_quote"},{"source":"private"}):
            self.assertIsNone(sample("a_quote","600000.SH",{**stock(START),**changed},START))
        for date in (datetime(2026,12,26,2,tzinfo=timezone.utc), datetime(2026,12,25,4,tzinfo=timezone.utc),
                     datetime(2027,1,4,2,tzinfo=timezone.utc)):
            now=date.timestamp()
            self.assertIsNone(sample("a_quote","600000.SH",stock(now),now))
        self.assertIsNone(sample("btc_ticker",None,{**btc(START),"product":"SWAP"},START))
        self.assertIsNone(sample("btc_ticker",None,{**btc(START),"freshness":"stale"},START))
        self.assertTrue(quiet(START,"09:00","11:00"))
        self.assertFalse(quiet(START,"22:00","08:00"))
        midnight=datetime(2026,12,25,16,30,tzinfo=timezone.utc).timestamp()
        self.assertTrue(quiet(midnight,"22:00","08:00"))
        self.assertTrue(quiet(START,"10:00","11:00"))
        self.assertFalse(quiet(START,"08:00","10:00"))

class Http(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.workspace=self.root/"workspace";self.master=self.root/"master"
        self.master.write_bytes(b"m"*32);self.master.chmod(0o400)
        env=patch.dict(os.environ,{k:v for k,v in os.environ.items() if not k.startswith("BP_")},clear=True)
        env.start();self.addCleanup(env.stop)
        self.clock=START
        for module in ("market_alerts","notifications"):
            timer=patch("beyondprice."+module+".time",lambda:self.clock);timer.start();self.addCleanup(timer.stop)
        self.sent=[];self.snapshots=[]
        def transport(channel,url,secret,event):
            if event=="market_threshold":
                _,_,body=payload_for(channel,url,secret,event,now=self.clock)
                message=json.dumps(body,ensure_ascii=False)
                for forbidden in ("600000.SH","BTC-USDT","12.5","108","100","account","position","PRIVATE"):
                    assert forbidden not in message,message
            self.sent.append((channel,event));return "accepted"
        self.mock=transport
        def quote(action,symbol=None,**kwargs):
            if not self.snapshots:raise AssertionError("unexpected provider invocation")
            expected,record=self.snapshots.pop(0)
            assert expected==(action,symbol),(expected,action,symbol)
            return record
        upstream=patch("beyondprice.live.LiveSources.query",side_effect=quote)
        self.upstream=upstream.start();self.addCleanup(upstream.stop)

    @contextmanager
    def server(self,allow=True):
        with patch.dict(os.environ,{"BP_CREDENTIAL_MASTER_FILE":str(self.master)}):
            app,_=create_server(self.workspace/"research.sqlite3",0,desktop_only=True,
                                notification_transport=self.mock if allow else None)
            thread=Thread(target=app.serve_forever,daemon=True);thread.start();port=app.server_address[1]
            def api(path,data=None,*,status=200,local=True,origin=True):
                headers={"Content-Type":"application/json"}
                if local:headers["X-BP-Local"]="1"
                if origin:headers["Origin"]=f"http://127.0.0.1:{port}"
                with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
                    conn.request("GET" if data is None else "POST",path,None if data is None else json.dumps(data),headers)
                    resp=conn.getresponse();raw=resp.read();self.assertEqual(status,resp.status,raw)
                    if path.endswith(".js"):return raw
                    return json.loads(raw)
            try:yield api
            finally:app.shutdown();app.server_close();thread.join(timeout=5)

    def watch(self,api,symbols,revision=0):
        return api(WATCH,{"version":1,"changes":{"watch":{"revision":revision,"value":{"symbols":symbols,"names":{}}}}})

    def rule(self,api,*,symbol="600000.SH",metric="price",value="12",channels=None,start=None,end=None,status=200):
        return api(RULE,dict(action="save",id=uuid4().hex,version=None,symbol=symbol,metric=metric,
                             operator="gte",threshold=value,cooldown_minutes=1,quiet_start=start,quiet_end=end,
                             channels=channels or ["dingtalk"]),status=status)

    def enable(self,api,rule):
        return api(RULE,dict(action="enable",id=rule["id"],version=rule["version"],consent=True))

    def matching(self,api,id_):
        return next(r for r in api(RULE)["rules"] if r["id"]==id_)

    def query(self,api,action,symbol,record,*,origin=True):
        self.snapshots.append(((action,symbol),record))
        body={"action":action,**({"symbol":symbol} if symbol else {})}
        result=api(LIVE,body,origin=origin)
        self.assertEqual(record,result)
        return result

    def until(self,predicate):
        end=monotonic()+5
        while monotonic()<end:
            if predicate():return
            sleep(.1)
        self.fail("mock acceptance did not settle")

    def channels(self,api):
        for channel,url in URLS.items():
            state=api(IM,dict(action="save",channel=channel,version=None,url=url,secret=""))
            version=next(c["version"] for c in state["channels"] if c["channel"]==channel)
            api(IM,dict(action="test",channel=channel,version=version,consent=True,event_id=uuid4().hex))
        self.until(lambda: all(c in api(RULE)["available_channels"] for c in URLS))
        self.assertEqual(2,len(self.sent));self.clock+=10

    def test_default_off_and_local_only(self):
        with self.server(allow=False) as api:
            api(RULE,status=403,local=False)
            api(RULE+"?x=1",status=400)
            api(RULE,{"action":"save"},status=403,origin=False)
            self.rule(api,status=409)
            self.watch(api,["600000.SH"])
            rule=self.rule(api)["rules"][0]
            self.assertFalse(rule["enabled"])
            api(RULE,dict(action="enable",id=rule["id"],version=rule["version"],consent=True),status=403)
            self.assertEqual(0,self.upstream.call_count)
            self.query(api,"a_quote","600000.SH",stock(self.clock))
            self.assertEqual(1,self.upstream.call_count)
            self.assertEqual([],self.sent)
            self.assertEqual([],api(IM)["deliveries"])

    def test_fanout_freshness_replay_restart_and_removal(self):
        with self.server() as api:
            self.watch(api,["600000.SH","BTC-USDT"]);self.channels(api)
            self.rule(api,symbol="600000.SH",metric="change_24h_pct",status=422)
            rule=self.rule(api,channels=list(URLS))["rules"][0]
            api(RULE,dict(action="enable",id=rule["id"],version=rule["version"],consent=False),status=403)
            enabled=self.enable(api,rule)["rules"][0]
            self.clock+=10
            # Missing per-symbol time cannot be replaced by provider batch/receipt.
            self.query(api,"a_quote","600000.SH",{**stock(self.clock),"source":"HiThink Financial-API","symbol_time":None,"provider_batch_at":stamp(self.clock)})
            self.assertEqual("not_fresh",self.matching(api,rule["id"])["last_result"])
            self.query(api,"a_quote","600000.SH",stock(self.clock),origin=False)
            self.assertEqual(2,len(self.sent))
            good=stock(self.clock);self.query(api,"a_quote","600000.SH",good)
            self.until(lambda:len(self.sent)==4)
            self.assertEqual({"dingtalk","feishu"},{c for c,e in self.sent if e=="market_threshold"})
            self.query(api,"a_quote","600000.SH",good)
            self.clock+=10;self.query(api,"a_quote","600000.SH",stock(self.clock))
            self.assertEqual("cooldown",self.matching(api,rule["id"])["last_result"])
            self.assertEqual(4,len(self.sent))
            self.clock+=70;self.query(api,"a_quote","600000.SH",stock(self.clock))
            self.until(lambda:len(self.sent)==6)
            self.assertEqual(6,len(api(IM)["deliveries"]))
            self.assertNotIn(b"12.5",(self.workspace/"ai-research.sqlite3").read_bytes())
            self.assertEqual(2,len(api(RULE)["available_channels"]))
            # Fresh rule in quiet time; BTC percent baseline has explicit 24h semantics.
            rule2=self.rule(api,symbol="BTC-USDT",metric="change_24h_pct",value="5",start="09:00",end="11:00")["rules"][-1]
            self.enable(api,rule2);self.clock+=10
            self.query(api,"btc_ticker",None,btc(self.clock))
            self.assertEqual("quiet",self.matching(api,rule2["id"])["last_result"])
            self.assertEqual(6,len(self.sent))
            self.assertIn(b"data-market-rules",api("/workbench/market-alert-settings.js"))
        with self.server() as api:
            current=self.matching(api,rule["id"]);self.assertTrue(current["enabled"])
            self.assertEqual(6,len(self.sent))
            self.query(api,"a_quote","600000.SH",stock(self.clock-10))
            self.assertEqual(6,len(self.sent))
            self.watch(api,["BTC-USDT"],revision=1)
            self.assertFalse(self.matching(api,rule["id"])["enabled"])
            self.assertEqual("watch_removed",self.matching(api,rule["id"])["last_result"])
            self.watch(api,["BTC-USDT","600000.SH"],revision=2)
            self.clock+=100;self.query(api,"a_quote","600000.SH",stock(self.clock))
            self.assertEqual(6,len(self.sent))
            # A threshold triggers without any research-completion subscription.
            r=self.rule(api,symbol="BTC-USDT",metric="change_24h_pct",value="5")["rules"][-1]
            self.enable(api,r);self.clock+=10
            self.query(api,"btc_ticker",None,btc(self.clock))
            self.until(lambda:len(self.sent)==7)
            self.assertTrue(any(c["market_subscribed"] for c in api(IM)["channels"] if c["configured"]))
            c=next(c for c in api(IM)["channels"] if c["channel"]=="dingtalk")
            api(IM,dict(action="disable",channel="dingtalk",version=c["version"]))
            self.assertFalse(self.matching(api,r["id"])["enabled"])
            self.assertFalse(self.matching(api,rule2["id"])["enabled"])
            self.assertEqual(7,len(self.sent))

    def test_queue_cancel_and_expiry(self):
        with self.server() as api:
            self.watch(api,["600000.SH"]);self.channels(api)
            first=self.rule(api)["rules"][0];self.enable(api,first);self.clock+=10
            self.query(api,"a_quote","600000.SH",stock(self.clock));self.until(lambda:len(self.sent)==3)
            second=self.rule(api)["rules"][-1];self.enable(api,second);self.clock+=2
            self.query(api,"a_quote","600000.SH",stock(self.clock))
            second=self.matching(api,second["id"]);self.assertEqual("queued",second["last_result"])
            api(RULE,dict(action="disable",id=second["id"],version=second["version"]))
            self.assertIn("canceled",[d["state"] for d in api(IM)["deliveries"]])
            self.assertEqual(3,len(self.sent))
            third=self.rule(api)["rules"][-1];self.enable(api,third);self.clock+=2
            self.query(api,"a_quote","600000.SH",stock(self.clock))
            self.assertEqual("queued",self.matching(api,third["id"])["last_result"])
            self.clock+=60
            self.until(lambda:"expired" in [d["state"] for d in api(IM)["deliveries"]])
            self.assertEqual(3,len(self.sent))

if __name__=="__main__":
    original=socket.socket.connect
    def loopback_only(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise AssertionError("non-loopback blocked")
        return original(sock,address)
    with patch.object(socket.socket,"connect",loopback_only):
        unittest.main(verbosity=2)
