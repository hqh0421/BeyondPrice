"""Synthetic-only IM HTTP acceptance. No provider, account, or model network."""
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import socket
from unittest.mock import patch
from uuid import uuid4
import base64
import hashlib
import hmac
import json
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.notifications import Notifications, NotificationError, deliver, endpoint, payload_for, MESSAGES
from beyondprice.server import create_server

PATH = "/api/v1/notifications"
KEYS = {
    "dingtalk": "https://oapi.dingtalk.com/robot/send?access_token=SYNTHETIC_DING_FIXTURE",
    "feishu": "https://open.feishu.cn/open-apis/bot/v2/hook/SYNTHETIC_FEISHU_FIXTURE",
    "wecom": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=SYNTHETIC_WECOM_FIXTURE",
}
SECRET = "SYNTHETIC_SIGN_FIXTURE"
QUESTION = "PRIVATE_QUESTION_SYNTHETIC"
ANSWER = "PRIVATE_ANSWER_SYNTHETIC"

class Wire(unittest.TestCase):
    def test_signed_payloads_and_strict_receipts(self):
        host, path, body = payload_for("feishu", KEYS["feishu"], SECRET, "test", now=1599360473)
        self.assertEqual("open.feishu.cn", host)
        self.assertNotIn("?", path)
        # Fixed vector derived independently from the official HMAC construction.
        self.assertEqual("rQbjOchjNINK3fN2FuhGqyWArB38JP/gn4CQfu8t2LA=",body["sign"])
        self.assertEqual("1599360473", body["timestamp"])
        _, path, body = payload_for("dingtalk", KEYS["dingtalk"], SECRET, "test", now=1234)
        self.assertIn("timestamp=1234000&sign=", path)
        from urllib.parse import parse_qs, urlsplit
        signed = parse_qs(urlsplit(path).query)["sign"][0]
        self.assertEqual(base64.b64encode(hmac.digest(SECRET.encode(), ("1234000\n"+SECRET).encode(), "sha256")).decode(), signed)
        self.assertEqual({"msgtype":"text","text":{"content":MESSAGES["test"]}},body)
        for channel in KEYS:
            code = "code" if channel == "feishu" else "errcode"
            for response, result in (({code:0},"accepted"),({code:1},"rejected"),({},"uncertain"),
                                     ({code:False},"uncertain"),({code:"0"},"uncertain")):
                with patch("beyondprice.notifications._post", return_value=("response",response)):
                    self.assertEqual(result,deliver(channel,KEYS[channel], "", "research_completed"))
        with patch("beyondprice.notifications._post",return_value=("response",{"code":0,"StatusCode":1})):
            self.assertEqual("rejected",deliver("feishu",KEYS["feishu"],"","test"))

    def test_rejects_wrong_hosts_paths_and_url_tricks(self):
        for url in ("http://oapi.dingtalk.com/robot/send?access_token=SYNTHETIC_DING_FIXTURE",
                    "https://oapi.dingtalk.com.evil.invalid/robot/send?access_token=SYNTHETIC_DING_FIXTURE",
                    "https://oapi.dingtalk.com@127.0.0.1/robot/send?access_token=SYNTHETIC_DING_FIXTURE",
                    KEYS["dingtalk"]+"&x=1", KEYS["dingtalk"]+"#fragment", KEYS["dingtalk"].replace("/robot/","/"),
                    KEYS["dingtalk"].replace(".com/",".com:443/"), KEYS["dingtalk"].replace("access_token","%61ccess_token")):
            with self.assertRaises(NotificationError):
                endpoint("dingtalk",url)
        with self.assertRaises(NotificationError):payload_for("wecom",KEYS["wecom"],SECRET,"test")

    def test_dns_private_and_mixed_addresses_fail_closed(self):
        from beyondprice.notifications import _resolve_public
        for ips in (["127.0.0.1"],["8.8.8.8","192.168.1.1"],["169.254.169.254"],["224.0.0.1"],["198.18.0.1"]):
            records = [(2,1,6,"",(ip,443)) for ip in ips]
            with patch("beyondprice.notifications.socket.getaddrinfo",return_value=records):
                self.assertIsNone(_resolve_public("oapi.dingtalk.com"))
        with patch("beyondprice.notifications.socket.getaddrinfo",return_value=[(2,1,6,"",("8.8.8.8",443))]):
            self.assertEqual("8.8.8.8",_resolve_public("oapi.dingtalk.com"))

