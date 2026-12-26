"""Exact, bounded local Zhishu contract regression; only synthetic loopback HTTP."""
from contextlib import closing
import ipaddress
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from threading import Thread
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
import unittest
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from beyondprice import model_settings as m

REAL_TARGET=m._zhishu_target
URL="http://127.0.0.1:18887/v1"
KEY="zsk_"+"a"*64  # synthetic, not a real credential
MODEL="deepseek-v4.1-flash-1214"
MESSAGES=[{"role":"system","content":"public synthetic evidence"},{"role":"user","content":"answer once"}]

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.calls=[];self.dispatched=set();self.streaming=False;self.list_model=True;self.cap=None;self.stream_error=False
        owner=self
        class Mock(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send_json(self,status,data):
                raw=json.dumps(data).encode();self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
            def do_GET(self):
                owner.calls.append(("GET",self.path,self.headers.get("Authorization")))
                if self.path!="/v1/models" or self.headers.get("Authorization")!="Bearer "+KEY:self.send_json(401,{"error":{"code":"unauthorized"}});return
                item={"id":MODEL,"object":"model"}
                if owner.streaming or owner.cap:item.update(stream=owner.streaming,max_output_tokens=owner.cap or 393216,context_window=1048576)
                self.send_json(200,{"object":"list","data":[item] if owner.list_model else []})
            def do_POST(self):
                req=json.loads(self.rfile.read(int(self.headers["Content-Length"])));id=self.headers.get("Idempotency-Key");owner.calls.append(("POST",self.path,id,req))
                if self.path!="/v1/chat/completions" or self.headers.get("Authorization")!="Bearer "+KEY or not id or len(id)!=64 or self.headers.get("Origin") or "thinking" in req:self.send_json(400,{"error":{"code":"invalid"}});return
                if id in owner.dispatched:self.send_json(409,{"error":{"code":"request_already_recorded"}});return
                if req["stream"] and (not owner.streaming or req.get("stream_options")!={"include_usage":True}):self.send_json(400,{"error":{"code":"invalid"}});return
                if req["max_tokens"]>(owner.cap or (393216 if owner.streaming else 4096)):self.send_json(400,{"error":{"code":"invalid"}});return
                owner.dispatched.add(id);usage={"prompt_tokens":20,"completion_tokens":2,"total_tokens":22}
                if req["stream"]:
                    self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
                    chunks=[{"choices":[{"index":0,"delta":{"role":"assistant","content":"hello"},"finish_reason":None}]},{"choices":[{"index":0,"delta":{"content":" world"},"finish_reason":None}]}]
                    if owner.stream_error:
                        chunks.append({"error":{"code":"reconciliation_required","message":"synthetic"}})
                    else:
                        chunks.append({"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":usage})
                    for chunk in chunks:self.wfile.write(("data: "+json.dumps(chunk)+"\n\n").encode())
                    if not owner.stream_error:self.wfile.write(b"data: [DONE]\n\n")
                else:self.send_json(200,{"id":"mock","choices":[{"index":0,"message":{"role":"assistant","content":"hello world"},"finish_reason":"stop"}],"usage":usage})
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Mock);Thread(target=self.server.serve_forever,daemon=True).start();self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        port=self.server.server_address[1]
        original=socket.socket.connect
        def guard(sock,address):
            if not isinstance(address,tuple) or address[0]!="127.0.0.1":raise AssertionError("external access blocked")
            return original(sock,address)
        self.enterContext(patch.object(socket.socket,"connect",guard));self.target=patch.object(m,"_zhishu_target",side_effect=lambda parsed:(parsed,"zhishu-gateway",port,"127.0.0.1"));self.enterContext(self.target)
        self.settings=m.ModelSettings(Path(self.tmp.name)/"research.sqlite3")
    def save(self,key=KEY):
        return self.settings.configure({"action":"save","id":None,"label":"fixture gateway","provider":"openai_compatible","endpoint":URL,"model":MODEL,"credential":"session","api_key":key})["profile"]
    def test_legacy_catalog_nonstream_and_idempotency(self):
        p=self.save();self.assertEqual(p["check"]["status"],"available");self.assertFalse(p["gateway_stream"]);self.assertEqual(p["gateway_max_output_tokens"],4096);self.assertEqual(len(self.calls),1);self.assertEqual(self.calls[0][0],"GET")
        parts=[];turn=uuid4().hex
        result=self.settings.generate_research(p["id"],MESSAGES,turn,on_delta=parts.append,output_mode="report",model_revision=p["model_revision"])
        self.assertEqual(parts,["hello world"]);self.assertEqual(result["transport"],"zhishu_nonstream");self.assertEqual(result["generation_limits"]["requested_output_tokens"],4096);self.assertEqual(self.calls[-1][3]["stream"],False);self.assertNotIn("stream_options",self.calls[-1][3]);self.assertNotIn("thinking",self.calls[-1][3]);self.assertEqual(self.calls[-1][2],result["gateway_request_id"])
        with self.assertRaises(m.ModelSettingsError) as caught:self.settings.generate_research(p["id"],MESSAGES,turn,output_mode="report",model_revision=p["model_revision"])
        self.assertEqual(caught.exception.state,"gateway_recorded");self.assertEqual(len(self.dispatched),1);self.assertEqual(len(self.calls),3)
    def test_negotiated_stream_and_higher_cap(self):
        self.streaming=True;p=self.save();self.assertTrue(p["gateway_catalog_verified"]);self.assertTrue(p["gateway_stream"]);self.assertEqual(p["gateway_max_output_tokens"],393216);self.assertEqual(p["gateway_context_window"],1048576)
        parts=[];result=self.settings.generate_research(p["id"],MESSAGES,uuid4().hex,on_delta=parts.append,output_mode="report",model_revision=p["model_revision"])
        self.assertEqual("".join(parts),"hello world");self.assertEqual(len(parts),2);self.assertEqual(result["transport"],"zhishu_stream");self.assertEqual(result["generation_limits"]["requested_output_tokens"],8192);self.assertEqual(self.calls[-1][3]["stream_options"],{"include_usage":True});self.assertEqual(len([x for x in self.calls if x[0]=="GET"]),1)
        new=m.ModelSettings(Path(self.tmp.name)/"research.sqlite3");self.assertTrue(new.status()["profile"]["gateway_stream"])
    def test_verified_nonstream_can_exceed_4096(self):
        self.cap=16384;p=self.save();self.assertFalse(p["gateway_stream"]);self.assertEqual(p["gateway_max_output_tokens"],16384)
        parts=[];result=self.settings.generate_research(p["id"],MESSAGES,uuid4().hex,on_delta=parts.append,output_mode="report",model_revision=p["model_revision"])
        self.assertEqual(result["generation_limits"]["requested_output_tokens"],8192);self.assertEqual(parts,["hello world"])
    def test_gateway_partial_stream_error_never_completes_or_retries(self):
        self.streaming=True;self.stream_error=True;p=self.save();parts=[]
        with self.assertRaises(m.ModelSettingsError) as caught:self.settings.generate_research(p["id"],MESSAGES,uuid4().hex,on_delta=parts.append,output_mode="report",model_revision=p["model_revision"])
        self.assertEqual(caught.exception.state,"endpoint_error");self.assertEqual(len(self.dispatched),1);self.assertEqual(len([x for x in self.calls if x[0]=="POST"]),1);self.assertEqual("".join(parts),"hello world")
    def test_bad_key_never_sent(self):
        p=self.save("sk-"+"x"*64);self.assertEqual(p["check"]["status"],"auth_failed");self.assertEqual(self.calls,[])
        with self.assertRaises(m.ModelSettingsError):self.settings.generate_research(p["id"],MESSAGES,uuid4().hex)
        self.assertEqual(self.calls,[])
    def test_catalog_model_missing_no_generation(self):
        self.list_model=False;p=self.save();self.assertEqual(p["check"]["status"],"model_not_found");self.assertEqual([x[0] for x in self.calls],["GET"])
    def test_exact_gateway_pin_no_generic_http_expansion(self):
        self.enterContext(patch.object(m,"_zhishu_target",REAL_TARGET));profile={"provider":"openai_compatible","endpoint":URL};ans=[(socket.AF_INET,socket.SOCK_STREAM,6,"",("172.31.222.2",8080))]
        with patch.dict(os.environ,{"BP_ZHISHU_GATEWAY_IP":"172.31.222.2"}),patch.object(socket,"getaddrinfo",return_value=ans):
            self.assertEqual(m._pinned_target(profile)[1:],("zhishu-gateway",8080,"172.31.222.2"));self.assertIsNone(m._pinned_target(dict(profile,endpoint="http://127.0.0.1:18888/v1")))
        with patch.dict(os.environ,{"BP_ZHISHU_GATEWAY_IP":"172.31.222.3"}),patch.object(socket,"getaddrinfo",return_value=ans):self.assertIsNone(m._pinned_target(profile))
        with patch.dict(os.environ,{"BP_ZHISHU_GATEWAY_IP":"127.0.0.1"}),patch.object(socket,"getaddrinfo",return_value=ans):self.assertIsNone(m._pinned_target(profile))
        with patch.dict(os.environ,{"BP_ZHISHU_GATEWAY_IP":""}),patch.object(socket,"getaddrinfo",return_value=ans):self.assertIsNone(m._pinned_target(profile))

if __name__=="__main__":unittest.main(verbosity=2)
