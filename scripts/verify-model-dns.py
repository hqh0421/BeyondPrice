"""Loopback-only model DNS consent, pinned destination and no-paid-replay tests."""
import ipaddress
import json
import os
import socket
import sys
import unittest
from contextlib import closing, ExitStack
from http.client import BadStatusLine, HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from beyondprice import model_settings as ms
from beyondprice.server import create_server

HOST="api.example.com"
PUBLIC="93.184.216.34"
FAKE="198.18.0.25"
SETTINGS="/api/v1/models/settings"
STREAM="/api/v1/ai-research/stream"

class Fixture(unittest.TestCase):
    def setUp(self):
        stack=ExitStack();self.addCleanup(stack.close)
        directory=stack.enter_context(TemporaryDirectory());self.db=Path(directory)/"research.sqlite3"
        stack.enter_context(patch.dict(os.environ,{k:v for k,v in os.environ.items() if not k.startswith("BP_")},clear=True))
        self.calls=[];self.resolutions=[];self.direct_queries=[];self.pins=[];self.dns=[FAKE];self.direct=[PUBLIC];self.variant="success"
        mock=self
        original_connect=socket.socket.connect
        def loopback(sock,address):
            assert isinstance(address,tuple) and address[0] in ("127.0.0.1","::1","localhost"), "external network prevented"
            return original_connect(sock,address)
        stack.enter_context(patch.object(socket.socket,"connect",loopback))
        class Provider(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                value=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mock.calls.append(value)
                if mock.variant=="rate":
                    self.send_response(429);self.end_headers();return
                if mock.variant=="context":
                    self.send_response(400);self.send_header("Content-Type","application/json");self.end_headers()
                    self.wfile.write(b'{"error":{"code":"context_length_exceeded"}}');return
                if mock.variant=="redirect":
                    self.send_response(302);self.send_header("Location","https://other.example.com");self.end_headers();return
                self.send_response(200)
                content = {"long":"x"*7000,"report":"Synthetic answer [E1]"}.get(mock.variant,"Synthetic answer")
                finish = "length" if mock.variant=="length" else "stop"
                if self.path.endswith("/api/chat"):
                    result={"message":{"role":"assistant","content":content},"done":True,"prompt_eval_count":2,"eval_count":3}
                    if mock.variant=="null_reason":result["done_reason"]=None
                    elif mock.variant!="unknown_reason":result["done_reason"]=finish
                    self.send_header("Content-Type","application/x-ndjson" if value.get("stream") else "application/json");self.end_headers()
                    self.wfile.write(json.dumps(result).encode()+ (b"\n" if value.get("stream") else b""));return
                if value.get("stream"):
                    self.send_header("Content-Type","text/event-stream");self.end_headers()
                    for obj in [{"choices":[{"index":0,"delta":{"role":"assistant","content":content},"finish_reason":finish}]},{"choices":[],"usage":{"prompt_tokens":2,"completion_tokens":3,"total_tokens":5}}]:
                        self.wfile.write(b"data: "+json.dumps(obj).encode()+b"\n\n")
                    self.wfile.write(b"data: [DONE]\n\n")
                else:
                    self.send_header("Content-Type","application/json");self.end_headers()
                    self.wfile.write(json.dumps({"choices":[{"finish_reason":finish,"message":{"role":"assistant","content":"OK" if value.get("max_tokens")==32 else content}}],"usage":{"prompt_tokens":2,"completion_tokens":1,"total_tokens":3}}).encode())
        server=ThreadingHTTPServer(("127.0.0.1",0),Provider)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close()))
        port=server.server_address[1]
        original_dns=socket.getaddrinfo
        def system(host,service,*args,**kwargs):
            if host in ("127.0.0.1","::1","localhost"):return original_dns(host,service,*args,**kwargs)
            assert host==HOST, "unexpected configured hostname"
            self.resolutions.append(host)
            value=self.dns.pop(0) if len(self.dns)>1 else self.dns[0]
            if isinstance(value,Exception):raise value
            ips=value if isinstance(value,list) else [value]
            return [(socket.AF_INET6 if ":" in ip else socket.AF_INET,socket.SOCK_STREAM,6,"",(ip,service)) for ip in ips]
        def direct(host):
            self.direct_queries.append(host)
            assert host==HOST
            value=self.direct.pop(0) if len(self.direct)>1 else self.direct[0]
            if isinstance(value,Exception):raise value
            return [ipaddress.ip_address(x) for x in value] if isinstance(value,list) else [ipaddress.ip_address(value)]
        def pin(host,server_port,address):
            self.pins.append((host,server_port,address))
            assert (host,server_port,address)==(HOST,443,PUBLIC)
            return HTTPConnection("127.0.0.1",port,timeout=2)
        stack.enter_context(patch.object(socket,"getaddrinfo",system))
        stack.enter_context(patch.object(ms,"_resolve_model_direct",direct))
        stack.enter_context(patch.object(ms,"_PinnedHTTPS",pin))
        self.app,_=create_server(self.db,0,desktop_only=True)
        Thread(target=self.app.serve_forever,daemon=True).start()
        self.addCleanup(lambda:(self.app.shutdown(),self.app.server_close()))
        self.port=self.app.server_address[1]
    def request(self,path,body=None,status=200,raw=False):
        with closing(HTTPConnection("127.0.0.1",self.port,timeout=10)) as c:
            c.request("POST" if body is not None else "GET",path,json.dumps(body) if body is not None else None,{"Content-Type":"application/json","Origin":f"http://127.0.0.1:{self.port}"})
            r=c.getresponse();self.assertEqual(r.status,status);text=r.read()
        return [json.loads(line) for line in text.splitlines()] if raw else json.loads(text)
    def save(self,pid=None,**kw):
        return self.request(SETTINGS,dict(action="save",id=pid,label="Synthetic profile",provider="openai_compatible",endpoint=f"https://{HOST}/v1",model="fixture",credential="none",api_key="",**kw))
    def turn(self,pid,turn=None):
        return self.request(STREAM,dict(turn_id=turn or uuid4().hex,symbol="EDUCATION",profile_id=pid,question="What is inflation?"),raw=True)
    def code(self,events,code):
        self.assertTrue(any(e.get("code")==code for e in events),events)
    def test_fake_ip_consent_persistence_and_replay(self):
        saved=self.save();pid=saved["last_saved_id"]
        self.assertEqual(saved["profile"]["check"]["status"],"dns_fake_ip")
        self.assertFalse(saved["profile"]["public_dns"]);self.assertFalse(self.calls);self.assertFalse(self.direct_queries)
        self.code(self.turn(pid),"AI_RESEARCH_MODEL_DNS_FAKE_IP")
        self.assertFalse(self.calls)
        result=self.save(pid,public_dns=True)
        self.assertTrue(result["profile"]["public_dns"]);self.assertFalse(self.calls)
        self.assertTrue(ms.ModelSettings(self.db).status()["profile"]["public_dns"])
        turn=uuid4().hex;events=self.turn(pid,turn);self.assertEqual(len(self.calls),1)
        self.assertTrue(any(e.get("type")=="result" and e.get("state")=="completed" for e in events),events)
        self.assertEqual(self.pins,[(HOST,443,PUBLIC)])
        self.turn(pid,turn);self.assertEqual(len(self.calls),1)
        self.save(pid,public_dns=True);self.assertEqual(len(self.calls),1)
        self.assertTrue(self.direct_queries)
    def test_temporary_dns_retry_not_paid_replay(self):
        pid=self.save()["last_saved_id"];self.assertFalse(self.calls)
        self.dns=[OSError(),PUBLIC];self.resolutions.clear()
        self.turn(pid);self.assertEqual(len(self.resolutions),2);self.assertEqual(len(self.calls),1)
        self.dns=[OSError()];self.resolutions.clear()
        self.code(self.turn(pid),"AI_RESEARCH_MODEL_DNS_UNAVAILABLE");self.assertEqual(len(self.resolutions),2);self.assertEqual(len(self.calls),1)
        self.dns=[PUBLIC];self.variant="rate"
        self.code(self.turn(pid),"AI_RESEARCH_MODEL_RATE_LIMITED");self.assertEqual(len(self.calls),2)
        self.variant="redirect";self.code(self.turn(pid),"AI_RESEARCH_MODEL_ENDPOINT_ERROR");self.assertEqual(len(self.calls),3)
        self.assertFalse(self.direct_queries)
    def test_private_mixed_blocked_and_generation_binding(self):
        pid=self.save()["last_saved_id"];self.save(pid,public_dns=True)
        self.direct=[[PUBLIC,"10.0.0.1"]];self.code(self.turn(pid),"AI_RESEARCH_MODEL_BLOCKED");self.assertFalse(self.calls)
        self.direct=[PUBLIC]
        changed=self.request(SETTINGS,dict(action="save",id=pid,label="Synthetic",provider="openai_compatible",endpoint=f"https://{HOST}/v1",model="other",credential="none",api_key=""))
        self.assertFalse(changed["profile"]["public_dns"]);self.assertFalse(self.calls)
        self.dns=[[PUBLIC,FAKE]];self.code(self.turn(pid),"AI_RESEARCH_MODEL_BLOCKED")
        self.dns=["10.0.0.1"];self.code(self.turn(pid),"AI_RESEARCH_MODEL_BLOCKED")
        for endpoint in ("https://10.0.0.1/v1","https://foo.internal/v1","https://localhost/v1","http://localhost:11434"):
            self.request(SETTINGS,dict(action="save",id=pid,label="Synthetic",provider="openai_compatible",endpoint=endpoint,model="other",credential="none",api_key="",public_dns=True),status=422)
        self.assertFalse(self.calls);self.assertEqual(self.direct_queries,[HOST])
    def test_environment_exact_not_wildcard(self):
        pid=self.save()["last_saved_id"]
        with patch.dict(os.environ,{"BP_MODEL_DIRECT_DNS_HOSTS":"*.example.com"}):
            self.code(self.turn(pid),"AI_RESEARCH_MODEL_DNS_FAKE_IP")
        self.assertFalse(self.direct_queries);self.assertFalse(self.calls)
        with patch.dict(os.environ,{"BP_MODEL_DIRECT_DNS_HOSTS":HOST}):
            self.turn(pid);self.assertEqual(len(self.calls),1);self.assertEqual(self.direct_queries,[HOST])

    def test_environment_rotation_uses_deployment_authorization_only(self):
        config=dict(action="save",id=None,label="Deployment fixture",provider="openai_compatible",
                    endpoint=f"https://{HOST}/v1",model="env-fixture",credential="environment",api_key="")
        with patch.dict(os.environ,{"BP_MODEL_API_BASE":f"https://{HOST}/v1","BP_MODEL_API_KEY":"synthetic-old-key"}):
            saved=self.request(SETTINGS,config);pid=saved["last_saved_id"]
            self.assertFalse(saved["profile"]["public_dns"])
            self.request(SETTINGS,{**config,"id":pid,"public_dns":True},status=422)
            self.assertFalse(self.calls)
            # Emulate the previous candidate's persisted metadata only, not a real secret.
            models=ms.ModelSettings(self.db)
            with closing(models._db()) as db,db:
                db.execute("INSERT OR REPLACE INTO model_network_policy VALUES(?,?,?,?,?)",
                           (pid,"openai_compatible",config["endpoint"],config["model"],"environment"))
            self.assertFalse(self.request(SETTINGS)["profile"]["public_dns"])
        with patch.dict(os.environ,{"BP_MODEL_API_BASE":config["endpoint"],"BP_MODEL_API_KEY":"synthetic-rotated-key"}):
            reopened=ms.ModelSettings(self.db)
            self.assertFalse(reopened.status()["profile"]["public_dns"])
            with closing(reopened._db()) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM model_network_policy WHERE profile_id=?",(pid,)).fetchone()[0],0)
            self.code(self.turn(pid),"AI_RESEARCH_MODEL_DNS_FAKE_IP")
            self.assertFalse(self.direct_queries);self.assertFalse(self.calls)
            with patch.dict(os.environ,{"BP_MODEL_DIRECT_DNS_HOSTS":HOST}):
                active=self.request(SETTINGS)["profile"]
                self.assertTrue(active["public_dns_deployment"]);self.assertFalse(active["public_dns"])
                self.turn(pid);self.assertEqual(len(self.calls),1);self.assertEqual(self.direct_queries,[HOST])

    def test_doh_http_error_is_safe_dns_retry(self):
        pid=self.save()["last_saved_id"];self.save(pid,public_dns=True)
        self.direct=[BadStatusLine("synthetic"),PUBLIC]
        self.turn(pid);self.assertEqual(len(self.direct_queries),2);self.assertEqual(len(self.calls),1)
        self.direct_queries.clear();self.direct=[BadStatusLine("synthetic")]
        self.code(self.turn(pid),"AI_RESEARCH_MODEL_DNS_UNAVAILABLE")
        self.assertEqual(len(self.direct_queries),2);self.assertEqual(len(self.calls),1)

    def test_reserved_dns_names_not_exported(self):
        for host in ("host.corp","host.home","host.mail","host.local","host.internal"):
            self.assertFalse(ms._public_dns_host(host),host)

if __name__=="__main__":unittest.main(verbosity=2)
