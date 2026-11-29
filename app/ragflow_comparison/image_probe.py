"""Isolated RAGFlow image-vector experiment using a documented embedding adapter.

RAGFlow 1.0 REST accepts a text question. An opaque image reference is transported
in that field; this adapter resolves it to the image and calls Qwen's image
embedding API. RAGFlow performs vector storage/search in its own document engine.
This is an extension, not a claim that unmodified REST supports image inputs.
"""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
from pathlib import Path
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image
from .client import PRIVATE, NoRedirect

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'outputs/image_retrieval_probe'
MODEL='dock-image-probe-qwen3-vl-1024'
ENDPOINT='https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding'
REFERENCE=re.compile(r'rfimage_([0-9a-f]{64})',re.I)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.pending.json')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(path)


def normalized(values,dimension):
    if not isinstance(values,list) or len(values)!=dimension or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):
        raise ValueError('Embedding must contain the configured number of finite numbers')
    length=math.sqrt(sum(v*v for v in values))
    if length<1e-10:raise ValueError('Empty image embedding')
    return [float(v/length) for v in values]


class ImageEmbeddings:
    def __init__(self,allow=False,config=None,output=OUTPUT,transport=None,proxy=None):
        self.config=config or json.loads((PRIVATE/'image-embedding.json').read_text(encoding='utf-8'))
        if self.config.get('endpoint')!=ENDPOINT or self.config.get('model')!='qwen3-vl-embedding' or self.config.get('dimensions')!=1024:
            raise ValueError('This experiment requires the reviewed Beijing Qwen image embedding configuration')
        self.allow=allow;self.output=output;self.transport=transport;self.lock=threading.RLock()
        self.ledger_path=output/'model_calls.json';self.calls=json.loads(self.ledger_path.read_text(encoding='utf-8')) if self.ledger_path.exists() else [];self.hits=0
        self.proxy=proxy
        if proxy:
            target=urllib.parse.urlsplit(proxy)
            if target.scheme!='http' or target.hostname not in ('127.0.0.1','localhost') or target.username or target.password:raise ValueError('Only the existing loopback HTTP proxy is allowed')
        self.limit=min(12,int(self.config.get('max_requests_per_validation',12)))
        if self.limit<1:raise ValueError('Invalid request limit')
        self.assets={};self.adapter_calls=[]
        manifest=output/'assets.json'
        if manifest.exists():self.assets=json.loads(manifest.read_text(encoding='utf-8'))

    def add_asset(self,path,label,source=None):
        path=Path(path).resolve()
        if not path.is_relative_to(ROOT):raise ValueError('Probe sources must be inside the comparison copy')
        raw=path.read_bytes();signature=hashlib.sha256(raw).hexdigest()
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>24_000_000:raise ValueError('Probe image too large')
            mime=Image.MIME.get(im.format,'image/png')
        relative='assets/'+signature+path.suffix.lower();dest=self.output/relative
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists():dest.write_bytes(raw)
        self.assets[signature]=dict(path=relative,label=label,mime=mime,sha256=signature,source=source or {})
        write(self.output/'assets.json',self.assets)
        return 'rfimage_'+signature

    def image(self,reference):
        match=REFERENCE.search(reference)
        if match and match[1].lower() not in self.assets and (self.output/'assets.json').exists():
            self.assets=json.loads((self.output/'assets.json').read_text(encoding='utf-8'))
        if not match or match[1].lower() not in self.assets:raise ValueError('Unknown probe image reference')
        signature=match[1].lower();item=self.assets[signature]
        path=(self.output/item['path']).resolve()
        if not path.is_relative_to(self.output.resolve()):raise ValueError('Invalid probe source')
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=signature:raise ValueError('Probe source changed')
        return self.embed(dict(image='data:'+item['mime']+';base64,'+base64.b64encode(raw).decode()),'image:'+signature)

    def embed(self,content,identity):
        config_identity=dict(model=self.config['model'],dimension=1024,recipe='single-modality-v1',identity=identity)
        signature=hashlib.sha256(json.dumps(config_identity,sort_keys=True).encode()).hexdigest()
        path=self.output/'cache'/(signature+'.json')
        with self.lock:
            if path.exists():
                value=json.loads(path.read_text(encoding='utf-8'))
                if value.get('identity')!=config_identity:raise ValueError('Embedding cache identity mismatch')
                vector=normalized(value['vector'],1024);self.hits+=1;return vector
            if not self.allow:raise ValueError('Cloud embedding call not enabled for this run')
            if len(self.calls)>=self.limit:raise ValueError('Probe model request budget exhausted; no further calls sent')
            body=dict(model=self.config['model'],input=dict(contents=[content]),parameters=dict(dimension=1024,enable_fusion=False))
            entry=dict(index=len(self.calls)+1,kind='image' if 'image' in content else 'text',identity=identity,state='SENDING')
            self.calls.append(entry);write(self.ledger_path,self.calls);start=time.monotonic()
            try:
                if self.transport:result=self.transport(body)
                else:
                    request=urllib.request.Request(ENDPOINT,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+self.config['api_key']})
                    try:
                        handlers=[NoRedirect()]
                        if self.proxy:handlers.append(urllib.request.ProxyHandler({'https':self.proxy}))
                        with urllib.request.build_opener(*handlers).open(request,timeout=45) as response:result=json.load(response)
                    except urllib.error.HTTPError as error:
                        try:detail=json.load(error)
                        except Exception:detail={}
                        code=str(detail.get('code',''))[:100]
                        raise ValueError(f'Qwen image embedding HTTP {error.code}; code={code}. Check model permission, region and quota.') from None
                embeddings=result.get('output',{}).get('embeddings',[])
                if len(embeddings)!=1:raise ValueError('Qwen did not return one image embedding')
                vector=normalized(embeddings[0].get('embedding'),1024)
                entry.update(state='DONE',request_id=result.get('request_id'),usage=result.get('usage'),elapsed_ms=round((time.monotonic()-start)*1000))
                write(path,dict(identity=config_identity,vector=vector,request_id=result.get('request_id'),usage=result.get('usage')))
                return vector
            except Exception as error:
                entry.update(state='FAILED',error=type(error).__name__);raise
            finally:write(self.ledger_path,self.calls)

    def encode(self,text):
        match=REFERENCE.search(text)
        if match:
            vector=self.image(match[0]);kind='image';identity=match[0].lower()
        else:
            if len(text)>2000:raise ValueError('Unexpected long non-image provider request')
            # Real provider self-tests may submit text. Encode it with the same
            # multimodal model; never invent vectors or substitute a local model.
            identity=hashlib.sha256(text.encode()).hexdigest()
            vector=self.embed(dict(text=text),'text:'+identity);kind='text'
        with self.lock:self.adapter_calls.append(dict(kind=kind,identity=identity))
        return vector


class AdapterHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,body):
        raw=json.dumps(body).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def authorized(self):return secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+self.server.probe_key)
    def do_GET(self):
        if self.path=='/health':return self.send(200,dict(status='ok',model=self.server.model,dimensions=1024,mode='image-reference-adapter'))
        if not self.authorized():return self.send(401,dict(error='Unauthorized'))
        if self.path=='/probe/state':return self.send(200,dict(calls=self.server.encoder.calls,cache_hits=self.server.encoder.hits,adapter_calls=self.server.encoder.adapter_calls))
        if self.path=='/v1/models':return self.send(200,dict(object='list',data=[dict(id=self.server.model,object='model',owned_by='local-image-adapter')]))
        self.send(404,dict(error='Unknown endpoint'))
    def do_POST(self):
        if not self.authorized():return self.send(401,dict(error='Unauthorized'))
        if self.path=='/control/grant' and hasattr(self.server.encoder,'grant'):
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<20_000:raise ValueError('Invalid grant size')
                body=json.loads(self.rfile.read(length));self.server.encoder.grant(body['references'],body['max_requests'])
                return self.send(200,dict(granted=True))
            except Exception:return self.send(422,dict(error='Invalid image encoding grant'))
        if self.path!='/v1/embeddings':return self.send(404,dict(error='Unknown endpoint'))
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<100_000:raise ValueError('Invalid size')
            body=json.loads(self.rfile.read(length));texts=body.get('input')
            if isinstance(texts,str):texts=[texts]
            if body.get('model')!=self.server.model or body.get('dimensions',1024)!=1024:raise ValueError('Wrong model/dimension')
            if not isinstance(texts,list) or not 0<len(texts)<=32 or any(not isinstance(t,str) for t in texts):raise ValueError('Expected image-reference strings')
            vectors=[self.server.encoder.encode(text) for text in texts]
            self.send(200,dict(object='list',model=self.server.model,data=[dict(object='embedding',index=i,embedding=v) for i,v in enumerate(vectors)],usage=dict(prompt_tokens=len(texts),total_tokens=len(texts))))
        except Exception as error:
            # Cloud credentials and base64 content never enter HTTP error text.
            self.send(422,dict(error='Image embedding failed: '+type(error).__name__))


def adapter(encoder,key,port=8773,model=MODEL):
    server=ThreadingHTTPServer(('0.0.0.0',port),AdapterHandler);server.encoder=encoder;server.probe_key=key;server.model=model
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();return server


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--allow-api-call',action='store_true');parser.add_argument('--proxy');parser.add_argument('--serve',action='store_true');args=parser.parse_args()
    encoder=ImageEmbeddings(args.allow_api_call,proxy=args.proxy)
    if args.serve:
        runtime=PRIVATE/'image-probe-runtime.json'
        settings=json.loads(runtime.read_text(encoding='utf-8')) if runtime.exists() else {}
        if not settings.get('bridge_key'):settings['bridge_key']=secrets.token_urlsafe(32);write(runtime,settings)
        server=adapter(encoder,settings['bridge_key'])
        print('Image embedding adapter ready: 8773; authenticated; maximum 12 cumulative cloud attempts',flush=True)
        try:threading.Event().wait()
        except KeyboardInterrupt:pass
        finally:server.shutdown();server.server_close()
        return
    reference=encoder.add_asset(ROOT/'datasets/dynamic_kb_demo_materials_v1/assets/replacement_source_original_p124.png','USACE 钢丝绳照片',dict(page=124))
    vector=encoder.image(reference)
    print(json.dumps(dict(model=encoder.config['model'],dimensions=len(vector),norm=round(math.sqrt(sum(v*v for v in vector)),6),requests=len(encoder.calls),cache_hits=encoder.hits),ensure_ascii=False))


if __name__=='__main__':main()
