"""Offline account detail interest and actual loopback HTTP regression."""
import json
import os
import socket
import sys
from contextlib import closing, ExitStack
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread, Event
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from beyondprice.account_cache import AccountCache
from beyondprice.data.okx_account import OKXReadAccount, OKXAccountError
from beyondprice.server import create_server

class DetailCache(unittest.TestCase):
    def setUp(self):
        stack=ExitStack();self.addCleanup(stack.close)
        data=stack.enter_context(TemporaryDirectory())
        env={k:v for k,v in os.environ.items() if not k.startswith("BP_")}
        stack.enter_context(patch.dict(os.environ,env,clear=True))
        orig=socket.socket.connect
        def local(sock,address):
            assert isinstance(address,tuple) and address[0] in ("127.0.0.1","::1","localhost"), address
            return orig(sock,address)
        stack.enter_context(patch.object(socket.socket,"connect",local))
        self.now=10000
        stack.enter_context(patch("beyondprice.account_cache.time",lambda:self.now))
        stack.enter_context(patch.object(AccountCache,"start",lambda self:None))
        self.calls=[];self.error=None;self.entered=Event();self.release=Event();self.block=False
        def detail(client,section,product,after):
            self.calls.append((client,section,product,after))
            if self.block:
                self.entered.set();self.release.wait(5)
            if self.error:raise OKXAccountError(self.error)
            return dict(rows=[dict(instId="BTC-USDT",pos="1",ordId="100" if not after else "99")],
                        after="99" if section!="positions" and not after else None,retrieved_at="2026-12-25T04:00:00Z")
        stack.enter_context(patch.object(OKXReadAccount,"detail",detail))
        self.app,_=create_server(Path(data)/"research.sqlite3",0,desktop_only=True)
        self.cache=self.app.RequestHandlerClass.account_cache
        self.th=Thread(target=self.app.serve_forever,daemon=True);self.th.start()
        self.addCleanup(lambda:(self.app.shutdown(),self.app.server_close(),self.th.join(5)))
        self.port=self.app.server_address[1]
        self.a=self.add("Synthetic A");self.b=self.add("Synthetic B")
    def api(self,path,body=None,local=True,origin=True):
        headers={"Content-Type":"application/json"}
        if local:headers["X-BP-Local"]="1"
        if origin:headers["Origin"]=f"http://127.0.0.1:{self.port}"
        with closing(HTTPConnection("127.0.0.1",self.port,timeout=5)) as c:
            c.request("POST" if body is not None else "GET",path,json.dumps(body) if body is not None else None,headers)
            r=c.getresponse();return r.status,json.loads(r.read())
    @staticmethod
    def config(label):
        return dict(label=label,region="global",api_key="synthetic-key",api_secret="synthetic-secret",passphrase="synthetic-pass",storage="session")
    def add(self,label):
        status,data=self.api("/api/v1/live/accounts",dict(action="add",**self.config(label)))
        self.assertEqual(status,200);return next(x for x in data["accounts"] if x["label"]==label)
    def query(self,a=None,section="positions",product="SPOT",after="",path="/api/v1/live/detail-cache",**kw):
        a=a or self.a
        return self.api(path,dict(id=a["id"],version=a["version"],section=section,product=product,after=after),**kw)
    def step(self,seconds=0):
        self.now+=seconds;self.cache.tick(False)
    def test_local_scope_and_single_producer(self):
        self.assertEqual(self.query(local=False)[0],403);self.assertEqual(self.query(origin=False)[0],403)
        self.assertEqual(self.query(section="withdraw")[0],422)
        self.assertEqual(self.query(after="99")[0],422)
        self.assertEqual(self.query(section="orders",after="99")[0],422)
        for _ in range(4):self.assertEqual(self.query()[1]["state"],"waiting")
        self.assertEqual(self.calls,[]);self.step()
        self.assertEqual(self.query()[1]["state"],"snapshot");self.assertEqual(len(self.calls),1)
        self.query(product="SWAP");self.step(6);self.assertEqual(len(self.calls),1)
        self.query(section="orders");self.step(6);self.assertEqual(len(self.calls),2)
        self.assertEqual(self.query(section="orders",after="99")[0],200)
        self.step(6);self.assertEqual(self.calls[-1][-1],"99")
        self.step(1000);self.assertEqual(len(self.calls),3,"lease expired")
    def test_identity_generation_and_denial(self):
        self.query();self.step();self.query(self.b);self.step(6)
        self.assertEqual(len(self.calls),2);self.assertIsNot(self.calls[0][0],self.calls[1][0])
        self.now+=60;self.query();self.error="OKX_ACCOUNT_UPSTREAM_UNAVAILABLE";self.step()
        packet=self.query()[1];self.assertEqual(packet["state"],"failed");self.assertIsNotNone(packet["snapshot"])
        self.now+=61;self.query();self.error="OKX_ACCOUNT_READ_PERMISSION_REQUIRED";self.step()
        packet=self.query()[1];self.assertEqual(packet["state"],"denied");self.assertIsNone(packet["snapshot"])
        self.assertEqual(self.query(self.b)[1]["state"],"stale")
        status,data=self.api("/api/v1/live/accounts",dict(action="replace",id=self.a["id"],**self.config("Synthetic A")))
        self.assertEqual(status,200);new=next(x for x in data["accounts"] if x["id"]==self.a["id"])
        self.assertEqual(self.query()[0],403);self.assertIsNone(self.query(new)[1]["snapshot"])
        self.assertNotIn((self.a["id"],self.a["version"]),self.cache.limits)
        self.error=None;self.step(6);self.step(6)
        self.assertEqual(self.query(new)[1]["state"],"snapshot")
        self.api("/api/v1/live/accounts",dict(action="remove",id=self.b["id"]))
        self.assertEqual(self.query(self.b)[0],403)
    def test_legacy_route_is_only_lease_alias(self):
        old="/api/v1/live/detail"
        self.assertEqual(self.query(path=old,local=False)[0],403)
        self.assertEqual(self.query(path=old,origin=False)[0],403)
        self.assertEqual(self.query(self.b,section="ordersArchive",after="999999",path=old)[0],422)
        self.assertEqual(self.query(self.b,section="ordersArchive",after="999999")[0],422)
        self.assertEqual(self.query(path=old)[1]["state"],"waiting")
        self.assertEqual(self.query(self.b,path=old)[1]["state"],"waiting")
        self.assertEqual(self.query()[1]["state"],"waiting")
        self.assertEqual(self.calls,[])
        self.step();self.step(1);self.assertEqual(len(self.calls),1)
        self.assertEqual(self.query(path=old)[1]["state"],"snapshot")
        self.step(5);self.assertEqual(len(self.calls),2)
        self.assertEqual(self.query(self.b,path=old)[1]["state"],"snapshot")

    def test_strict_header_body_both_routes(self):
        body=json.dumps(dict(id=self.a["id"],version=self.a["version"],section="positions",product="SPOT",after="")).encode()
        for path in ("/api/v1/live/detail-cache","/api/v1/live/detail"):
            for kind in ("missing","duplicate","oversize","transfer"):
                with closing(HTTPConnection("127.0.0.1",self.port,timeout=5)) as c:
                    c.putrequest("POST",path)
                    c.putheader("X-BP-Local","1");c.putheader("Origin",f"http://127.0.0.1:{self.port}")
                    c.putheader("Content-Type","application/json")
                    if kind=="duplicate":
                        c.putheader("Content-Length",str(len(body)));c.putheader("Content-Length",str(len(body)))
                    elif kind=="oversize":c.putheader("Content-Length","513")
                    elif kind=="transfer":
                        c.putheader("Content-Length",str(len(body)));c.putheader("Transfer-Encoding","chunked")
                    c.endheaders()
                    r=c.getresponse();self.assertEqual(r.status,413 if kind=="oversize" else 400);r.read()
        self.assertFalse(self.calls)
        with closing(HTTPConnection("127.0.0.1",self.port,timeout=8)) as c:
            c.putrequest("POST","/api/v1/live/detail-cache")
            c.putheader("X-BP-Local","1");c.putheader("Origin",f"http://127.0.0.1:{self.port}")
            c.putheader("Content-Type","application/json");c.putheader("Content-Length",str(len(body)))
            c.endheaders()
            r=c.getresponse();self.assertEqual(r.status,408);r.read()
        self.assertFalse(self.calls)

    def test_inflight_replaced_generation(self):
        self.query();self.block=True
        thread=Thread(target=self.step);thread.start()
        try:
            self.assertTrue(self.entered.wait(2))
            status,data=self.api("/api/v1/live/accounts",dict(action="replace",id=self.a["id"],**self.config("Synthetic A")))
            self.assertEqual(status,200);new=next(x for x in data["accounts"] if x["id"]==self.a["id"])
            self.assertEqual(self.query(new)[1]["state"],"waiting")
        finally:self.release.set();thread.join(5)
        self.assertEqual(self.query()[0],403);self.assertIsNone(self.query(new)[1]["snapshot"])
        self.assertFalse(self.cache.pages)
    def test_limits_and_scope_bounds(self):
        for account in (self.a,self.b):
            for section in ("orders","fills"):
                for product in ("SPOT","MARGIN","SWAP"):
                    self.assertEqual(self.query(account,section,product)[0],200)
        self.assertEqual(self.query()[0],429)
        self.step();self.step(2);self.assertEqual(len(self.calls),1)
        self.step(4);self.assertEqual(len(self.calls),2)
        self.step(46);self.assertEqual(len(self.calls),2)
        self.assertFalse(self.cache.detail_interests)
        # New account cache has no plaintext/session detail records after restart.
        fresh=AccountCache(self.cache.live,self.cache.ledger,self.cache.oauth)
        self.assertFalse(fresh.pages);self.assertFalse(fresh.detail_interests)

if __name__=="__main__":unittest.main(verbosity=2)
