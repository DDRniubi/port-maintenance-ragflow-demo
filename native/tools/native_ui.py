"""Serve the official RAGFlow UI on an independent local origin.

All APIs pass through unchanged. Only a pinned frontend field-mapping asset is
overridden. There is no custom HTML, parser, search, answer, or database layer.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import urllib.parse

ROOT=Path(__file__).resolve().parents[1]
HOP={'connection','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade'}


class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'

    def log_message(self,*args):pass

    def fixed(self,status,raw,typ='application/json; charset=utf-8'):
        self.send_response(status);self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store')
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(raw)

    def proxy(self):
        path=urllib.parse.urlsplit(self.path)
        if path.scheme or path.netloc or not path.path.startswith('/') or path.path.startswith('//'):
            self.fixed(400,b'{"error":"Invalid path"}');return
        if path.path=='/__native_health':
            self.fixed(200,json.dumps(dict(service='ragflow-native-ui',upstream='http://127.0.0.1:8780',
                official_ui=True,isolated_ui_patch=True,account_isolation=True,custom_search=False)).encode());return
        if self.command in ('GET','HEAD') and path.path==self.server.manifest['asset_path']:
            self.fixed(200,self.server.patched,'application/javascript; charset=utf-8');return
        conn=None;headers_sent=False
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<=size<=1024*1024*1024:
                self.fixed(413,b'{"error":"Maximum request is 1 GiB"}');return
            if self.headers.get('Transfer-Encoding'):
                self.fixed(400,b'{"error":"A Content-Length header is required for uploads"}');return
            headers={k:v for k,v in self.headers.items() if k.lower() not in HOP|{'host'}}
            headers['Host']='127.0.0.1:8780'
            origin=f'http://127.0.0.1:{self.server.server_port}'
            for key in ['Origin','Referer']:
                if headers.get(key,'').startswith(origin):headers[key]=headers[key].replace(origin,'http://127.0.0.1:8780',1)
            conn=http.client.HTTPConnection('127.0.0.1',8780,timeout=180)
            conn.putrequest(self.command,self.path,skip_host=True,skip_accept_encoding=True)
            for key,value in headers.items():conn.putheader(key,value)
            conn.endheaders()
            remaining=size
            while remaining:
                piece=self.rfile.read(min(65536,remaining))
                if not piece:raise ConnectionResetError('Request body ended early')
                conn.send(piece);remaining-=len(piece)
            upstream=conn.getresponse()
            self.send_response(upstream.status)
            for key,value in upstream.getheaders():
                if key.lower() in HOP:continue
                if key.lower()=='location' and value.startswith('http://127.0.0.1:8780'):
                    value=value.replace('http://127.0.0.1:8780',origin,1)
                self.send_header(key,value)
            self.send_header('Connection','close');self.end_headers();self.close_connection=True;headers_sent=True
            if self.command!='HEAD':
                while True:
                    piece=upstream.read1(65536)
                    if not piece:break
                    self.wfile.write(piece);self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:
            # Never return request headers, bodies, or credentials.
            if not headers_sent:self.fixed(502,b'{"error":"RAGFlow upstream unavailable"}')
            print(f'upstream failure {self.command} {path.path} {type(exc).__name__}',flush=True)
        finally:
            if conn:conn.close()

    do_GET=proxy
    do_HEAD=proxy
    do_POST=proxy
    do_PUT=proxy
    do_PATCH=proxy
    do_DELETE=proxy
    do_OPTIONS=proxy


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8785)
    args=parser.parse_args()
    manifest=json.loads((ROOT/'official-ui/manifest.json').read_text(encoding='utf-8'))
    patched=(ROOT/'official-ui/chunk-service.patched.js').read_bytes()
    if hashlib.sha256(patched).hexdigest()!=manifest['patched_sha256']:raise RuntimeError('UI patch checksum mismatch')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    server.daemon_threads=True;server.manifest=manifest;server.patched=patched
    print(f'Official RAGFlow native UI: http://127.0.0.1:{args.port}/ ; APIs unchanged -> 8780',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()