class Http(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root=Path(temp.name); self.workspace=self.root/"workspace"
        self.master=self.root/"master"; self.master.write_bytes(b"a"*32); self.master.chmod(0o400)
        self.env=patch.dict(os.environ,{key:value for key,value in os.environ.items() if not key.startswith("BP_")},clear=True)
        self.env.start();self.addCleanup(self.env.stop)
        self.clock=10000.0
        mocked_clock=patch("beyondprice.notifications.time",lambda:self.clock)
        mocked_clock.start();self.addCleanup(mocked_clock.stop)
        self.calls=[]
        self.fail_channel=None
        def transport(channel,url,secret,event):
            self.calls.append((channel,url,secret,event))
            host,target,body=payload_for(channel,url,secret,event,now=self.clock)
            serialized=json.dumps(body,ensure_ascii=False)
            for forbidden in (QUESTION,ANSWER,"SYNTHETIC_SIGN_FIXTURE","access_token="):
                self.assertNotIn(forbidden,serialized)
            if channel==self.fail_channel:
                raise RuntimeError("synthetic ambiguous send")
            return "accepted"
        self.mock=transport

    @contextmanager
    def server(self, *, allow=True, master=True, desktop=True, test_only=False):
        env={"BP_CREDENTIAL_MASTER_FILE":str(self.master)} if master else {}
        if test_only:
            # Exercise the deployment gate itself, not transport injection.
            assert not allow
            env["BP_ENABLE_IM_TEST_DELIVERY"]="1"
        with patch.dict(os.environ,env), patch("beyondprice.notifications.deliver", self.mock):
            app,_=create_server(self.workspace/"research.sqlite3",0,desktop_only=desktop,
                                notification_transport=self.mock if allow else None)
            thread=Thread(target=app.serve_forever,daemon=True);thread.start()
            port=app.server_address[1]
            def api(data=None,status=200,*,local=True,origin=True,path=PATH,method=None):
                headers={"Content-Type":"application/json"}
                if local:headers["X-BP-Local"]="1"
                if origin:headers["Origin"]=f"http://127.0.0.1:{port}"
                with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
                    conn.request(method or ("POST" if data is not None else "GET"),path,None if data is None else json.dumps(data),headers)
                    resp=conn.getresponse();raw=resp.read()
                    for value in [*KEYS.values(),SECRET]:
                        self.assertNotIn(value.encode(),raw)
                    self.assertEqual(status,resp.status,raw)
                    if path.endswith(".js"):return raw
                    return json.loads(raw)
            try:yield api
            finally:
                app.shutdown();app.server_close();thread.join(5)

    @staticmethod
    def channel(state,key):
        return next(c for c in state["channels"] if c["channel"]==key)

    def save(self,api,key,version=None):
        state=api({"action":"save","channel":key,"version":version,"url":KEYS[key],"secret":"" if key=="wecom" else SECRET})
        return self.channel(state,key)["version"]

    def wait(self,api,predicate):
        end=monotonic()+5
        while monotonic()<end:
            state=api()
            if predicate(state):return state
            sleep(.1)
        self.fail("Mock delivery did not reach expected state")

    def test_gate_off_remains_local_and_vault_locked(self):
        with self.server(allow=False) as api:
            self.assertFalse(api()["delivery_allowed"])
            self.assertFalse(api()["test_allowed"])
            self.assertEqual("ready",api()["vault_state"])
            self.assertEqual("LOCAL_ONLY",api(local=False,status=403)["code"])
            version=self.save(api,"dingtalk")
            api({"action":"test","channel":"dingtalk","version":version,"event_id":uuid4().hex,"consent":True},status=403)
            api({"action":"enable","channel":"dingtalk","version":version,"consent":True},status=403)
            self.assertEqual([],self.calls)
            self.assertEqual([],api()["deliveries"])
        with self.server(allow=False,master=False) as api:
            self.assertEqual("locked",api()["vault_state"])
            api({"action":"save","channel":"wecom","version":None,"url":KEYS["wecom"],"secret":""},status=409)
            self.assertFalse(self.channel(api(),"dingtalk")["enabled"])
        with self.server(allow=False,master=False,test_only=True) as api:
            self.assertTrue(api()["test_allowed"])
            self.assertFalse(api()["delivery_allowed"])
            self.assertEqual("locked",api()["vault_state"])
            self.assertEqual("IM_VAULT_LOCKED",api({"action":"test","channel":"dingtalk","version":version,
                "event_id":uuid4().hex,"consent":True},status=409)["code"])
            self.assertEqual([],self.calls)

    def test_explicit_test_only_gate_cancels_startup_tests_and_holds_automatic_events(self):
        with self.server(allow=False) as api:
            version=self.save(api,"dingtalk")
            self.assertFalse(api()["test_allowed"])
        # Simulate a former authorized automatic subscription and its queued work.
        # Seed only the temporary fixture database; the provider remains mocked.
        old_test, research, market = (uuid4().hex for _ in range(3))
        with closing(sqlite3.connect(self.workspace/"ai-research.sqlite3")) as db, db:
            db.execute("UPDATE im_channels SET enabled=1,tested=1 WHERE channel='dingtalk'")
            for event_id,event in ((old_test,"test"),(research,"research_completed"),(market,"market_threshold")):
                db.execute("INSERT INTO im_deliveries VALUES (?,?,?,?,'queued',?,?)",
                           ("dingtalk",event_id,version,event,self.clock-60,self.clock-60))
        with patch("beyondprice.market_alerts.MarketAlerts.dispatch_state", return_value="sending") as automatic_dispatch:
            with self.server(allow=False,test_only=True) as api:
                state=api()
                self.assertTrue(state["test_allowed"])
                self.assertFalse(state["delivery_allowed"])
                self.assertEqual("ready",state["vault_state"])
                self.assertTrue(self.channel(state,"dingtalk")["enabled"])
                self.assertEqual("canceled",next(r["state"] for r in state["deliveries"] if r["event"]=="test"))
                self.assertEqual(2,sum(r["state"]=="queued" for r in state["deliveries"]))
                self.assertEqual([],self.calls)
                # Replaying the canceled old request cannot recreate a send.
                test={"action":"test","channel":"dingtalk","version":version,"event_id":old_test,"consent":True}
                api(test)
                self.assertEqual([],self.calls)
                test={**test,"event_id":uuid4().hex}
                self.assertEqual("IM_CONSENT_REQUIRED",api({**test,"consent":False},status=403)["code"])
                self.assertEqual("IM_CONFIGURATION_CHANGED",api({**test,"version":uuid4().hex},status=409)["code"])
                api(test,origin=False,status=403)
                self.assertEqual([],self.calls)
                self.assertEqual("IM_DELIVERY_DISABLED",api({"action":"enable","channel":"dingtalk",
                    "version":version,"consent":True},status=403)["code"])
                api(test);api(test)
                self.assertEqual("IM_TEST_RATE_LIMIT",api({**test,"event_id":uuid4().hex},status=429)["code"])
                state=self.wait(api,lambda s:sum(r["event"]=="test" and r["state"]=="accepted" for r in s["deliveries"])==1)
                self.assertEqual([("dingtalk",KEYS["dingtalk"],SECRET,"test")],self.calls)
                self.assertEqual(2,sum(r["state"]=="queued" for r in state["deliveries"]))
                automatic_dispatch.assert_not_called()
                # Test-only mode also cannot enqueue fresh research on completion.
                report={"turn_id":uuid4().hex,"symbol":"EDUCATION","profile_id":"legacy","question":QUESTION}
                with patch("beyondprice.model_settings.ModelSettings.generate_research",
                           return_value={"answer":ANSWER,"model":"fixture"}):
                    api(report,path="/api/v1/ai-research")
                self.assertEqual(4,len(api()["deliveries"]))
                self.clock+=960
                self.wait(api,lambda s:sum(r["event"]!="test" and r["state"]=="expired" for r in s["deliveries"])==2)
                self.assertEqual(1,len(self.calls))
                automatic_dispatch.assert_not_called()
            # Startup does not resend accepted/canceled IDs and defaults remain off.
            with self.server(allow=False,test_only=True) as api:
                self.assertTrue(api()["test_allowed"])
                sleep(.2)
                self.assertEqual(1,len(self.calls))
            with self.server(allow=False) as api:
                self.assertFalse(api()["test_allowed"])
                self.assertFalse(api()["delivery_allowed"])
                api({**test,"event_id":uuid4().hex},status=403)
                self.assertEqual(1,len(self.calls))

    def test_local_auth_ciphertext_test_fanout_replay_and_restart(self):
        with self.server() as api:
            self.assertTrue(api()["test_allowed"])
            self.assertTrue(api()["delivery_allowed"])
            api(status=403,local=False)
            api(status=400,path=PATH+"?token=bogus")
            api({"action":"save"},status=403,origin=False)
            self.assertIn(b"data-im-channel",api(path="/workbench/notification-settings.js"))
            versions={key:self.save(api,key) for key in KEYS}
            for key,version in versions.items():
                self.assertFalse(self.channel(api(),key)["enabled"])
                api({"action":"enable","channel":key,"version":version,"consent":True},status=409)
                test={"action":"test","channel":key,"version":version,"event_id":uuid4().hex,"consent":True}
                api({**test,"consent":False},status=403)
                api(test);api(test) # idempotent replay, no second send
                api({**test,"event_id":uuid4().hex},status=429)
            self.wait(api,lambda s:all(c["tested"] for c in s["channels"]))
            self.assertEqual(3,len(self.calls))
            for key,version in versions.items():api({"action":"enable","channel":key,"version":version,"consent":True})
            self.clock+=10
            report={"turn_id":uuid4().hex,"symbol":"EDUCATION","profile_id":"legacy","question":QUESTION}
            with patch("beyondprice.model_settings.ModelSettings.generate_research",return_value={"answer":ANSWER,"model":"fixture"}) as model:
                original=api(report,path="/api/v1/ai-research");replay=api(report,path="/api/v1/ai-research")
                self.assertEqual(original["item"]["id"],replay["item"]["id"]);self.assertEqual(1,model.call_count)
                incomplete={**report,"turn_id":uuid4().hex}
                model.return_value={"answer":ANSWER,"model":"fixture","incomplete":True}
                api(incomplete,path="/api/v1/ai-research")
            state=self.wait(api,lambda s:sum(d["event"]=="research_completed" and d["state"]=="accepted" for d in s["deliveries"])==3)
            self.assertEqual(6,len(self.calls))
            self.assertEqual(6,len(state["deliveries"]))
            db=self.workspace/"ai-research.sqlite3"
            for value in [*KEYS.values(),SECRET]:
                self.assertNotIn(value.encode(),db.read_bytes())
        with self.server() as api:
            state=api()
            self.assertTrue(all(c["enabled"] for c in state["channels"]))
            self.assertEqual(6,len(state["deliveries"]))
            self.assertEqual(6,len(self.calls))
            version=versions["feishu"]
            fresh=self.save(api,"feishu",version)
            self.assertNotEqual(fresh,version)
            self.assertFalse(self.channel(api(),"feishu")["enabled"])
            api({"action":"enable","channel":"feishu","version":version,"consent":True},status=409)
            api({"action":"delete","channel":"wecom","version":versions["wecom"]})
            self.assertFalse(self.channel(api(),"wecom")["configured"])
            self.clock+=10
            with patch("beyondprice.model_settings.ModelSettings.generate_research",return_value={"answer":ANSWER,"model":"fixture"}):
                api({**report,"turn_id":uuid4().hex},path="/api/v1/ai-research")
            self.wait(api,lambda s:sum(d["event"]=="research_completed" and d["state"]=="accepted" for d in s["deliveries"])==4)
            self.assertEqual(7,len(self.calls))
            self.assertEqual("dingtalk",self.calls[-1][0])
            # The existing report transaction still commits if only the IM
            # outbox insertion fails (paid provider result must not be lost).
            with closing(sqlite3.connect(self.workspace/"ai-research.sqlite3")) as db, db:
                db.execute("CREATE TRIGGER fail_im BEFORE INSERT ON im_deliveries BEGIN SELECT RAISE(ABORT,'fixture'); END")
            failed={**report,"turn_id":uuid4().hex}
            with patch("beyondprice.model_settings.ModelSettings.generate_research",return_value={"answer":ANSWER,"model":"fixture"}) as model:
                saved=api(failed,path="/api/v1/ai-research")
                replay=api(failed,path="/api/v1/ai-research")
                self.assertEqual("queue_unavailable",saved["item"]["notification_state"])
                self.assertEqual(saved["item"]["id"],replay["item"]["id"])
                self.assertEqual(1,model.call_count)
            self.assertEqual(7,len(self.calls))


    def test_disable_cancels_queued_and_transport_error_is_uncertain(self):
        with self.server() as api:
            d=self.save(api,"dingtalk")
            f=self.save(api,"feishu")
            self.fail_channel="feishu"
            for key,version in (("dingtalk",d),("feishu",f)):
                api({"action":"test","channel":key,"version":version,"event_id":uuid4().hex,"consent":True})
            state=self.wait(api,lambda s:sum(row["state"] in {"accepted","uncertain"} for row in s["deliveries"])==2)
            self.assertEqual("uncertain",next(row["state"] for row in state["deliveries"] if row["channel"]=="feishu"))
            self.assertFalse(self.channel(state,"feishu")["tested"])
            api({"action":"enable","channel":"dingtalk","version":d,"consent":True})
            report={"turn_id":uuid4().hex,"symbol":"EDUCATION","profile_id":"legacy","question":QUESTION}
            with patch("beyondprice.model_settings.ModelSettings.generate_research",return_value={"answer":ANSWER,"model":"fixture"}):
                api(report,path="/api/v1/ai-research")
            # No clock advance: channel throttle keeps this report queued.
            self.assertEqual("queued",next(row["state"] for row in api()["deliveries"] if row["event"]=="research_completed"))
            state=api({"action":"disable","channel":"dingtalk","version":d})
            self.assertEqual("canceled",next(row["state"] for row in state["deliveries"] if row["event"]=="research_completed"))
            self.clock+=60
            sleep(.3)
            self.assertEqual(2,len(self.calls))
        with self.server() as api:
            self.assertEqual(2,len(self.calls))
            self.assertIn("uncertain",[row["state"] for row in api()["deliveries"]])
            self.assertIn("canceled",[row["state"] for row in api()["deliveries"]])


if __name__=="__main__":
    original = socket.socket.connect
    def loopback_only(sock, address):
        if not isinstance(address, tuple) or address[0] not in {"127.0.0.1", "::1"}:
            raise AssertionError("non-loopback socket blocked by test fixture")
        return original(sock, address)
    with patch.object(socket.socket, "connect", loopback_only):
        unittest.main(verbosity=2)
