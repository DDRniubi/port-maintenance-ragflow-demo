"""Complete demo workspace: asynchronous intake, immutable revisions, feedback and recovery."""
import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime,timezone
import html
import io
import json
from pathlib import Path
import secrets
import sqlite3
import threading
from zipfile import ZipFile,ZIP_DEFLATED
from PIL import Image
from .core import digest,read,write,now,norm
from .workbench import ROOT,url
from .hierarchical import Hierarchical
from .local_models import LocalModels
from .materials import extract,align_nodes,chunks
from . import knowledge_quality as quality

ROLES={'reader':set(),'editor':{'stage','resolve','feedback','feedback_issue','graph_prepare','discard_draft','restore_draft'},'reviewer':{'stage','resolve','feedback','feedback_issue','graph_prepare','publish','rollback','revoke','reactivate','backup','restore_check','discard_draft','restore_draft'}}


class Workspace:
    def __init__(self,workbench,recover_tasks=False,connect_graph=False):
        self.w=workbench;self.h=Hierarchical(workbench);self.models=LocalModels();self.pool=ThreadPoolExecutor(max_workers=1);self.lock=threading.RLock()
        db=self.db()
        try:
            self.h.ensure(db)
            for row in db.db.execute('SELECT id,metadata FROM hierarchy_documents').fetchall():
                metadata=json.loads(row['metadata'])
                if metadata.get('managed_by')=='workspace' and not metadata.get('source_files'):
                    saved=db.db.execute("SELECT payload FROM workspace_revisions WHERE document_id=? AND state='PUBLISHED' ORDER BY revision DESC LIMIT 1",(row['id'],)).fetchone()
                    if saved:
                        metadata['source_files']=json.loads(saved[0])['files']
                        db.db.execute('UPDATE hierarchy_documents SET metadata=? WHERE id=?',(json.dumps(metadata,ensure_ascii=False),row['id']))
            if recover_tasks:db.db.execute("UPDATE workspace_tasks SET state='INTERRUPTED',message='服务重启中断，请重新提交或重试' WHERE state IN ('QUEUED','RUNNING')")
            db.db.commit()
        finally:db.close()
        if connect_graph:
            from .graph_bridge import register
            register(self)

    def db(self):
        db=self.w.store();db.db.executescript('''
        CREATE TABLE IF NOT EXISTS workspace_revisions(id TEXT PRIMARY KEY,document_id TEXT,revision INTEGER,state TEXT,base TEXT,payload TEXT,binding TEXT,created TEXT,error TEXT);
        CREATE TABLE IF NOT EXISTS workspace_tasks(id TEXT PRIMARY KEY,state TEXT,progress INTEGER,message TEXT,result TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS workspace_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,time TEXT,role TEXT,action TEXT,detail TEXT);
        CREATE TABLE IF NOT EXISTS workspace_backups(id TEXT PRIMARY KEY,path TEXT,manifest TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS workspace_preferences(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS workspace_issues(id TEXT PRIMARY KEY,question TEXT,problem TEXT,state TEXT,created TEXT);
        ''')
        quality.ensure(db)
        from .graph_updates import ensure as ensure_graph
        ensure_graph(db)
        from .dependencies import ensure as ensure_dependencies
        ensure_dependencies(db)
        db.db.commit();return db

    def audit(self,db,role,action,detail):db.db.execute('INSERT INTO workspace_audit(time,role,action,detail) VALUES(?,?,?,?)',(now(),role,action,json.dumps(detail,ensure_ascii=False)))

    def collection(self):
        db=self.db()
        try:return self.h.collection(db)
        finally:db.close()

    @staticmethod
    def revision_status(db, draft):
        """Classify duplicate historical drafts without rewriting their payloads."""
        if draft['state']=='DRAFT':
            published=db.db.execute("SELECT id,revision FROM workspace_revisions WHERE document_id=? AND state='PUBLISHED' AND revision>=? ORDER BY revision DESC,rowid DESC LIMIT 1",(draft['document_id'],draft['revision'])).fetchone()
            if published:
                draft.update(state='SUPERSEDED',current_published_id=published['id'],current_published_version='W'+str(published['revision']))
        return draft

    def state(self,role='reader'):
        db=self.db()
        try:
            docs,nodes,active,fingerprint=self.h.collection(db)
            published_ids={r[0] for r in db.db.execute("SELECT document_id FROM workspace_revisions WHERE state='PUBLISHED' UNION SELECT id FROM hierarchy_documents")}|{d['id'] for d in docs}
            scope=self.h.remote.client_factory().scope
            residue_ids={r[0] for r in db.db.execute("SELECT document_id FROM ragflow_item_owners WHERE scope=? UNION SELECT document_id FROM ragflow_removals WHERE scope=? AND state!='REMOVED'",(scope,scope))}
            def revisions(deleted=False):
                rows=db.db.execute("SELECT * FROM workspace_revisions WHERE state"+('=' if deleted else '!=')+"'DISCARDED' ORDER BY rowid DESC LIMIT 30").fetchall()
                out=[]
                for row in rows:
                    item=dict(row);metadata=json.loads(item.pop('payload'))['metadata']
                    if role not in metadata.get('allowed_roles',list(ROLES)):continue
                    item['title']=metadata['title'];item['remote_cleanup_available']=role=='reviewer' and item['document_id'] not in published_ids and item['document_id'] in residue_ids
                    out.append(self.revision_status(db,item))
                return out
            drafts=revisions();deleted_drafts=revisions(True)
            discarded={r[0] for r in db.db.execute("SELECT id FROM workspace_revisions WHERE state='DISCARDED'")}
            tasks=[]
            for row in db.db.execute('SELECT * FROM workspace_tasks ORDER BY rowid DESC LIMIT 15'):
                r=dict(row);r['result']=json.loads(r['result']) if r['result'] else None
                if (r['result'] or {}).get('draft_id') not in discarded:tasks.append(r)
            visible=[d for d in docs if role in d.get('allowed_roles',list(ROLES))]
            report=ROOT/'outputs/full_demo_validation/report.json'
            return dict(documents=[dict({k:v for k,v in d.items() if not k.startswith('_')},objects=sum(n['document_id']==d['id'] for n in nodes),source_url=url(ROOT/d['path'])) for d in visible],
                active=active,fingerprint=fingerprint,quality_revision=quality.revision(db),drafts=drafts,deleted_drafts=deleted_drafts,tasks=tasks,models=self.models.status(),roles=list(ROLES),
                backups=[dict(row) for row in db.db.execute('SELECT id,created FROM workspace_backups ORDER BY rowid DESC')],
                audit=[dict(row) for row in db.db.execute('SELECT time,role,action,detail FROM workspace_audit ORDER BY id DESC LIMIT 40')],
                examples=read(ROOT/'datasets/full_demo_v1/examples.json') if (ROOT/'datasets/full_demo_v1/examples.json').exists() else {},
                api_allowed=self.w.allow,role=role,evaluation=read(report) if report.exists() else None,
                issues=[dict(r) for r in db.db.execute('SELECT * FROM workspace_issues ORDER BY rowid DESC LIMIT 20')],
                revoked=[json.loads(r[0]) for r in db.db.execute('SELECT metadata FROM hierarchy_documents') if json.loads(r[0]).get('status')=='REVOKED'] if role=='reviewer' else [])
        finally:db.close()

    def document(self,document_id):
        docs,nodes,active,fingerprint=self.collection();d=next((d for d in docs if d['id']==document_id),None)
        if not d:raise ValueError('资料不存在或已经撤销')
        selected=[n for n in nodes if n['document_id']==document_id]
        records,mapping=chunks(selected)
        db=self.db()
        try:history=[dict(r) for r in db.db.execute('SELECT id,revision,state,created FROM workspace_revisions WHERE document_id=? ORDER BY rowid DESC',(document_id,))]
        finally:db.close()
        maintenance=d.get('_maintenance')
        from .dependencies import public_summary
        return dict(document={k:v for k,v in d.items() if not k.startswith('_')},nodes=selected,records=records,source_to_records=mapping,graph=self.graph(document_id,selected,records),history=history,fingerprint=fingerprint,maintenance=public_summary(maintenance) if maintenance else None)

    @staticmethod
    def graph(document_id,nodes,records):
        hierarchy=[];associations=[];dependencies=[]
        for n in nodes:
            section='section-'+digest([document_id,n['section']])[:12]
            hierarchy.extend([dict(parent=document_id,child=section),dict(parent=section,child=n['id'])])
            associations.extend(dict(source=n['id'],target=k,type='图注或上下文关联') for k in n.get('related_ids',[]))
            if n.get('derived_from'):dependencies.append(dict(derived=n['id'],input=n['derived_from'],type='OCR 实际来源'))
        for r in records:dependencies.extend(dict(derived=r['id'],input=k,type='检索记录来源') for k in r['source_ids'])
        unique={digest(edge):edge for edge in hierarchy}
        return dict(hierarchy=list(unique.values()),associations=associations,dependencies=dependencies)

    def task_update(self,task,state,progress,message,result=None):
        db=self.db()
        try:
            db.db.execute('UPDATE workspace_tasks SET state=?,progress=?,message=?,result=? WHERE id=?',(state,progress,message,json.dumps(result,ensure_ascii=False) if result else None,task));db.db.commit()
        finally:db.close()

    def enqueue(self,action,fields,role):
        task='T-'+secrets.token_hex(6);db=self.db()
        try:
            db.db.execute('INSERT INTO workspace_tasks VALUES(?,?,?,?,?,?)',(task,'QUEUED',0,'等待本地处理',None,now()));db.db.commit()
        finally:db.close()
        def run():
            try:
                self.task_update(task,'RUNNING',5,'读取当前资料与版本')
                if action=='graph_prepare':
                    result=self.build_graph(fields['id'],role,task)
                else:
                    result=self.prepare(fields,role,task,feedback=action=='feedback')
                    if result['payload'].get('graph_update') and not result['payload']['issues']:
                        result=self.build_graph(result['id'],role,task)
                self.task_update(task,'DONE',100,'待确认版本准备完成',dict(draft_id=result['id']))
            except Exception as e:
                saved=locals().get('result');identifier=saved['id'] if saved else fields.get('id')
                self.task_update(task,'FAILED',100,str(e),dict(error=type(e).__name__,draft_id=identifier))
        self.pool.submit(run);return dict(task_id=task)

    @staticmethod
    def decode(value,limit=12*1024*1024):
        if not isinstance(value,str):raise ValueError('请选择文件')
        try:data=base64.b64decode(value,validate=True)
        except Exception:raise ValueError('上传文件编码无效')
        if not data or len(data)>limit:raise ValueError('文件为空或超过 12MB')
        return data

    def files(self,nodes,original,preview):
        files={str(Path(original).resolve()),str(Path(preview).resolve())}
        for n in nodes:
            if n.get('image_path'):files.add(str(Path(n['image_path']).resolve()))
        return {p:digest(Path(p).read_bytes()) for p in files}

    def preview(self,folder,meta,nodes,original):
        filename=folder/'revision.html';parts=['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{max-width:1000px;margin:35px auto;padding:0 24px;font:16px/1.9 Microsoft YaHei,sans-serif;color:#193b49}img{max-width:100%;max-height:500px}pre{white-space:pre-wrap}article{border-top:1px solid #ddd;padding:20px 0}td,th{border:1px solid #ccc;padding:6px}table{border-collapse:collapse}</style>',
             '<h1>'+html.escape(meta['title'])+'</h1><p>知识库独立修订；原始文件保留。版本 '+str(meta['revision'])+'</p><a href="'+url(original)+'">下载本次来源文件</a>']
        for n in nodes:
            parts.append('<article id="'+html.escape(n['id'],quote=True)+'"><b>'+html.escape(n.get('location',f"第 {n['page']} 页"))+'</b><p>'+html.escape(n['kind'])+'</p>')
            if n.get('cells'):parts.append('<table>'+''.join('<tr>'+''.join('<td>'+html.escape(str(c))+'</td>' for c in row)+'</tr>' for row in n['cells'])+'</table>')
            else:parts.append('<pre>'+html.escape(n['text'])+'</pre>')
            if n.get('image_path'):parts.append('<img alt="原文图片" src="'+url(n['image_path'])+'">')
            if n.get('confidence') is not None:parts.append('<p>OCR 置信度 '+str(round(n['confidence'],3))+'，请核对原图。</p>')
            parts.append('</article>')
            n['source_url']=url(filename,'#'+n['id'])
        filename.write_text(''.join(parts),encoding='utf-8');return filename

    def prepare(self,fields,role,task=None,feedback=False):
        docs,all_nodes,active,fingerprint=self.collection();docid=fields.get('document_id')
        previous=next((d for d in docs if d['id']==docid),None)
        if docid and previous is None:
            db=self.db()
            try:
                row=db.db.execute('SELECT metadata FROM hierarchy_documents WHERE id=?',(docid,)).fetchone()
                if row:previous=json.loads(row[0])
            finally:db.close()
        if previous and role not in previous.get('allowed_roles',list(ROLES)):raise PermissionError('当前演示角色没有该资料的修改范围')
        old=[n for n in all_nodes if n['document_id']==docid]
        if previous and previous.get('status')=='REVOKED':
            db=self.db()
            try:old=[json.loads(row[0]) for row in db.db.execute('SELECT payload FROM hierarchy_nodes WHERE document_id=?',(docid,))]
            finally:db.close()
        old.sort(key=lambda n:(n.get('order') if n.get('order') is not None else n['page']*100000+n['bbox'][1]*10+n['bbox'][0]/1000,n['id']))
        draft='W-'+secrets.token_hex(7);folder=self.w.session()/'workspace'/draft;folder.mkdir(parents=True)
        revision=(previous['revision']+1) if previous else 1
        if feedback:
            question=fields.get('question','').strip();correction=fields.get('correction','').strip();reason=fields.get('problem','').strip()
            if len(question)<2 or len(correction)<10 or len(reason)<5:raise ValueError('请填写原问题、问题说明及有依据的纠正内容')
            references=fields.get('references',[]);lookup={n['id']:n for n in all_nodes};validated=[]
            for reference in references:
                n=lookup.get(reference.get('id'));quote=reference.get('quote','')
                if not n or len(quote.strip())<10 or norm(quote) not in norm(n['text']):raise ValueError('反馈引文必须逐字来自当前有效资料')
                if n.get('source_type')=='user_feedback':raise ValueError('请引用原资料或已确认修订，不能仅用其他反馈自证')
                validated.append(dict(node_id=n['id'],content_hash=n['source_hash'],document_id=n['document_id'],quote=quote))
            if not validated:raise ValueError('至少选择一项真实依据；仅指出错误不能自动形成纠正结论')
            graph_connected=any(d['id']=='USACE-GRAPHRAG-MANUAL' for d in docs)
            before_query=self.h.retrieve(dict(question=question,device=fields.get('device','all'),engine='graph_hybrid' if graph_connected else 'learned',role=role),save=False)
            previous=next((d for d in docs if d['category']=='feedback' and norm(d.get('feedback_scope',{}).get('question',''))==norm(question)),None)
            docid=previous['id'] if previous else 'FBW-'+digest(norm(question))[:12];revision=previous['revision']+1 if previous else 1
            node=dict(id=docid+':feedback',kind='text',text=('【待核对冲突】\n' if fields.get('conflict') else '')+'原问题：'+question+'\n纠正说明：'+correction,page=1,bbox=[0,0,500,500],section='feedback',location='反馈正文',related_ids=[],
                      source_hash=digest(['feedback',question,correction,bool(fields.get('conflict'))]),source_references=validated)
            parsed=[node];original=folder/'feedback.md';original.write_text('# 知识反馈\n\n原问题：'+question+'\n\n问题说明：'+reason+'\n\n纠正：'+correction+'\n\n依据：\n'+json.dumps(validated,ensure_ascii=False,indent=2),encoding='utf-8')
            if fields.get('device') not in ('wire_rope','crane','lifting','all'):raise ValueError('请明确反馈适用设备')
            meta=dict(id=docid,title='反馈：'+question[:45],device=fields['device'],category='feedback',jurisdiction=fields.get('jurisdiction','DEMO'),
                      feedback_scope=dict(question=question,device=fields['device'],target_revision=fields.get('target_revision',''),conflict=bool(fields.get('conflict'))),references=validated,
                      references_valid=True,publisher='用户确认补充',topics=question+' '+correction[:250],source_kind='user_feedback')
            issues=[];changes=[dict(id=node['id'],change='modified' if previous else 'added',before='',after=node['text'])]
        else:
            meta=dict(previous or {});docid=docid or 'DOC-'+secrets.token_hex(5)
            mode=fields.get('mode','upload')
            if mode=='reprocess':
                if not previous:raise ValueError('请选择当前资料')
                parsed=deepcopy(old);original=ROOT/previous['path']
            elif mode=='history':
                historical=self.draft(fields['history_id'])
                if historical['state']!='PUBLISHED' or historical['document_id']!=docid:raise ValueError('历史来源无效')
                parsed=deepcopy(historical['payload']['nodes']);original=ROOT/historical['payload']['metadata']['path']
            elif mode=='enrich_tables':
                if not previous:raise ValueError('请选择现有 PDF 资料')
                import pdfplumber
                original=ROOT/previous['path'];parsed=deepcopy(old)
                with pdfplumber.open(original) as pdf:
                    for page_no,page in enumerate(pdf.pages,1):
                        for index,t in enumerate(page.find_tables()):
                            cells=[[norm(c or '') for c in row] for row in t.extract()];text='\n'.join(' | '.join(row) for row in cells)
                            identifier=docid+':table-p'+str(page_no)+'-'+str(index)
                            if any(n['id']==identifier for n in parsed):continue
                            parsed.append(dict(id=identifier,kind='table',text=text,cells=cells,headers=cells[0] if cells else [],
                                source_hash=digest(['table',text,cells]),page=page_no,bbox=list(t.bbox),section='PDF 表格',location=f'PDF 物理第 {page_no} 页 / 结构化表格 {index+1}',related_ids=[]))
            elif mode=='upload':
                name=Path(fields.get('filename','')).name
                if Path(name).suffix.lower() not in ('.pdf','.docx','.xlsx','.txt','.md','.png','.jpg','.jpeg','.webp'):raise ValueError('不支持该文件类型')
                original=folder/('source'+Path(name).suffix.lower());original.write_bytes(self.decode(fields.get('data_base64')))
                if task:self.task_update(task,'RUNNING',20,'解析正文、表格、图片与 OCR 来源位置')
                parsed=extract(original,folder/'images',self.models)
                for n in parsed:
                    n['id']=docid+':'+n['id'];n['related_ids']=[docid+':'+x for x in n['related_ids']]
                    if n.get('derived_from'):n['derived_from']=docid+':'+n['derived_from']
            else:
                if not previous:raise ValueError('请选择当前资料')
                parsed=deepcopy(old);n=next((x for x in parsed if x['id']==fields.get('node_id')),None)
                if not n:raise ValueError('资料对象不存在')
                original=ROOT/previous['path']
                if mode=='image':
                    raw=self.decode(fields.get('data_base64'))
                    with Image.open(io.BytesIO(raw)) as im:
                        if im.width*im.height>24000000:raise ValueError('图片过大')
                        p=folder/'replacement.png';im.convert('RGB').save(p)
                    refreshed=extract(p,folder/'replacement_ocr',self.models);fresh_image=refreshed[0];old_image_id=n['id']
                    remap={x['id']:(old_image_id if x is fresh_image else docid+':'+x['id']) for x in refreshed}
                    stale={x['id'] for x in parsed if x.get('derived_from')==old_image_id}
                    parsed=[x for x in parsed if x['id'] not in stale and x['id']!=old_image_id]
                    for x in refreshed:
                        x['id']=remap[x['id']];x['related_ids']=[remap[k] for k in x['related_ids']];x['page']=n['page'];x['location']=n.get('location','原图片位置')+' / 替图后识别'
                        if n.get('order') is not None:x['order']=n['order']+x.get('order',0)/1000
                        if x.get('derived_from'):x['derived_from']=old_image_id
                    fresh_image['text']=fields.get('text','');fresh_image['bbox']=n['bbox']
                    fresh_image['source_hash']=digest([fresh_image['kind'],fresh_image['text'],fresh_image['image_hash']])
                    for cap in parsed:
                        if cap['id'] in n.get('related_ids',[]) and cap['kind']=='caption':
                            cap['text']=fresh_image['text'];cap['source_hash']=digest(['caption',cap['text']]);fresh_image['related_ids'].append(cap['id'])
                    parsed.extend(refreshed);n=fresh_image
                elif mode=='table':
                    cells=fields.get('cells')
                    if not isinstance(cells,list) or not cells or len(cells)>100 or any(not isinstance(row,list) or not 1<=len(row)<=30 for row in cells):raise ValueError('表格格式无效')
                    n['cells']=[[str(c)[:2000] for c in row] for row in cells];n['text']='\n'.join(' | '.join(row) for row in n['cells'])
                    n['headers']=list(n['cells'][0])
                    n['formulas']=[];n['merged_ranges']=[]
                elif mode=='text':
                    value=fields.get('text','').strip()
                    if not 1<=len(value)<=18000:raise ValueError('正文须为 1–18000 字')
                    n['text']=value
                    if n['kind']=='ocr':n['manual_override']=True
                else:raise ValueError('未知修改方式')
                n['source_hash']=digest([n['kind'],n['text'],n.get('image_hash'),n.get('cells')])
            from .materials import refresh_ocr
            parsed=refresh_ocr(parsed,self.models)
            resolutions=fields.get('resolutions')
            if mode!='upload':resolutions=resolutions or {n['id']:n['id'] for n in parsed if any(o['id']==n['id'] for o in old)}
            parsed,issues,changes=align_nodes(old,parsed,resolutions)
            meta.update(id=docid,title=str(fields.get('title') or meta.get('title') or fields.get('filename','新资料'))[:160],
                        device=fields.get('device',meta.get('device','lifting')),category=fields.get('category',meta.get('category','manual')),
                        jurisdiction=fields.get('jurisdiction',meta.get('jurisdiction','DEMO')),publisher=fields.get('publisher',meta.get('publisher','用户上传')),
                        topics=fields.get('topics') or ' '.join(n['text'] for n in parsed)[:700],source_kind='user_revision' if previous else 'imported_source')
        if meta['device'] not in ('wire_rope','crane','lifting','all') or meta['category'] not in ('manual','regulation','guide','report','procedure','feedback') or meta['jurisdiction'] not in ('US','UK','CN','DEMO'):raise ValueError('资料范围标签无效')
        meta['source_edition']=meta.get('source_edition',meta.get('edition','用户上传'))
        meta.update(revision=revision,edition='W'+str(revision),path=str(Path(original).relative_to(ROOT)),sha256=digest(Path(original).read_bytes()),status='ACTIVE',
                    managed_by='workspace',scope_note='公开资料或明确标注的演示数据；适用范围需人工确认。')
        meta['allowed_roles']=fields.get('allowed_roles',meta.get('allowed_roles',['reader','editor','reviewer']))
        if not isinstance(meta['allowed_roles'],list) or not set(meta['allowed_roles'])<=set(ROLES) or 'reviewer' not in meta['allowed_roles']:raise ValueError('演示访问范围无效')
        for n in parsed:
            n['document_id']=docid;n['version']=meta['edition'];n['source_type']=meta['source_kind']
            if n.get('image_path'):n['image_url']=url(n['image_path'])
        meta['topics_explicit']=bool(fields.get('topics')) or bool(meta.get('topics_explicit'))
        settings=dict(meta.get('processing_settings') or {});requested=fields.get('processing_settings',{})
        if not isinstance(requested,dict) or set(requested)-{'chunk_chars','text_max_tokens'}:raise ValueError('不支持的加工设置')
        settings.update(requested)
        settings.setdefault('chunk_chars',1400);settings.setdefault('text_max_tokens',512)
        if settings['chunk_chars'] not in (350,700,1400) or settings['text_max_tokens'] not in (128,256,512):raise ValueError('分片或编码设置超出演示范围')
        meta['processing_settings']=settings
        preview=self.preview(folder,meta,parsed,original);meta['preview_url']=url(preview)
        if task:self.task_update(task,'RUNNING',65,'计算本地语义与视觉索引，复用未变内容')
        from . import dependencies as dep
        processing_models=self.models.for_settings(settings) if hasattr(self.models,'for_settings') else self.models
        db=self.db()
        try:
            old_maintenance_id=previous.get('maintenance_id') if previous else None
            old_maintenance=dep.load(db,old_maintenance_id) if old_maintenance_id else None
            if old_maintenance is None and previous and docid=='USACE-GRAPHRAG-MANUAL':
                old_maintenance=dep.bootstrap_legacy(previous,old);old_maintenance_id=dep.save(db,old_maintenance)
            engine,mapping=dep.build(db,meta,parsed,processing_models,old_maintenance,settings)
            engine.external_dependents=dep.external_impacts(docs,old,parsed,docid,role)
            graph_expected=fields.get('update_graph') is True or bool(previous and previous.get('graph_snapshot_id'))
            manifest=engine.manifest(graph_expected);dep.verify(manifest,meta,parsed,ready=False)
            meta['maintenance_id']=dep.save(db,manifest);db.db.commit()
        finally:db.close()
        records=engine.records
        actions=manifest['changes']
        missing_text=sum(x['action']=='computed' and x['kind']=='text_embedding' for x in actions)
        reused_text=sum(x['action'] in ('reused','cached') and x['kind']=='text_embedding' for x in actions)
        images=[n['image_path'] for n in parsed if n.get('image_path')]
        missing_images=sum(x['action']=='computed' and x['kind']=='image_embedding' for x in actions)
        reused_images=sum(x['action'] in ('reused','cached') and x['kind']=='image_embedding' for x in actions)
        low=[n['id'] for n in parsed if n.get('confidence',1)<.7 or any(f.get('cached') is None for f in n.get('formulas',[]))]
        payload=dict(metadata=meta,nodes=parsed,records=records,source_to_records=mapping,issues=issues,changes=changes,
                     files=self.files(parsed,original,preview),quality_review=low,preview_url=url(preview),
                     stats=dict(objects=len(parsed),records=len(records),semantic_new=missing_text,semantic_reused=reused_text,images=len(images),image_new=missing_images,image_reused=reused_images),
                     maintenance=dep.public_summary(manifest),maintenance_previous_id=old_maintenance_id,
                     model_processing_counts=getattr(processing_models,'counters',{}))
        payload['graph']=self.graph(docid,parsed,records)
        meta.pop('_graph_snapshot',None)
        meta.pop('_maintenance',None)
        if fields.get('update_graph') is True or (previous and previous.get('graph_snapshot_id')):
            payload['graph_previous_id']=previous.get('graph_snapshot_id') if previous else None
            meta.pop('graph_snapshot_id',None)
            payload['graph_update']=dict(status='WAITING_ALIGNMENT' if issues else 'WAITING',notice='待准备真实领域关系；准备完成后才能与正文一起发布')
        meta['source_files']=dict(payload['files'])
        if feedback:payload['before_query']=before_query
        binding=digest(dict(base=fingerprint,payload=payload));db=self.db()
        try:
            db.db.execute('INSERT INTO workspace_revisions VALUES(?,?,?,?,?,?,?,?,?)',(draft,docid,revision,'DRAFT',fingerprint,json.dumps(payload,ensure_ascii=False),binding,now(),''))
            self.audit(db,role,'prepare',dict(id=draft,document=docid));db.db.commit()
        finally:db.close()
        return self.draft(draft)

    def build_graph(self,identifier,role,task=None):
        from . import graph_updates as gu
        from . import dependencies as dep
        d=self.draft(identifier);p=d['payload']
        if d['state']!='DRAFT' or p['issues']:raise ValueError('请先完成草稿来源对齐，再准备图谱')
        if role not in p['metadata'].get('allowed_roles',list(ROLES)):raise PermissionError('没有该资料的图谱修改范围')
        expected=d['binding'];db=self.db()
        try:
            previous=gu.load(db,p['graph_previous_id']) if p.get('graph_previous_id') else None
            previous_maintenance=dep.load(db,p['maintenance_previous_id']) if p.get('maintenance_previous_id') else None
            staged=dep.load(db,p['metadata']['maintenance_id'])
        finally:db.close()
        try:
            if self.collection()[3]!=d['base']:raise ValueError('知识库已经更新，请重新提交修订后准备图谱')
            directory=self.w.output/'model_cache/dynamic_graph'
            def progress(i,total):
                if task:self.task_update(task,'RUNNING',70+int(20*i/max(total,1)),f'真实图谱抽取 {i+1}/{total}，校验原文依据')
            build_db=self.db()
            try:
                engine=dep.Engine(build_db,p['metadata'],previous_maintenance,staged)
                snapshot=gu.prepare_snapshot(p['metadata'],p['nodes'],previous,directory,self.w.allow,progress,engine=engine)
                engine.graph_ready=True;manifest=engine.manifest(True)
                dep.verify(manifest,p['metadata'],p['nodes']);dep.verify_graph_binding(manifest,snapshot);maintenance_id=dep.save(build_db,manifest);build_db.db.commit()
            finally:build_db.close()
            gu.verify(snapshot,p['metadata'],p['nodes'])
            db=self.db()
            try:
                db.db.execute('BEGIN IMMEDIATE')
                current=db.db.execute('SELECT binding,state FROM workspace_revisions WHERE id=?',(identifier,)).fetchone()
                if current['binding']!=expected or current['state']!='DRAFT':raise ValueError('草稿已变化，请重新准备图谱')
                sid=gu.save(db,snapshot);p['metadata']['graph_snapshot_id']=sid
                p['metadata']['maintenance_id']=maintenance_id;p['maintenance']=dep.public_summary(manifest)
                p['graph_update']=dict(status='READY',version=sid,stats=snapshot['stats'],diff=snapshot['diff'],community_mode=snapshot['community_mode'],
                    notice='真实关系与逐字依据已准备；确认后与正文共同发布。动态社区为连通分组及原文摘录。')
                binding=digest(dict(base=d['base'],payload=p))
                db.db.execute('UPDATE workspace_revisions SET payload=?,binding=? WHERE id=?',(json.dumps(p,ensure_ascii=False),binding,identifier))
                self.audit(db,role,'graph_prepared',dict(draft=identifier,graph=sid,stats=snapshot['stats']));db.db.commit()
            except Exception:db.db.rollback();raise
            finally:db.close()
        except Exception as error:
            # Preserve inspectable source draft; no active document/graph is changed.
            p['metadata'].pop('graph_snapshot_id',None);p['graph_update']=dict(status='FAILED',notice=str(error))
            db=self.db()
            try:
                binding=digest(dict(base=d['base'],payload=p))
                db.db.execute("UPDATE workspace_revisions SET payload=?,binding=? WHERE id=? AND state='DRAFT' AND binding=?",
                    (json.dumps(p,ensure_ascii=False),binding,identifier,expected));db.db.commit()
            finally:db.close()
            raise
        return self.draft(identifier)

    def draft(self,identifier):
        db=self.db()
        try:
            row=db.db.execute('SELECT * FROM workspace_revisions WHERE id=?',(identifier,)).fetchone()
            if not row:raise ValueError('修订不存在')
            d=dict(row);d['payload']=json.loads(d['payload']);return self.revision_status(db,d)
        finally:db.close()

    def change_draft_state(self,identifier,binding,role,restore=False):
        """Recoverable draft deletion; serialize against publication, never touch sources."""
        if role not in ROLES or ('restore_draft' if restore else 'discard_draft') not in ROLES[role]:raise PermissionError('当前角色不能管理草稿')
        with self.lock:
            db=self.db()
            try:
                db.db.execute('BEGIN IMMEDIATE')
                row=db.db.execute('SELECT * FROM workspace_revisions WHERE id=?',(identifier,)).fetchone()
                if row is None:raise ValueError('草稿不存在')
                metadata=json.loads(row['payload'])['metadata']
                if role not in metadata.get('allowed_roles',list(ROLES)):raise PermissionError('当前角色没有该草稿的管理范围')
                if not binding or row['binding']!=binding:raise ValueError('草稿内容已变化，请刷新后重新核对')
                expected='DISCARDED' if restore else 'DRAFT';target='DRAFT' if restore else 'DISCARDED'
                if row['state'] not in (expected,target):raise ValueError('已发布版本不能通过删除草稿操作移除')
                if db.db.execute("SELECT 1 FROM workspace_tasks WHERE state IN ('QUEUED','RUNNING','PAUSED','PAUSING','CANCELLING') LIMIT 1").fetchone():raise ValueError('有处理或同步任务尚未结束，请先完成或停止任务再管理草稿')
                if row['state']!=target:
                    db.db.execute('UPDATE workspace_revisions SET state=? WHERE id=?',(target,identifier))
                    self.audit(db,role,'restore_draft' if restore else 'discard_draft',dict(id=identifier,document_id=row['document_id'],revision=row['revision'],title=metadata['title']))
                db.db.commit()
                return dict(id=identifier,state=target,title=metadata['title'],notice='草稿已恢复。若原知识库版本已变化，仍需重新准备后才能发布。' if restore else '草稿已删除，已退出待发布列表；可在“已删除的草稿”中恢复。')
            except Exception:db.db.rollback();raise
            finally:db.close()

    def publish(self,identifier,binding,reviewed,quality_reviewed,role):
        if reviewed is not True:raise ValueError('请核对差异、来源和适用范围后确认')
        with self.lock:
            d=self.draft(identifier);p=d['payload']
            if d['state']!='DRAFT' or binding!=d['binding'] or digest(dict(base=d['base'],payload=p))!=binding:raise ValueError('修订状态或指纹不匹配')
            if self.collection()[3]!=d['base']:
                raise ValueError('这份草稿基于较早的知识库生成，当前知识库已变化。请在“资料接入”选择要更新的资料，重新上传文件生成草稿，再核对发布；本次未开始同步或发布。')
            if p['issues']:raise ValueError('存在未解决的来源对齐，请先处理')
            if p.get('graph_update') and p['graph_update']['status']!='READY':raise ValueError('领域图谱尚未准备完成，请准备或重试图谱后发布')
            if p['quality_review'] and quality_reviewed is not True:raise ValueError('请核对低置信度 OCR 或未缓存公式')
            # Prepare immutable remote chunks before advancing the local release pointer.
            # A remote failure leaves the previous published version effective.
            from .dependencies import load as load_dependencies
            remote_metadata=dict(p['metadata'])
            if remote_metadata.get('maintenance_id'):
                check=self.db()
                try:remote_metadata['_maintenance']=load_dependencies(check,remote_metadata['maintenance_id'])
                finally:check.close()
            self.h.remote.sync_document(remote_metadata,p['nodes'])
            for path,signature in p['files'].items():
                if digest(Path(path).read_bytes())!=signature:raise ValueError('来源文件在确认前发生变化')
            db=self.db()
            try:
                _,_,_,fingerprint=self.h.collection(db)
                if fingerprint!=d['base']:raise ValueError('知识库已经更新，请重新基于当前资料提交修订')
                if p['metadata'].get('maintenance_id'):
                    from . import dependencies as dep
                    maintenance=dep.load(db,p['metadata']['maintenance_id']);dep.verify(maintenance,p['metadata'],p['nodes'])
                    models=self.models.for_settings(p['metadata'].get('processing_settings',{})) if hasattr(self.models,'for_settings') else self.models
                    dep.verify_configuration(maintenance,models)
                if p['metadata'].get('graph_snapshot_id'):
                    from .graph_updates import load as load_graph,verify as verify_graph
                    graph_snapshot=load_graph(db,p['metadata']['graph_snapshot_id']);verify_graph(graph_snapshot,p['metadata'],p['nodes'])
                    if p['metadata'].get('maintenance_id'):dep.verify_graph_binding(maintenance,graph_snapshot)
                db.db.execute('BEGIN IMMEDIATE')
                db.db.execute('INSERT OR REPLACE INTO hierarchy_documents VALUES(?,?,?)',(d['document_id'],d['revision'],json.dumps(p['metadata'],ensure_ascii=False)))
                db.db.execute('DELETE FROM hierarchy_nodes WHERE document_id=?',(d['document_id'],))
                for n in p['nodes']:db.db.execute('INSERT INTO hierarchy_nodes VALUES(?,?,?)',(n['id'],d['document_id'],json.dumps(n,ensure_ascii=False)))
                db.db.execute("UPDATE workspace_revisions SET state='PUBLISHED' WHERE id=?",(identifier,));self.audit(db,role,'publish',dict(id=identifier,document=d['document_id']));db.db.commit()
            except Exception:db.db.rollback();raise
            finally:db.close()
        return self.draft(identifier)

    def resolve(self,identifier,resolutions,role):
        d=self.draft(identifier);p=d['payload'];selected=self.document(d['document_id']);old=selected['nodes']
        nodes,issues,changes=align_nodes(old,p['nodes'],resolutions)
        p.update(nodes=nodes,issues=issues,changes=changes);p['records'],p['source_to_records']=chunks(nodes)
        p['graph']=self.graph(d['document_id'],nodes,p['records'])
        folder=self.w.session()/'workspace'/identifier
        preview=self.preview(folder,p['metadata'],nodes,ROOT/p['metadata']['path']);p['files']=self.files(nodes,ROOT/p['metadata']['path'],preview)
        p['metadata']['source_files']=dict(p['files'])
        from . import dependencies as dep
        db=self.db()
        try:
            previous=dep.load(db,p['maintenance_previous_id']) if p.get('maintenance_previous_id') else None
            models=self.models.for_settings(p['metadata'].get('processing_settings',{})) if hasattr(self.models,'for_settings') else self.models
            engine,mapping=dep.build(db,p['metadata'],nodes,models,previous,p['metadata'].get('processing_settings'))
            docs,all_nodes,_,_=self.collection();engine.external_dependents=dep.external_impacts(docs,[n for n in all_nodes if n['document_id']==d['document_id']],nodes,d['document_id'],role)
            manifest=engine.manifest(bool(p.get('graph_update')));p['records']=engine.records;p['source_to_records']=mapping
            for kind,new_key,reused_key in [('text_embedding','semantic_new','semantic_reused'),('image_embedding','image_new','image_reused')]:
                p['stats'][new_key]=sum(x['kind']==kind and x['action']=='computed' for x in manifest['changes'])
                p['stats'][reused_key]=sum(x['kind']==kind and x['action'] in ('reused','cached') for x in manifest['changes'])
            p['metadata']['maintenance_id']=dep.save(db,manifest);p['maintenance']=dep.public_summary(manifest);db.db.commit()
        finally:db.close()
        if p.get('graph_update'):
            p['metadata'].pop('graph_snapshot_id',None)
            p['graph_update']=dict(status='WAITING_ALIGNMENT' if issues else 'WAITING',notice='来源映射已改变，请重新准备图谱（有效抽取缓存可复用）')
        binding=digest(dict(base=d['base'],payload=p));db=self.db()
        try:db.db.execute('UPDATE workspace_revisions SET payload=?,binding=? WHERE id=? AND state=?',(json.dumps(p,ensure_ascii=False),binding,identifier,'DRAFT'));self.audit(db,role,'resolve',dict(id=identifier));db.db.commit()
        finally:db.close()
        return self.draft(identifier)

    def recheck(self,identifier,role='reader'):
        d=self.draft(identifier)
        if d['state']!='PUBLISHED' or d['payload']['metadata']['category']!='feedback':raise ValueError('请选择已发布反馈')
        p=d['payload'];meta=p['metadata'];question=meta['feedback_scope']['question']
        engine='graph_hybrid' if any(d['id']=='USACE-GRAPHRAG-MANUAL' for d in self.collection()[0]) else 'learned'
        after=self.query(dict(question=question,device=meta['device'],engine=engine,role=role))
        before=p.get('before_query')
        hit=any(e['document_id']==d['document_id'] for e in after['evidence'])
        checks=[dict(name='原问题保持一致',passed=after['question']==question),dict(name='资料集合版本已推进',passed=bool(before and before['fingerprint']!=after['fingerprint'])),
                dict(name='有效证据命中本次反馈',passed=hit),dict(name='反馈与原文来源可追溯',passed=all(bool(e['source_url']) for e in after['evidence']))]
        return dict(before=before,after=after,checks=checks,passed=all(c['passed'] for c in checks),notice='本次为本地检索与证据摘录复查；没有冒充生成模型采用反馈。')

    def query(self,fields):
        fields=dict(fields,engine=fields.get('engine','learned'))
        if fields.get('image_example'):
            example=read(ROOT/'datasets/full_demo_v1/examples.json')['image_query']
            fields['image_base64']=base64.b64encode((ROOT/'datasets/full_demo_v1'/example).read_bytes()).decode()
        if fields.get('image_base64'):
            if fields.get('image_backend','ragflow')=='clip' and fields['engine'] not in ('learned','graph_hybrid'):raise ValueError('CLIP 备选请将文字检索方式切换为 RAGFlow 双层检索或图谱融合')
            raw=self.decode(fields['image_base64']);folder=ROOT/'outputs/full_demo_queries';folder.mkdir(exist_ok=True)
            with Image.open(io.BytesIO(raw)) as im:
                if im.width*im.height>24000000:raise ValueError('查询图片过大')
                p=folder/(digest(raw)+'.png');im.convert('RGB').save(p)
                import numpy as np
                variation=float(np.std(np.asarray(im.convert('L').resize((64,64)))))
            fields['_query_image_path']=str(p)
            ocr=self.models.ocr(p);recognized=' '.join(r['text'] for r in ocr['lines'] if r['confidence']>=.65)
            fields['question']=fields.get('question','').strip() or '检索与这张图片相关的资料和检查依据'
            fields['image_ocr']=recognized
            fields['_image_without_content']=variation<2 and not recognized.strip()
        result=self.h.retrieve(fields)
        result['query_image_url']=url(fields['_query_image_path']) if fields.get('_query_image_path') else None
        result['image_ocr']=fields.get('image_ocr','')
        result['image_quality_notice']='图片缺少可辨识文字或视觉变化，请换用清晰现场图片。' if fields.get('_image_without_content') else ''
        # Exact excerpts form an honest offline answer, with no fabricated paraphrase.
        result['answer']=dict(mode='local_evidence_excerpt',label='本地证据摘录 · 未调用生成模型',
            text='\n\n'.join('['+e['evidence_id']+'] '+e['text'] for e in result['evidence'][:3]) if result['evidence'] else '当前限定范围没有足够依据；请补充资料或修改范围。',
            citations=[dict(id=e['evidence_id'],quote=e['text'],url=e['source_url']) for e in result['evidence'][:3]])
        # Distinct jurisdiction/version is surfaced for comparison, not merged into a local rule.
        origins={(e['jurisdiction'],e['version']) for e in result['evidence']}
        result['scope_differences']=[dict(jurisdiction=j,version=v) for j,v in sorted(origins)]
        if len({j for j,v in origins})>1:result['answer']['scope_note']='命中不同来源地域，请分别核对适用范围；这里不自动合并成统一现场要求。'
        if any(e.get('scope',{}).get('conflict') for e in result['evidence'] if e.get('scope')):result['answer']['scope_note']='命中待核对冲突反馈，以下仅按来源列示，不作统一操作判定。'
        if result.get('identifier_notice'):result['answer']['scope_note']=result['identifier_notice']
        db=self.db()
        try:
            saved={k:v for k,v in result.items()};db.db.execute('INSERT OR REPLACE INTO workspace_preferences VALUES(?,?)',('last_query',json.dumps(saved,ensure_ascii=False)));db.db.commit()
        finally:db.close()
        return result

    def answer(self,fields):
        if fields.get('allow_api_call') is not True:raise PermissionError('请先明确勾选本次云端问答调用')
        from .qwen_answer import generate
        result=self.query(fields)
        if fields.get('expected_fingerprint') and result['fingerprint']!=fields['expected_fingerprint']:raise ValueError('资料已更新，请先重新检索')
        if fields.get('expected_quality_revision') is not None and fields['expected_quality_revision']!=result['quality_revision']:raise ValueError('资料评价已变化，请先重新检索')
        sources=[];images=[]
        if result.get('query_image_url'):
            from urllib.parse import unquote
            images.append(dict(id='QUERY_IMAGE',path=str(ROOT/unquote(result['query_image_url'].lstrip('/')))))
        for e in result['evidence']:
            for n in [e]+e['context']:
                if any(s['node_id']==n['id'] for s in sources):continue
                item=dict(node_id=n['id'],kind=n['kind'],excerpt=n['text'],source_type=n['source_type'],version=n['version'],source_pdf_page=n['page'],package_pdf_page=n['page'],source_document_id=n['document_id'],feedback_scope=n.get('scope'))
                if n.get('image_url') and len(images)<4:
                    from urllib.parse import unquote
                    item['image_attached']=True;images.append(dict(id='E'+str(len(sources)+1),path=str(ROOT/unquote(n['image_url'].lstrip('/')))))
                sources.append(item)
        snapshot=dict(query=result['question'],version=result['fingerprint'],generation=result['active']['generation'],status=result['status'],evidence=sources,scope_notice=result['source_notice']+' '+result.get('identifier_notice',''),vision_images=images)
        snapshot['quality_revision']=result['quality_revision']
        answer=generate(snapshot,self.w.output/'model_cache/full_workspace_qwen',self.w.allow,model='qwen3-vl-plus' if images else 'qwen-plus')
        if answer['validation_errors']:raise ValueError('真实模型引用校验失败，未填入人工答案')
        if self.collection()[3]!=result['fingerprint']:raise ValueError('生成期间资料已更新，请重查')
        check=self.db()
        try:
            if quality.revision(check)!=result['quality_revision']:raise ValueError('生成期间资料评价已变化，请重查')
        finally:check.close()
        return dict(retrieval=result,answer=answer,notice='图像引用只验证图片发送与来源ID，不代表视觉判断已通过业务审核。')

    def backup(self,role):
        identifier='B-'+secrets.token_hex(6);folder=ROOT/'outputs/workspace_backups'/identifier;folder.mkdir(parents=True)
        db=self.db();target=sqlite3.connect(folder/'knowledge.sqlite')
        try:
            docs,nodes,active,fingerprint=self.h.collection(db);db.db.backup(target)
            files={str(ROOT/d['path']) for d in docs}
            for d in docs:files.update(d.get('source_files',{}))
            registered=[json.loads(row[0]) for row in db.db.execute('SELECT metadata FROM hierarchy_documents')]
            for d in registered:
                files.add(str(ROOT/d['path']));files.update(d.get('source_files',{}))
            if any(d.get('graph_index_signature') for d in registered):
                from .graph_bridge import index as graph_index
                files.update(graph_index()['files'])
            files|={str(Path(n['image_path'])) for n in nodes if n.get('image_path')}
            from urllib.parse import unquote
            files|={str(ROOT/unquote(n['source_url'].lstrip('/').split('#')[0])) for n in nodes if n.get('source_url')}
            for row in db.db.execute('SELECT payload FROM workspace_revisions'):
                files.update(json.loads(row[0])['files'])
            manifest=dict(id=identifier,fingerprint=fingerprint,active=active,files={Path(p).relative_to(ROOT).as_posix():digest(Path(p).read_bytes()) for p in files},
                           tables={t:db.db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ['hierarchy_documents','hierarchy_nodes','workspace_revisions','workspace_graph_snapshots','workspace_dependency_manifests','workspace_processing_artifacts','members','workspace_quality_votes','workspace_quality_events','workspace_quality_receipts','workspace_quality_meta']})
        finally:target.close();db.close()
        write(folder/'manifest.json',manifest)
        with ZipFile(folder/'backup.zip','w',ZIP_DEFLATED) as z:
            z.write(folder/'knowledge.sqlite','knowledge.sqlite');z.write(folder/'manifest.json','manifest.json')
            for relative in manifest['files']:z.write(ROOT/relative,'files/'+relative)
        db=self.db()
        try:db.db.execute('INSERT INTO workspace_backups VALUES(?,?,?,?)',(identifier,str(folder/'backup.zip'),json.dumps(manifest,ensure_ascii=False),now()));self.audit(db,role,'backup',dict(id=identifier));db.db.commit()
        finally:db.close()
        return dict(id=identifier,url=url(folder/'backup.zip'),files=len(files),fingerprint=fingerprint)

    def restore_check(self,identifier,role):
        db=self.db()
        try:row=db.db.execute('SELECT * FROM workspace_backups WHERE id=?',(identifier,)).fetchone()
        finally:db.close()
        if not row:raise ValueError('备份不存在')
        folder=ROOT/'outputs/workspace_restore'/('check-'+secrets.token_hex(5));folder.mkdir(parents=True)
        restored_files={}
        with ZipFile(row['path']) as z:
            for entry in z.infolist():
                target=(folder/entry.filename).resolve()
                if not target.is_relative_to(folder.resolve()):raise ValueError('备份路径不安全')
                if entry.filename.startswith('files/'):
                    target=folder/'objects'/(digest(entry.filename)[:24]+Path(entry.filename).suffix)
                    restored_files[entry.filename[6:].replace('\\','/')]=str(target)
                target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(entry) as source,target.open('wb') as output:
                    import shutil
                    shutil.copyfileobj(source,output)
        manifest=read(folder/'manifest.json');copy=sqlite3.connect(folder/'knowledge.sqlite')
        try:
            integrity=copy.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            rows=all(copy.execute('SELECT count(*) FROM '+table).fetchone()[0]==count for table,count in manifest['tables'].items())
        finally:copy.close()
        files=all(relative.replace('\\','/') in restored_files and digest(Path(restored_files[relative.replace('\\','/')]).read_bytes())==signature for relative,signature in manifest['files'].items())
        write(folder/'source_path_mapping.json',restored_files)
        result=dict(id=identifier,database_integrity=integrity,row_counts=rows,source_hashes=files,passed=integrity and rows and files,
                    notice='恢复到隔离目录并校验数据库与原文文件；未覆盖当前知识库。')
        write(folder/'verification.json',result);return result

    def action(self,action,fields,role='reader'):
        if role not in ROLES:raise ValueError('未知演示角色')
        if action in ('state','document','draft'):
            if action=='state':return self.state(role)
            result=self.document(fields['document_id']) if action=='document' else self.draft(fields['id'])
            metadata=result['document'] if action=='document' else result['payload']['metadata']
            if role not in metadata.get('allowed_roles',list(ROLES)):raise PermissionError('当前演示角色没有该资料的访问范围')
            return result
        if action=='query':return self.query(dict(fields,role=role))
        if action=='answer':return self.answer(dict(fields,role=role))
        if action in ('quality_vote','quality_retract'):
            return quality.change(self,fields,role,retract=action=='quality_retract')
        if action=='recheck':return self.recheck(fields['id'],role)
        if action=='graph_catalog':
            from .graph_bridge import overview,feedback_links
            from . import graph_changes
            if fields.get('document_id'):return graph_changes.report(self,fields['document_id'],role)
            docs,nodes,_,fingerprint=self.collection()
            result=overview(docs,nodes,role)
            permitted={d['id'] for d in docs if role in d.get('allowed_roles',list(ROLES))}
            result['feedback_links']=feedback_links([d for d in docs if d['id'] in permitted],[n for n in nodes if n['document_id'] in permitted])
            result['fingerprint']=fingerprint
            result['graph_documents']=graph_changes.catalog(docs,role)
            return result
        if action not in ROLES[role]:raise PermissionError('当前演示角色没有执行该操作的权限')
        if action in ('discard_draft','restore_draft'):
            return self.change_draft_state(fields['id'],fields.get('binding'),role,restore=action=='restore_draft')
        if action=='feedback_issue':
            question=fields.get('question','').strip();problem=fields.get('problem','').strip()
            if len(question)<2 or len(problem)<5:raise ValueError('请先填写原问题及具体问题说明')
            identifier='I-'+secrets.token_hex(6);db=self.db()
            try:db.db.execute('INSERT INTO workspace_issues VALUES(?,?,?,?,?)',(identifier,question,problem,'NEEDS_EVIDENCE',now()));self.audit(db,role,'record_issue',dict(id=identifier));db.db.commit()
            finally:db.close()
            return dict(id=identifier,notice='已记录问题，等待补充纠正依据；尚未进入知识库检索。')
        if action in ('stage','feedback','graph_prepare'):return self.enqueue(action,fields,role)
        if action=='publish':return self.publish(fields['id'],fields['binding'],fields.get('reviewed'),fields.get('quality_reviewed'),role)
        if action=='resolve':return self.resolve(fields['id'],fields.get('resolutions',{}),role)
        if action=='backup':return self.backup(role)
        if action=='restore_check':return self.restore_check(fields['id'],role)
        if action=='rollback':
            old=self.draft(fields['id']);p=old['payload']
            if old['state']!='PUBLISHED':raise ValueError('请选择已发布历史版本')
            return self.enqueue('stage',dict(mode='history',history_id=old['id'],document_id=old['document_id'],
                title=p['metadata']['title'],device=p['metadata']['device'],category=p['metadata']['category'],jurisdiction=p['metadata']['jurisdiction']),role)
        if action=='revoke':
            db=self.db()
            try:
                row=db.db.execute('SELECT metadata FROM hierarchy_documents WHERE id=?',(fields['document_id'],)).fetchone()
                if row:metadata=json.loads(row[0])
                else:
                    docs,nodes,_,_=self.h.collection(db);metadata=next((d for d in docs if d['id']==fields['document_id']),None)
                    if not metadata:raise ValueError('资料不存在')
                    metadata=dict(metadata,managed_by='workspace')
                    db.db.execute('INSERT INTO hierarchy_documents VALUES(?,?,?)',(metadata['id'],metadata['revision'],json.dumps(metadata,ensure_ascii=False)))
                    for n in nodes:
                        if n['document_id']==metadata['id']:db.db.execute('INSERT OR REPLACE INTO hierarchy_nodes VALUES(?,?,?)',(n['id'],metadata['id'],json.dumps(n,ensure_ascii=False)))
                metadata['status']='REVOKED';metadata['revoked_at']=now()
                db.db.execute('UPDATE hierarchy_documents SET metadata=? WHERE id=?',(json.dumps(metadata,ensure_ascii=False),fields['document_id']));self.audit(db,role,'revoke',dict(document=fields['document_id']));db.db.commit()
            finally:db.close()
            return dict(revoked=True)
        if action=='reactivate':
            db=self.db()
            try:
                row=db.db.execute('SELECT metadata FROM hierarchy_documents WHERE id=?',(fields['document_id'],)).fetchone()
                if not row:raise ValueError('资料不存在')
                metadata=json.loads(row[0])
                if metadata.get('status')!='REVOKED':raise ValueError('该资料未被撤销')
                if digest((ROOT/metadata['path']).read_bytes())!=metadata['sha256']:raise ValueError('来源文件发生变化，请重新接入')
                metadata.update(status='ACTIVE',revision=metadata['revision']+1,edition='W'+str(metadata['revision']+1))
                db.db.execute('UPDATE hierarchy_documents SET revision=?,metadata=? WHERE id=?',(metadata['revision'],json.dumps(metadata,ensure_ascii=False),metadata['id']));self.audit(db,role,'reactivate',dict(document=metadata['id']));db.db.commit()
            finally:db.close()
            return dict(reactivated=True)
        raise ValueError('未知工作区操作')
