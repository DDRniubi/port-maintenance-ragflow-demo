"""Immutable, source-bound RAGFlow document/content indexes with local release gates."""
import base64
import io
import json
from pathlib import Path
import secrets
import threading
from PIL import Image
from .client import Client, RagflowError, public
from dynamic_kb_demo.core import digest, now, norm
from dynamic_kb_demo.materials import chunks
from dynamic_kb_demo.workbench import ROOT

class RemoteIndex:
    def __init__(self,workbench,client_factory=Client):
        self.w=workbench;self.client_factory=client_factory;self.lock=threading.RLock()
        self._images=None
    @property
    def images(self):
        if self._images is None:
            from .remote_images import RemoteImages
            self._images=RemoteImages(self)
        return self._images
    @staticmethod
    def ensure(db):
        db.db.executescript('''
        CREATE TABLE IF NOT EXISTS ragflow_datasets(scope TEXT PRIMARY KEY,overview_id TEXT,content_id TEXT,archive_id TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS ragflow_items(scope TEXT,kind TEXT,signature TEXT,dataset_id TEXT,remote_document TEXT,remote_chunk TEXT,payload TEXT,created TEXT,PRIMARY KEY(scope,kind,signature));
        CREATE TABLE IF NOT EXISTS ragflow_manifests(scope TEXT,document_id TEXT,signature TEXT,payload TEXT,created TEXT,PRIMARY KEY(scope,document_id,signature));
        CREATE TABLE IF NOT EXISTS ragflow_item_owners(scope TEXT,kind TEXT,signature TEXT,document_id TEXT,PRIMARY KEY(scope,kind,signature,document_id));
        CREATE TABLE IF NOT EXISTS ragflow_removals(scope TEXT,document_id TEXT,state TEXT,payload TEXT,created TEXT,PRIMARY KEY(scope,document_id));
        CREATE TABLE IF NOT EXISTS ragflow_image_datasets(scope TEXT PRIMARY KEY,dataset_id TEXT,model_id TEXT,created TEXT);
        ''');db.db.commit()
    def db(self):
        db=self.w.store();self.ensure(db);return db
    @staticmethod
    def records(metadata,nodes):
        maintenance=metadata.get('_maintenance')
        records=maintenance['records'] if maintenance else chunks(nodes,metadata.get('processing_settings',{}).get('chunk_chars',1400))[0]
        lookup={n['id']:n for n in nodes};result=[]
        for r in records:
            parent=lookup[r['source_ids'][0]]
            choices=[r.get('retrieval_text',''),r['text']+' '+' '.join(lookup[k]['text'] for k in r['source_ids'][1:] if k in lookup)]
            content=next((value.strip() for value in choices if isinstance(value,str) and value.strip()),'')
            if not content:content=('图片对象；' if parent['kind']=='image' else '资料对象；')+metadata['title']+'；'+parent.get('location','原文位置')
            image=Path(parent['image_path']) if parent.get('image_path') else None
            signature=digest(dict(document_id=metadata['id'],source_ids=r['source_ids'],content=content,image_hash=digest(image.read_bytes()) if image else None))
            result.append(dict(id=r['id'],signature=signature,content=content,source_ids=r['source_ids'],location=parent.get('location','原文位置'),image=str(image) if image else None))
        return result
    @staticmethod
    def signature(metadata,records):
        return digest([metadata['id'],metadata['revision'],metadata['title'],metadata.get('topics'),metadata['sha256'],[r['signature'] for r in records]])
    def datasets(self,db,client):
        row=db.db.execute('SELECT * FROM ragflow_datasets WHERE scope=?',(client.scope,)).fetchone()
        if row:value=dict(row)
        else:
            value=dict(scope=client.scope,overview_id=None,content_id=None,archive_id=None,created=now())
            db.db.execute('INSERT INTO ragflow_datasets VALUES(?,?,?,?,?)',tuple(value.values()));db.db.commit()
        prefix='码头对比-'+client.scope[:8]
        for column,suffix in [('overview_id','文档级索引'),('content_id','内容级索引'),('archive_id','原文件留存')]:
            if not value[column]:
                value[column]=client.dataset(prefix+'-'+suffix)
                db.db.execute('UPDATE ragflow_datasets SET '+column+'=? WHERE scope=?',(value[column],client.scope));db.db.commit()
        return value
    def item(self,db,client,dataset,kind,signature,content,filename=None,raw=None,image=None,checkpoint=None,owner=None):
        if kind!='archive' and (not isinstance(content,str) or not content.strip()):raise ValueError('RAGFlow 片段正文为空；尚未上传该片段，请检查图片的原文位置说明')
        if checkpoint:checkpoint()
        for pending in db.db.execute("SELECT payload FROM ragflow_removals WHERE scope=? AND state!='REMOVED'",(client.scope,)):
            if any(i['kind']==kind and i['signature']==signature and not i['shared'] for i in json.loads(pending[0])['items']):
                raise RagflowError('相关远程条目仍有未完成的移除，请先重试清理再同步')
        if owner:
            db.db.execute('INSERT OR IGNORE INTO ragflow_item_owners VALUES(?,?,?,?)',(client.scope,kind,signature,owner));db.db.commit()
        row=db.db.execute('SELECT * FROM ragflow_items WHERE scope=? AND kind=? AND signature=?',(client.scope,kind,signature)).fetchone()
        if row and (kind=='archive' or row['remote_chunk']):return dict(row),True
        if row:remote=row['remote_document'];value=json.loads(row['payload'])
        else:
            remote=client.upload(dataset,filename or (kind+'-'+signature[:20]+'.txt'),raw if raw is not None else content.encode('utf-8'))
            value=dict(content=content,kind=kind)
            db.db.execute('INSERT INTO ragflow_items VALUES(?,?,?,?,?,?,?,?)',(client.scope,kind,signature,dataset,remote,'',json.dumps(value,ensure_ascii=False),now()));db.db.commit()
        if checkpoint:checkpoint()
        image_data=None
        if image:
            raw_image=Path(image).read_bytes()
            if kind=='image':
                with Image.open(io.BytesIO(raw_image)) as picture:
                    preview=picture.convert('RGB');preview.thumbnail((1280,1280));buffer=io.BytesIO();preview.save(buffer,format='JPEG',quality=85);raw_image=buffer.getvalue()
                if len(raw_image)>650_000:raise ValueError('图片预览过大，请缩小图片后重试')
            image_data=base64.b64encode(raw_image).decode()
        chunk=client.add(dataset,remote,content,image_data) if kind!='archive' else ''
        db.db.execute('UPDATE ragflow_items SET remote_chunk=? WHERE scope=? AND kind=? AND signature=?',(chunk,client.scope,kind,signature));db.db.commit()
        if checkpoint:checkpoint()
        return dict(dataset_id=dataset,remote_document=remote,remote_chunk=chunk,payload=json.dumps(value,ensure_ascii=False)),False
    def sync_document(self,metadata,nodes,progress=None,checkpoint=None):
        if checkpoint:checkpoint()
        with self.lock:
            if checkpoint:checkpoint()
            client=self.client_factory();db=self.db()
            try:
                removal=db.db.execute('SELECT state FROM ragflow_removals WHERE scope=? AND document_id=?',(client.scope,metadata['id'])).fetchone()
                if removal and removal[0]!='REMOVED':raise RagflowError('此资料尚有未完成的移除，请先重试“从 RAGFlow 移除”，完成后可重新同步')
                records=self.records(metadata,nodes);signature=self.signature(metadata,records)
                row=db.db.execute('SELECT payload FROM ragflow_manifests WHERE scope=? AND document_id=? AND signature=?',(client.scope,metadata['id'],signature)).fetchone()
                if row:return dict(json.loads(row[0]),reused_manifest=True)
                datasets=self.datasets(db,client)
                overview=metadata['title']+' '+metadata.get('topics','')
                doc_signature=digest([metadata['id'],overview])
                doc,reused=self.item(db,client,datasets['overview_id'],'overview',doc_signature,overview,checkpoint=checkpoint,owner=metadata['id'])
                reused_count=int(reused);created_count=int(not reused);entries=[]
                for i,record in enumerate(records):
                    if progress:progress(i,len(records),'同步内容片段')
                    try:item,reused=self.item(db,client,datasets['content_id'],'content',record['signature'],record['content'],image=record['image'],checkpoint=checkpoint,owner=metadata['id'])
                    except RagflowError as error:raise RagflowError('RAGFlow 片段同步失败（'+record['location']+'）：'+str(error)) from error
                    reused_count+=int(reused);created_count+=int(not reused)
                    entries.append(dict(record_id=record['id'],source_ids=record['source_ids'],content=record['content'],signature=record['signature'],
                        remote_document=item['remote_document'],remote_chunk=item['remote_chunk']))
                source=ROOT/metadata['path']
                archive,_=self.item(db,client,datasets['archive_id'],'archive',metadata['sha256'],'',filename='source-'+metadata['sha256'][:20]+source.suffix,raw=source.read_bytes(),checkpoint=checkpoint,owner=metadata['id'])
                payload=dict(document_id=metadata['id'],revision=metadata['revision'],title=metadata['title'],signature=signature,
                    datasets=datasets,overview=dict(remote_document=doc['remote_document'],remote_chunk=doc['remote_chunk'],content=overview),records=entries,
                    archive_document=archive['remote_document'],created_chunks=created_count,reused_chunks=reused_count,
                    ingestion='source_bound_chunks',notice='原有业务解析/OCR保留；RAGFlow生成文本嵌入、关键词索引并检索。原文件另行留存，未声称此模式运行了DeepDoc。')
                if checkpoint:checkpoint()
                db.db.execute('INSERT OR REPLACE INTO ragflow_manifests VALUES(?,?,?,?,?)',(client.scope,metadata['id'],signature,json.dumps(payload,ensure_ascii=False),now()))
                db.db.execute('DELETE FROM ragflow_removals WHERE scope=? AND document_id=?',(client.scope,metadata['id']));db.db.commit()
                return payload
            finally:db.close()
    def state(self,documents,nodes):
        client=self.client_factory();db=self.db()
        try:
            results=[]
            for d in documents:
                records=self.records(d,[n for n in nodes if n['document_id']==d['id']]);signature=self.signature(d,records)
                row=db.db.execute('SELECT payload FROM ragflow_manifests WHERE scope=? AND document_id=? AND signature=?',(client.scope,d['id'],signature)).fetchone()
                removal=db.db.execute('SELECT state FROM ragflow_removals WHERE scope=? AND document_id=?',(client.scope,d['id'])).fetchone()
                linked=db.db.execute('SELECT 1 FROM ragflow_manifests WHERE scope=? AND document_id=? UNION SELECT 1 FROM ragflow_item_owners WHERE scope=? AND document_id=? LIMIT 1',(client.scope,d['id'],client.scope,d['id'])).fetchone()
                results.append(dict(id=d['id'],title=d['title'],version=d['edition'],synced=bool(row) and not removal,chunks=len(records),
                    removal_state=removal[0] if removal else None,can_remove=bool(linked or removal and removal[0]!='REMOVED'),
                    remote=json.loads(row[0]) if row else None))
            image_states=self.images.state(documents,nodes)
            for item in results:item['image_index']=image_states.get(item['id'],dict(total=0,ready=0,pending=0))
            return dict(connection=public(client.settings),documents=results,synced=sum(x['synced'] for x in results),total=len(results),
                native_parse=False,mode='受控分片同步；文本嵌入与召回使用 RAGFlow，图谱、CLIP 和审核反馈为保留的业务扩展。')
        finally:db.close()
    def search(self,documents,nodes,fields,options):
        client=self.client_factory()
        if not public(client.settings)['configured']:raise RagflowError('RAGFlow 未连接。请打开“连接与同步”，配置服务地址和API Key；不会退回原Demo检索。')
        db=self.db();manifests={};pending=[]
        try:
            for d in documents:
                records=self.records(d,[n for n in nodes if n['document_id']==d['id']]);signature=self.signature(d,records)
                row=db.db.execute('SELECT payload FROM ragflow_manifests WHERE scope=? AND document_id=? AND signature=?',(client.scope,d['id'],signature)).fetchone()
                removed=db.db.execute('SELECT 1 FROM ragflow_removals WHERE scope=? AND document_id=?',(client.scope,d['id'])).fetchone()
                if row and not removed:manifests[d['id']]=json.loads(row[0])
                else:pending.append(d['id'])
        finally:db.close()
        if not documents:
            return dict(document_scores={},record_scores={},pending_documents=[],selected_documents=[],warnings=[],scope=client.scope[:12],backend='RAGFlow通道本次未参与：所选范围只有图谱资料',datasets={},notice='本次仅使用已明确选择的领域图谱扩展，没有发送RAGFlow普通检索请求。')
        if not manifests:raise RagflowError('所选资料尚未同步到RAGFlow。请在“连接与同步”勾选资料并同步，完成后重新查询。')
        question=fields['question']+('\n'+fields.get('image_ocr','')[:800] if fields.get('_query_image_path') else '')
        datasets=next(iter(manifests.values()))['datasets'];warnings=[]
        def valid_hits(hits,bindings):
            output=[]
            for hit in hits:
                cid=str(hit.get('id',hit.get('chunk_id','')));entry=bindings.get(cid)
                if not entry:continue
                remote_doc=str(hit.get('document_id',hit.get('doc_id','')))
                if remote_doc!=entry['remote_document']:continue
                content=hit.get('content',hit.get('content_with_weight',''))
                if norm(str(content))!=norm(entry['content']):
                    warnings.append('RAGFlow片段内容与审核版本不一致，已排除 '+cid);continue
                output.append((entry,hit))
            return output
        doc_bindings={m['overview']['remote_chunk']:dict(m['overview'],id=k) for k,m in manifests.items()}
        overview_hits=client.retrieval(datasets['overview_id'],[m['overview']['remote_document'] for m in manifests.values()],question,options['threshold'])
        scores={e['id']:h for e,h in valid_hits(overview_hits,doc_bindings)}
        by_doc={d['id']:d for d in documents}
        ranked=sorted(scores,key=lambda k:-float(scores[k].get('similarity',0))*(1+options['lambda_document'] if by_doc[k].get('boost') else 1))
        selected=set(ranked[:options['kd']]);selected.update(k for k in ranked if by_doc[k]['category']=='feedback' and len([x for x in selected if by_doc[x]['category']=='feedback'])<options['kf'])
        content_bindings={r['remote_chunk']:dict(r,document_id=k) for k,m in manifests.items() for r in m['records']}
        local_ids=[r['remote_document'] for k,m in manifests.items() if k in selected for r in m['records']]
        all_ids=[r['remote_document'] for m in manifests.values() for r in m['records']]
        content_hits=client.retrieval(datasets['content_id'],local_ids,question,options['threshold'])
        if options['global_limit']:content_hits+=client.retrieval(datasets['content_id'],all_ids,question,options['threshold'])
        records={e['record_id']:h for e,h in valid_hits(content_hits,content_bindings)}
        details=[dict(id=d['id'],title=d['title'],version=d['edition']) for d in documents]
        return dict(document_scores=scores,record_scores=records,pending_documents=pending,selected_documents=sorted(selected),
            queried_documents=[d for d in details if d['id'] in manifests],
            pending_document_details=[d for d in details if d['id'] in pending],
            warnings=warnings,scope=client.scope[:12],backend='RAGFlow REST API',datasets={k:v for k,v in datasets.items() if k.endswith('_id')},
            notice='RAGFlow实际召回；未同步资料不参与RAGFlow通道。图谱/CLIP通道为业务扩展。')
    @staticmethod
    def rank(records,result):
        output=[]
        for record in records:
            hit=result['document_scores'].get(record['id']) or result['record_scores'].get(record['id'])
            if hit is None:continue
            score=float(hit.get('similarity',0))
            if not __import__('math').isfinite(score):raise RagflowError('RAGFlow返回了无效排序分数')
            output.append(dict(record,bm25=float(hit.get('term_similarity',0)),coverage=0,relevance=score,rrf=score,
                ragflow_chunk_id=hit.get('id',hit.get('chunk_id')),retrieval_backend='RAGFlow'))
        return sorted(output,key=lambda n:(-n['relevance'],n['id']))
