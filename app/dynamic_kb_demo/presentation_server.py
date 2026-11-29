"""Local interactive rehearsal of real, version-bound knowledge updates."""
from __future__ import annotations
import argparse,json,mimetypes,os,secrets,shutil,sys,threading,time,webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamic_kb_demo.core import read,write,digest,now
from dynamic_kb_demo.semantic import Embedder
from dynamic_kb_demo.visual import MultimodalStore,VisualEmbedder
from dynamic_kb_demo.qwen_answer import generate

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'datasets/dynamic_kb_demo_materials_v1'
WEB=Path(__file__).parent/'presentation'
DEFAULT_OUTPUT=ROOT/'outputs/dynamic_kb_presentation_20261104'
QUESTIONS={
    'records':'请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？',
    'new_fields':'演示记录的record_id和document_version分别是什么？',
}
IMAGE_QUESTION='请说明Figure 8-4的图注内容、出现位置与图片原始出处；若为演示替换请说明。'
IMAGE_NODE='p128-image-y232-x128'

class Demo:
    def __init__(self,output,allow=False):
        self.output=Path(output).resolve();self.output.mkdir(parents=True,exist_ok=True)
        self.allow=allow;self.lock=threading.RLock();self.token=secrets.token_urlsafe(24);self.files={}
        self.cache=self.output/'model_cache';self.cache.mkdir(exist_ok=True)
        self.seed_caches()
        pointer=self.output/'current_session.json'
        self.session=Path(read(pointer)['session']) if pointer.exists() else None
        if not self.session or not (self.session/'knowledge.sqlite').exists():self.reset()
    def seed_caches(self):
        old=ROOT/'outputs'
        sources={
            'embedding_calls':[old/'dynamic_kb_visual_validation_20261103/controlled_images/embedding_calls'],
            'visual_calls':[old/'dynamic_kb_visual_validation_20261103/controlled_images/visual_calls'],
            'qwen_calls':[old/'dynamic_kb_visual_validation_20261103/controlled_images/qwen_calls',
                old/'dynamic_kb_semantic_validation_20261103/common_corpus_final/qwen_calls',
                old/'dynamic_kb_qwen_validation_20261103/final_validation/qwen_calls'],
        }
        provenance={}
        for kind,folders in sources.items():
            target=self.cache/kind;target.mkdir(exist_ok=True);n=0
            for folder in folders:
                if not folder.exists():continue
                for file in folder.glob('*.json'):
                    if not (target/file.name).exists():shutil.copy2(file,target/file.name);n+=1
            provenance[kind]=dict(sources=[str(f) for f in folders],newly_copied_files=n)
        write(self.output/'cache_provenance.json',provenance)
    def store(self,allow=False):
        from dynamic_kb_demo.workbench import UnifiedStore
        return UnifiedStore(self.session/'knowledge.sqlite',Embedder(self.cache/'embedding_calls',allow),VisualEmbedder(self.cache/'visual_calls',allow))
    def log(self,action,detail=None):
        path=self.session/'events.json';events=read(path) if path.exists() else []
        events.append(dict(time=now(),action=action,detail=detail));write(path,events)
    def reset(self):
        self.session=self.output/'sessions'/('demo_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(2))
        self.session.mkdir(parents=True)
        for version in ['V1','V2']:
            m=read(FIX/version/'document_manifest.json');folder=self.session/version;folder.mkdir()
            for name in ['document_manifest.json',m['file']]:shutil.copy2(FIX/version/name,folder/name)
        db=self.store()
        try:
            m=read(self.session/'V1/document_manifest.json')
            v=db.stage(self.session/'V1'/m['file'],m,self.session/'assets')
            db.approve('V1',v['manifest_hash'],'demo_initialization_of_prepared_V1')
            db.publish('V1',None,v['manifest_hash']);write(self.session/'V1_stage.json',v)
        finally:db.close()
        write(self.output/'current_session.json',dict(session=str(self.session)))
        self.log('开始新一轮，实际解析并发布V1',dict(cached_models=True))
    def stage(self):
        db=self.store()
        try:
            if db.state()['version']!='V1':raise ValueError('请先开始新一轮演示，回到V1。')
            existing=db.db.execute("SELECT 1 FROM versions WHERE id='V2'").fetchone()
            if existing:
                v=db.version('V2')
                if v['state']=='PROCESSING_SEMANTIC':v=db.finish_semantic('V2')
                if not v['stats'].get('visual_config'):
                    v=db.finish_visual('V2') if v['state']=='PROCESSING_VISUAL' else db.start_visual('V2')
            else:
                m=read(self.session/'V2/document_manifest.json')
                v=db.stage(self.session/'V2'/m['file'],m,self.session/'assets','V1')
            write(self.session/'V2_stage.json',v)
            self.log('准备V2，实际解析文档并更新受影响索引',dict(active=db.state()['version'],text_reused=len(v['stats']['embedding_reused']),text_new=len(v['stats']['embedding_created']),image_reused=len(v['stats']['image_embedding_reused']),image_new=len(v['stats']['image_embedding_created'])))
        finally:db.close()
    def approve(self):
        db=self.store()
        try:
            v=db.version('V2')
            if v['state']!='REVIEW_REQUIRED':raise ValueError('请先准备V2更新，再确认更新。')
            db.approve('V2',v['manifest_hash'],'presentation_operator_confirm_button')
            self.log('确认V2更新，尚未发布',dict(active=db.state()['version'],manifest_hash=v['manifest_hash']))
        finally:db.close()
    def publish(self):
        db=self.store()
        try:
            v=db.version('V2')
            if v['state']!='READY':raise ValueError('请先点击“确认更新”，再发布V2。')
            state=db.publish('V2','V1',v['manifest_hash'])
            self.log('正式发布V2，切换有效版本',state)
        finally:db.close()
    def query(self,preset='records',mode='cached',image=False,preparing=False):
        if preset not in QUESTIONS:raise ValueError('请选择页面提供的演示问题。')
        if mode not in ['cached','online']:raise ValueError('未知模型调用模式。')
        online=mode=='online'
        if online and not (self.allow and os.environ.get('DASHSCOPE_API_KEY','').strip()):
            raise ValueError('在线模式需要环境变量DASHSCOPE_API_KEY，并使用-AllowApiCall启动。')
        allow=self.allow and preparing or online
        db=self.store(allow)
        try:
            version=db.state()['version']
            if image:
                node=next(n for n in db.version(version)['nodes'] if n['node_id']==IMAGE_NODE)
                snapshot=db.query_image(image=node['image_path'],top_k=3)
                snapshot=dict(snapshot,query=IMAGE_QUESTION,image_retrieval_input=snapshot['query'],
                    evidence=[e for e in snapshot['evidence'] if 'figure 8-4' in e['excerpt'].lower()])
                if not snapshot['evidence']:raise ValueError('实际Top3未找到指定图号，不补入未召回证据。')
                preset='image'
            else:snapshot=self.text_snapshot(db,preset)
            # Online mode intentionally uses a fresh audit directory: it really
            # calls the answer model instead of returning a cached answer.
            folder=self.session/'online_calls'/secrets.token_hex(8) if online else self.cache/'qwen_calls'
            answer=generate(snapshot,folder,allow)
            current=db.query_image(image=node['image_path'],top_k=3) if image else self.text_snapshot(db,preset)
            if image:current['evidence']=[e for e in current['evidence'] if 'figure 8-4' in e['excerpt'].lower()]
            if current['version']!=snapshot['version'] or current['generation']!=snapshot['generation'] or digest(current['evidence'])!=digest(snapshot['evidence']):
                raise RuntimeError('生成期间知识版本发生变化，请重新查询。')
            if answer['validation_errors']:raise ValueError('模型回答未通过引用检查，请查看原始调用记录。')
            result=dict(time=now(),preset=preset,mode=mode,live_api=online,snapshot=snapshot,qwen=answer)
            name=datetime.now().strftime('%H%M%S_%f')+'_'+version+'_'+preset+'.json'
            write(self.session/'queries'/name,result)
            self.log('图片查询' if image else '文字查询',dict(version=version,preset=preset,mode=mode,cache_hit=answer['cache_hit'],request_id=answer['request_id']))
            return result
        finally:db.close()
    def text_snapshot(self,db,preset):
        snapshot=db.query(QUESTIONS[preset],20 if preset=='records' else 5,'hybrid')
        if preset=='records':
            # The question explicitly scopes the page. This source filter is
            # identical in V1/V2 and does not use the expected answer labels.
            snapshot['evidence']=[e for e in snapshot['evidence'] if e['source_pdf_page']==131 or e.get('related_source_page')==131][:5]
            snapshot['source_filter']=dict(source_pdf_page=131)
            snapshot['status']='EVIDENCE_FOUND' if snapshot['evidence'] else 'INSUFFICIENT_EVIDENCE'
        return snapshot
    def asset(self,path):
        p=Path(path).resolve()
        # Only paths registered by the app are addressable, never arbitrary GET paths.
        key=digest(str(p))[:24];self.files[key]=p;return '/asset/'+key
    def evidence_view(self,e):
        result=dict(e)
        if result.get('pdf'):result['pdf_url']=self.asset(result.pop('pdf'))+'#page='+str(result['package_pdf_page'])
        if result.get('image'):result['image_url']=self.asset(result.pop('image'))
        return result
    def result_view(self,r):
        return dict(time=r['time'],preset=r['preset'],mode=r['mode'],live_api=r['live_api'],version=r['snapshot']['version'],
            question=r['snapshot']['query'],status=r['qwen']['raw_answer']['status'],answer=r['qwen']['raw_answer']['answer'],
            citations=r['qwen']['raw_answer']['citations'],request_id=r['qwen']['request_id'],cache_hit=r['qwen']['cache_hit'],
            evidence=[self.evidence_view(e) for e in r['snapshot']['evidence']])
    def state(self):
        db=self.store()
        try:
            active=db.state();v1=db.version('V1')
            has_v2=db.db.execute("SELECT 1 FROM versions WHERE id='V2'").fetchone()
            v2=db.version('V2') if has_v2 else None
            revisions=[]
            for v in [v1,v2]:
                if not v:continue
                n=next(n for n in v['nodes'] if n['node_id']==IMAGE_NODE)
                text=next(n['text'] for n in v['nodes'] if n['node_id']=='p131-text-y296-x72')
                revisions.append(dict(version=v['id'],state=v['state'],image_url=self.asset(n['image_path']),caption=n['text'],
                    original_page=n['media_origin_source_page'],appearance_page=n['source_page'],paragraph=text,pdf_url=self.asset(v['pdf'])))
            sources=[]
            for version in ['V1','V2']:
                m=read(self.session/version/'document_manifest.json')
                sources.append(dict(version=version,url=self.asset(self.session/version/m['file'])))
            results=[]
            for p in sorted((self.session/'queries').glob('*.json')) if (self.session/'queries').exists() else []:
                results.append(self.result_view(read(p)))
            return dict(token=self.token,active=active,staged=v2['state'] if v2 else None,session=self.session.name,
                api_allowed=self.allow and bool(os.environ.get('DASHSCOPE_API_KEY','').strip()),questions=QUESTIONS,sources=sources,
                source_nodes=len(v1['nodes']),text_vectors=v1['stats']['text_vectors'],image_vectors=v1['stats']['image_vectors'],
                changes=[c for c in v2['stats']['changes'] if c['change']!='unchanged'] if v2 else [],
                reuse=dict(text_reused=len(v2['stats']['embedding_reused']),text_new=len(v2['stats']['embedding_created']),
                    image_reused=len(v2['stats']['image_embedding_reused']),image_new=len(v2['stats']['image_embedding_created'])) if v2 else None,
                revisions=revisions,results=results,events=read(self.session/'events.json'))
        finally:db.close()
    def prepare(self):
        # Run real V1 -> V2 queries to complete the exact-input model cache.
        self.reset();receipts=[]
        for version in ['V1','V2']:
            if version=='V2':self.stage();self.approve();self.publish()
            for preset in QUESTIONS:
                r=self.query(preset,preparing=True);receipts.append(dict(version=version,preset=preset,cache_hit=r['qwen']['cache_hit'],request_id=r['qwen']['request_id']))
            r=self.query(image=True,preparing=True);receipts.append(dict(version=version,preset='image',cache_hit=r['qwen']['cache_hit'],request_id=r['qwen']['request_id']))
        write(self.output/'rehearsal_receipts.json',receipts)
        self.reset();print('Prepared exact-input caches; current session reset to V1.',flush=True)

def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,fmt,*args):pass
        def send_bytes(self,body,content_type='application/json; charset=utf-8',status=200):
            self.send_response(status);self.send_header('Content-Type',content_type);self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
        def json(self,value,status=200):self.send_bytes(json.dumps(value,ensure_ascii=False).encode('utf-8'),status=status)
        def allowed_host(self):return self.headers.get('Host') in [f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}']
        def do_GET(self):
            if not self.allowed_host():self.json({'error':'Local host only'},403);return
            path=urlsplit(self.path).path
            if path=='/api/state':
                with app.lock:self.json(app.state())
            elif path.startswith('/asset/'):
                file=app.files.get(path.removeprefix('/asset/'))
                if not file or not file.is_file():self.json({'error':'Not found'},404);return
                self.send_bytes(file.read_bytes(),mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
            else:
                name={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/guide':'guide.html'}.get(path)
                if not name or not (WEB/name).exists():self.json({'error':'Not found'},404);return
                self.send_bytes((WEB/name).read_bytes(),mimetypes.guess_type(name)[0]+'; charset=utf-8')
        def do_POST(self):
            if not self.allowed_host() or urlsplit(self.path).path!='/api/action':self.json({'error':'Not found'},404);return
            if self.headers.get('X-Demo-Token')!=app.token:self.json({'error':'Invalid local session token'},403);return
            size=int(self.headers.get('Content-Length','0'))
            if size>4096:self.json({'error':'Request too large'},413);return
            try:
                data=json.loads(self.rfile.read(size));action=data.get('action')
                with app.lock:
                    if action=='reset':app.reset()
                    elif action=='stage':app.stage()
                    elif action=='approve':app.approve()
                    elif action=='publish':app.publish()
                    elif action in ['query','image_query']:app.query(data.get('preset','records'),data.get('mode','cached'),action=='image_query')
                    else:raise ValueError('未知操作。')
                    self.json(app.state())
            except Exception as e:
                message=str(e).replace(os.environ.get('DASHSCOPE_API_KEY',''), '[REDACTED]') if os.environ.get('DASHSCOPE_API_KEY') else str(e)
                self.json({'error':message},400)
    return Handler

def main():
    p=argparse.ArgumentParser(description='Local dynamic knowledge-base presentation')
    p.add_argument('--output',type=Path,default=DEFAULT_OUTPUT);p.add_argument('--port',type=int,default=8766)
    p.add_argument('--allow-api-call',action='store_true');p.add_argument('--prepare',action='store_true');p.add_argument('--open',action='store_true')
    a=p.parse_args();app=Demo(a.output,a.allow_api_call)
    if a.prepare:app.prepare();return
    server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(app));url=f'http://127.0.0.1:{server.server_port}/'
    print('Dynamic KB presentation: '+url,flush=True)
    if a.open:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
