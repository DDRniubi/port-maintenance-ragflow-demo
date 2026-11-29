"""Knowledge showcase, document edits and feedback on the original multimodal RAG."""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from time import time_ns
from urllib.parse import quote, urlsplit, parse_qs

from .common import ROOT
from dynamic_kb_demo.workbench import Workbench
from dynamic_kb_demo.hierarchical import Hierarchical
from dynamic_kb_demo.workspace import Workspace


def page_url(port):
    path = ROOT / '码头运维动态知识库与智能检索/index.html'
    revision = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    return f'http://127.0.0.1:{port}/' + quote('码头运维动态知识库与智能检索/index.html') + f'?v={revision}&launch={time_ns()}'


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate')
        super().end_headers()

    def json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def allowed_host(self):
        return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

    def do_GET(self):
        if not self.allowed_host():
            self.json({'error': 'Host not allowed'}, 403)
            return
        path = urlsplit(self.path).path
        if path == '/api/knowledge/state':
            self.json({'token': self.server.token, 'capabilities': ['knowledge-showcase-v1', 'feedback-v1', 'unified-rag-v1', 'document-edit-v1', 'hierarchical-retrieval-v1','full-workspace-v1','graphrag-integrated-v1','dynamic-graph-v1','incremental-dependencies-v1','knowledge-quality-v1'], 'api_allowed': self.server.workbench.allow})
        elif path == '/api/knowledge/workspace':
            try:
                params=parse_qs(urlsplit(self.path).query)
                action=params.get('action',['state'])[0];role=params.get('role',['reader'])[0]
                if action not in ('state','document','draft','graph_catalog'):raise PermissionError('该操作需要经过同源令牌校验的 POST 请求')
                fields={k:v[0] for k,v in params.items()}
                self.json(self.server.workspace.action(action,fields,role))
            except PermissionError as error:self.json({'error':str(error)},403)
            except Exception as error:self.json({'error':str(error)},422)
        elif path == '/api/knowledge/hierarchy':
            try:
                with self.server.feedback_lock:
                    self.json(self.server.hierarchy.catalog())
            except Exception as error:
                self.json({'error': f'资料目录加载失败：{type(error).__name__}: {error}'}, 500)
        elif path == '/api/knowledge/feedback':
            try:
                with self.server.feedback_lock:
                    self.json(self.server.workbench.feedback_state(parse_qs(urlsplit(self.path).query).get('question',[None])[0]))
            except (ValueError, OSError) as error:
                self.json({'error': str(error)}, 422)
        elif path == '/api/knowledge/rag':
            try:
                with self.server.feedback_lock:
                    self.json(self.server.workbench.state())
            except (ValueError, OSError) as error:
                self.json({'error': str(error)}, 422)
        elif path == '/':
            self.send_response(302)
            self.send_header('Location', page_url(self.server.server_port))
            self.end_headers()
        else:
            super().do_GET()

    def do_POST(self):
        origins = (f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}')
        if not self.allowed_host() or self.headers.get('Origin') not in (None, *origins) or not secrets.compare_digest(self.headers.get('X-Knowledge-Token', ''), self.server.token):
            self.json({'error': '请从本机知识库页面提交操作。'}, 403)
            return
        path = urlsplit(self.path).path
        if path not in ('/api/knowledge/feedback', '/api/knowledge/rag', '/api/knowledge/hierarchy','/api/knowledge/workspace'):
            self.json({'error': 'Unknown endpoint'}, 404)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= (24*1024*1024 if path.endswith(('/rag','/workspace')) else 1024*1024):
                self.json({'error': '输入为空或超过本接口的上传限制。'}, 400)
                return
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError('请求主体必须是 JSON 对象。')
            with self.server.feedback_lock:
                if path.endswith('/workspace'):
                    action=payload.get('action');fields=payload.get('fields',{});role=payload.get('role','reader')
                    if action=='sample':
                        from dynamic_kb_demo.core import read
                        import base64
                        samples=read(ROOT/'datasets/full_demo_v1/examples.json')['samples']
                        sample=next((s for s in samples if s['id']==fields.get('sample_id')),None)
                        if not sample:raise ValueError('未知样例')
                        fields=dict(sample,filename=sample['file'],update_graph=fields.get('update_graph') is True,data_base64=base64.b64encode((ROOT/'datasets/full_demo_v1'/sample['file']).read_bytes()).decode())
                        action='stage'
                    result=self.server.workspace.action(action,fields,role)
                elif path.endswith('/hierarchy'):
                    action=payload.get('action')
                    if action=='retrieve':result=self.server.hierarchy.retrieve(payload.get('fields',{}))
                    elif action=='compare':
                        fields=payload.get('fields',{})
                        result={'baseline':self.server.hierarchy.retrieve(dict(fields,lambda_document=0,lambda_content=0),save=False),
                                'weighted':self.server.hierarchy.retrieve(fields,save=False)}
                    elif action=='answer':result=self.server.hierarchy.answer(payload.get('fields',{}))
                    elif action=='feedback_check':
                        from dynamic_kb_demo.evaluate_hierarchy import feedback_experiment
                        result=feedback_experiment(float(payload.get('weight',.2)))
                    else:raise ValueError('未知分层检索操作')
                elif path.endswith('/feedback'):
                    result = self.server.workbench.feedback_action(payload.get('action'), payload)
                else:
                    action = payload.get('action')
                    if action == 'query':
                        result = {'query': self.server.workbench.ask(payload.get('question'))}
                    elif action == 'stage':
                        result = {'draft': self.server.workbench.stage(payload.get('kind'), payload.get('fields', {}))}
                    elif action == 'publish':
                        result = {'draft': self.server.workbench.publish(payload.get('draft_id'), payload.get('binding'), payload.get('reviewed'))}
                    elif action == 'retry':
                        db = self.server.workbench.store()
                        try:result = {'draft': self.server.workbench.finish(db, payload.get('draft_id'))}
                        finally:db.close()
                    else:
                        raise ValueError('未知资料编辑操作。')
            self.json(result)
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            self.json({'error': str(error)}, 422)
        except PermissionError as error:
            self.json({'error':str(error)},403)
        except Exception as error:
            self.json({'error': f'操作失败：{type(error).__name__}: {error}'}, 500)


class KnowledgeServer(ThreadingHTTPServer):
    allow_reuse_address = False


def main():
    parser = argparse.ArgumentParser(description='码头运维动态知识库与智能检索展示')
    parser.add_argument('--port', type=int, default=8770)
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--allow-api-call', action='store_true')
    args = parser.parse_args()
    server = KnowledgeServer(('127.0.0.1', args.port), Handler)
    try:
        server.token = secrets.token_urlsafe(24)
        server.workbench = Workbench(allow=args.allow_api_call)
        server.hierarchy = Hierarchical(server.workbench)
        server.workspace = Workspace(server.workbench,recover_tasks=True,connect_graph=True)
        server.feedback_lock = threading.RLock()
        url = page_url(server.server_port)
        print(f'Knowledge presentation: {url}', flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
