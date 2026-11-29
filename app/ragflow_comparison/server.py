"""Independent comparison server; original code/data are never imported or written."""
import argparse
import json
import os
from pathlib import Path
import secrets
import threading
import webbrowser
from urllib.parse import urlsplit, unquote, parse_qs
from knowledge_feedback_demo.server import Handler as BaseHandler, KnowledgeServer
from dynamic_kb_demo.workbench import Workbench, ROOT
from dynamic_kb_demo.workspace import Workspace
from dynamic_kb_demo.core import now
from .client import Client, configure, public, PRIVATE
from .sync_control import SyncManager, SyncStopped, BUSY

class Handler(BaseHandler):
    def list_directory(self,path):
        self.send_error(403,'Directory listing is disabled')
    def do_GET(self):
        path=unquote(urlsplit(self.path).path)
        checked=path.replace('\\','/').casefold()
        blocked=checked.startswith(('/private','/ragflow_comparison','/models','/dynamic_kb_demo','/knowledge_feedback_demo','/graphrag_demo')) or any(x in checked.split('/') for x in ('..','.git','__pycache__')) or Path(checked).suffix in ('.sqlite','.sqlite-wal','.sqlite-shm','.db','.py','.pyc','.env','.onnx','.dll') or checked.endswith('/snapshot.json')
        if blocked:self.send_error(403);return
        if path=='/':self.path='/index.html';return super().do_GET()
        if path=='/api/ragflow':
            if not self.allowed_host():self.json({'error':'Host not allowed'},403);return
            try:
                role=parse_qs(urlsplit(self.path).query).get('role',['reader'])[0]
                docs,nodes,_,_=self.server.workspace.collection()
                docs=[d for d in docs if role in d.get('allowed_roles',['reader','editor','reviewer'])]
                allowed={d['id'] for d in docs};nodes=[n for n in nodes if n['document_id'] in allowed]
                value=self.server.workspace.h.remote.state(docs,nodes)
                value['api_allowed']=self.server.workbench.allow
                value['has_qwen_key']=bool(os.environ.get('DASHSCOPE_API_KEY'))
                value['tasks']=self.server.workspace.state(role)['tasks']
                value['controllable_sync_tasks']=self.server.sync_tasks.active_ids()
                from .status import add_catalog
                value=add_catalog(self.server.workspace,value,docs,role)
                self.json(value)
            except Exception as e:self.json({'error':str(e)},422)
            return
        return super().do_GET()
    def do_POST(self):
        if urlsplit(self.path).path!='/api/ragflow':return super().do_POST()
        origins=(f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}')
        if not self.allowed_host() or self.headers.get('Origin') not in (None,*origins) or not secrets.compare_digest(self.headers.get('X-Knowledge-Token',''),self.server.token):
            self.json({'error':'请从对比版本机页面操作'},403);return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=64000:raise ValueError('请求大小无效')
            payload=json.loads(self.rfile.read(length));action=payload.get('action');fields=payload.get('fields',{});role=payload.get('role','reader')
            if role!='reviewer':raise PermissionError('连接配置及远程同步请切换为“审核与管理人员”')
            ws=self.server.workspace
            if action=='configure':
                if any(t['state'] in BUSY for t in ws.state(role)['tasks']):raise ValueError('处理任务运行或暂停中，请先完成或停止任务，再修改连接配置')
                result=configure(fields)
                if fields.get('dashscope_api_key'):
                    key=str(fields['dashscope_api_key']).strip()
                    if any(c in key for c in '\r\n'):raise ValueError('千问密钥格式无效')
                    PRIVATE.mkdir(exist_ok=True);(PRIVATE/'chat.json').write_text(json.dumps(dict(key=key,allow=fields.get('allow_qwen') is True)),encoding='utf-8')
                    os.environ['DASHSCOPE_API_KEY']=key
                self.server.workbench.allow=fields.get('allow_qwen') is True
                old_chat=json.loads((PRIVATE/'chat.json').read_text(encoding='utf-8')) if (PRIVATE/'chat.json').exists() else {}
                old_chat['allow']=self.server.workbench.allow
                (PRIVATE/'chat.json').write_text(json.dumps(old_chat),encoding='utf-8')
                result.update(api_allowed=self.server.workbench.allow)
            elif action=='test':result=Client().test()
            elif action in ('pause_sync','resume_sync','stop_sync'):
                result=self.server.sync_tasks.request(str(fields.get('task_id','')),action.split('_')[0])
            elif action in ('preview_remove','remove','preview_remove_draft','remove_draft'):
                from . import removal
                if any(t['state'] in BUSY for t in ws.state(role)['tasks']):raise ValueError('请先完成或停止当前处理任务，再移除资料')
                cleanup_draft=str(fields.get('draft_id','')) if action.endswith('_draft') else None
                if cleanup_draft:
                    metadata=removal.draft_metadata(ws,cleanup_draft,role);identifier=metadata['id']
                else:
                    identifier=str(fields.get('document_id',''))
                    docs=ws.collection()[0];metadata=next((d for d in docs if d['id']==identifier and role in d.get('allowed_roles',['reader','editor','reviewer'])),None)
                if metadata is None:raise PermissionError('资料不存在、已撤销或无权限')
                preview=removal.plan(ws.h.remote,metadata)
                if action in ('preview_remove','preview_remove_draft'):result=dict(removal.public_plan(preview),draft_id=cleanup_draft)
                else:
                    if fields.get('confirm_remove') is not True:raise ValueError('请先查看移除范围并确认')
                    binding=str(fields.get('binding',''))
                    if binding!=preview['binding']:raise ValueError('资料同步记录已变化，请重新查看移除范围后确认')
                    if not preview['items'] and not preview['versions']:raise ValueError('没有可移除的同步记录')
                    control=self.server.sync_tasks.create([identifier],'remove');task=control.id
                    def remove_run():
                        try:
                            control.start();control.progress(1,'正在移除 '+metadata['title'])
                            with ws.lock:
                                checked=removal.draft_metadata(ws,cleanup_draft,role) if cleanup_draft else metadata
                                report=removal.execute(ws.h.remote,checked,binding,control.progress)
                                audit=ws.db()
                                try:ws.audit(audit,role,'ragflow_remove',report);audit.db.commit()
                                finally:audit.close()
                            control.finish('DONE','草稿的 RAGFlow 残留已清理，本地草稿状态保持不变' if cleanup_draft else '已从 RAGFlow 移除；本地原文、历史与图谱保留',[report])
                        except Exception as e:control.finish('FAILED','移除未完成：'+str(e),error=type(e).__name__)
                    ws.pool.submit(remove_run);result=dict(task_id=task)
            elif action in ('sync','native_parse'):
                ids=fields.get('document_ids',[])
                if not isinstance(ids,list) or not ids or len(ids)>100:raise ValueError('请勾选 1–100 份资料')
                docs,nodes,_,base=ws.collection();permitted={d['id']:d for d in docs if role in d.get('allowed_roles',['reader','editor','reviewer'])}
                if set(ids)-set(permitted):raise PermissionError('所选资料不存在或无权限')
                if fields.get('confirm_remote_upload') is not True:raise ValueError('请确认将所选资料同步至配置的RAGFlow服务')
                client=Client();control=self.server.sync_tasks.create(ids,action);task=control.id
                def run():
                    reports=[]
                    try:
                        control.start();control.progress(1,'连接RAGFlow并检查模型与权限');client.test()
                        for i,identifier in enumerate(ids):
                            control.checkpoint()
                            d=permitted[identifier];local=[n for n in nodes if n['document_id']==identifier]
                            def progress(j,total,message):control.progress(int(5+90*(i+j/max(1,total))/len(ids)),d['title']+'：'+message+f' {j}/{total}',reports)
                            report=ws.h.remote.sync_document(d,local,progress,checkpoint=control.checkpoint)
                            if action=='native_parse':
                                control.checkpoint()
                                client.request('POST',f'/datasets/{report["datasets"]["archive_id"]}/chunks',dict(document_ids=[report['archive_document']]))
                            reports.append(dict(document_id=identifier,created=report['created_chunks'],reused=report['reused_chunks']))
                        if ws.collection()[3]!=base:raise ValueError('同步期间资料已改变。旧快照已留存，请同步当前版本后再查。')
                        control.checkpoint()
                        control.finish('DONE','RAGFlow受控索引同步完成'+('；原生解析任务已提交，请到RAGFlow后台查看' if action=='native_parse' else ''),reports)
                    except SyncStopped:control.finish('CANCELLED','已停止；已完成片段保留',reports)
                    except Exception as e:control.finish('FAILED',str(e),reports,error=type(e).__name__)
                ws.pool.submit(run);result=dict(task_id=task)
            else:raise ValueError('未知RAGFlow操作')
            self.json(result)
        except PermissionError as e:self.json({'error':str(e)},403)
        except Exception as e:self.json({'error':str(e)},422)

def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8771);p.add_argument('--host',default='127.0.0.1');p.add_argument('--open',action='store_true');p.add_argument('--allow-api-call',action='store_true');args=p.parse_args()
    chat=PRIVATE/'chat.json'
    saved=json.loads(chat.read_text(encoding='utf-8')) if chat.exists() else {}
    if saved.get('key'):os.environ['DASHSCOPE_API_KEY']=saved['key']
    server=KnowledgeServer((args.host,args.port),Handler)
    server.token=secrets.token_urlsafe(24);server.workbench=Workbench(allow=args.allow_api_call or saved.get('allow') is True)
    server.workspace=Workspace(server.workbench,recover_tasks=True,connect_graph=True);server.hierarchy=server.workspace.h;server.feedback_lock=threading.RLock()
    server.sync_tasks=SyncManager(server.workspace);server.sync_tasks.recover()
    print(f'RAGFlow comparison: http://127.0.0.1:{args.port}/',flush=True)
    if args.open:webbrowser.open(f'http://127.0.0.1:{args.port}/')
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.workspace.pool.shutdown(wait=False);server.server_close()
if __name__=='__main__':main()
