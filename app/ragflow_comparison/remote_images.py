"""Published-source image index: cloud encoding adapter, RAGFlow storage/search."""
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request
from dynamic_kb_demo.core import digest,now
from dynamic_kb_demo.workbench import ROOT
from .client import Client,RagflowError,PRIVATE
from .image_probe import ImageEmbeddings,write
from .image_service import OUTPUT,MODEL,RUNTIME


class ScopedImageClient(Client):
    def __init__(self,settings,scope,transport=None):super().__init__(settings,transport);self.source_scope=scope
    @property
    def scope(self):return self.source_scope


class RemoteImages:
    def __init__(self,index):self.index=index
    def runtime(self):
        if not RUNTIME.exists():raise RagflowError('图片模型尚未初始化，请运行完整演示启动程序')
        value=json.loads(RUNTIME.read_text(encoding='utf-8'))
        if not value.get('model_id'):raise RagflowError('图片模型尚未注册，请运行完整演示启动程序')
        return value
    def client(self):
        text=self.index.client_factory();runtime=self.runtime()
        if runtime.get('base_url')!=text.settings.get('base_url'):raise RagflowError('图片模型与当前 RAGFlow 服务不一致，请重新初始化图片服务')
        return ScopedImageClient(dict(text.settings,embedding_model=runtime['model_id'],rerank_id=''),text.scope,text.transport)
    def bridge(self,path,body=None):
        runtime=self.runtime();request=urllib.request.Request('http://127.0.0.1:8774'+path,data=json.dumps(body).encode() if body is not None else None,
            headers={'Content-Type':'application/json','Authorization':'Bearer '+runtime['bridge_key']})
        try:
            with urllib.request.urlopen(request,timeout=120) as response:return json.load(response)
        except urllib.error.HTTPError as error:
            raise RagflowError('图片编码未完成，请检查图片模型权限、额度及本次调用上限；未切换为 CLIP') from None
        except (urllib.error.URLError,OSError):raise RagflowError('图片适配服务未连接，请运行“README 中的图片适配服务”；未切换为 CLIP') from None
    def source(self,node,model_id):
        path=(ROOT/urllib.parse.unquote(node['image_url'].lstrip('/').split('#')[0])).resolve()
        if not path.is_relative_to(ROOT):raise ValueError('图片来源超出工程目录')
        signature=hashlib.sha256(path.read_bytes()).hexdigest()
        return dict(path=path,reference='rfimage_'+signature,signature=digest(['ragflow-image-v1',model_id,1024,signature]),node=node)
    def state(self,documents,nodes):
        text=self.index.client_factory();db=self.index.db()
        try:
            try:model_id=self.runtime()['model_id']
            except (RagflowError,ValueError):model_id=None
            states={}
            for document in documents:
                images=[n for n in nodes if n['document_id']==document['id'] and n.get('image_url')]
                removed=db.db.execute('SELECT state FROM ragflow_removals WHERE scope=? AND document_id=?',(text.scope,document['id'])).fetchone()
                ready=0
                if model_id and not removed:
                    for node in images:
                        signature=self.source(node,model_id)['signature']
                        row=db.db.execute("SELECT remote_chunk FROM ragflow_items WHERE scope=? AND kind='image' AND signature=?",(text.scope,signature)).fetchone()
                        ready+=bool(row and row[0])
                states[document['id']]=dict(total=len(images),ready=ready,pending=len(images)-ready,removed=bool(removed))
            return states
        finally:db.close()
    def dataset(self,db,client):
        row=db.db.execute('SELECT * FROM ragflow_image_datasets WHERE scope=?',(client.scope,)).fetchone()
        if row and row['model_id']!=client.settings['embedding_model']:raise RagflowError('图片模型已变化，需要建立新的图片索引后查询')
        if row:return row['dataset_id']
        identifier=client.dataset('码头对比-'+client.scope[:8]+'-图片向量索引')
        db.db.execute('INSERT INTO ragflow_image_datasets VALUES(?,?,?,?)',(client.scope,identifier,client.settings['embedding_model'],now()));db.db.commit();return identifier

    def search(self,documents,nodes,fields,options):
        with self.index.lock:
            client=self.client();db=self.index.db()
            try:
                excluded={r['document_id'] for r in db.db.execute('SELECT document_id FROM ragflow_removals WHERE scope=?',(client.scope,))}
                selected=[n for n in nodes if n.get('image_url') and n['document_id'] not in excluded]
                if len(selected)>250:raise ValueError('本次范围图片过多，请选择一份资料后查询')
                sources=[self.source(n,client.settings['embedding_model']) for n in selected]
                if not sources:return dict(hits=[],candidates=0,images=0,notice='当前范围没有可检索的已发布图片，或资料已从 RAGFlow 移除。',synced_documents=[],calls=0)
                encoder=ImageEmbeddings(False,output=OUTPUT)
                references=[]
                for source in sources:
                    references.append(encoder.add_asset(source['path'],source['node'].get('location','知识库图片')))
                query_path=Path(fields['_query_image_path']);query_ref=encoder.add_asset(query_path,'本次查询图片')
                references.append(query_ref);references=list(dict.fromkeys(references))
                missing=[]
                for reference in references:
                    try:encoder.image(reference)
                    except ValueError as error:
                        if 'not enabled' not in str(error):raise
                        missing.append(reference)
                if missing and fields.get('allow_image_api') is not True:raise PermissionError(f'本次有 {len(missing)} 张图片需要首次编码，请勾选“允许本次图片编码”，或切换备选 CLIP 本地检索')
                if len(missing)>12:raise ValueError('本次首次编码图片超过 12 张，请缩小资料范围，分批查询')
                self.bridge('/control/grant',dict(references=references,max_requests=len(missing) if fields.get('allow_image_api') is True else 0))
                before=len(self.bridge('/probe/state')['calls'])
                dataset=self.dataset(db,client);bindings={};synced=set()
                for source in sources:
                    image,_=self.index.item(db,client,dataset,'image',source['signature'],source['reference'],filename=source['reference']+source['path'].suffix,
                        raw=source['path'].read_bytes(),image=str(source['path']),owner=source['node']['document_id'])
                    bindings.setdefault(image['remote_chunk'],[]).append((source,image));synced.add(source['node']['document_id'])
                whitelist=list(dict.fromkeys(image['remote_document'] for entries in bindings.values() for _,image in entries))
                result=client.request('POST','/retrieval',dict(question=query_ref,dataset_ids=[dataset],document_ids=whitelist,page=1,page_size=100,rerank_candidates_count=100,
                    similarity_threshold=0,keywords_similarity_weight=0,highlight=False))
                hits=[]
                for hit in result.get('chunks',[]):
                    cid=str(hit.get('id',hit.get('chunk_id','')))
                    for source,image in bindings.get(cid,[]):
                        if str(hit.get('document_id',hit.get('doc_id','')))!=image['remote_document']:continue
                        if str(hit.get('content',hit.get('content_with_weight',''))).strip()!=source['reference']:continue
                        score=float(hit.get('vector_similarity',hit.get('similarity',0)))
                        if not __import__('math').isfinite(score):raise RagflowError('图片检索返回无效分数')
                        hits.append(dict(node=source['node'],score=score,remote_chunk=cid,remote_document=image['remote_document']))
                hits.sort(key=lambda h:(-h['score'],h['node']['id']))
                return dict(hits=hits,candidates=len(hits),images=len(sources),synced_documents=sorted(synced),calls=len(self.bridge('/probe/state')['calls'])-before,
                    notice='qwen3-vl-embedding 编码；RAGFlow/Infinity 保存和检索图片向量；使用图片引用适配，分数不是正确概率。')
            finally:db.close()


def retrieve_result(hierarchy,db,documents,nodes,fields,options,active,fingerprint,excluded,notes,started,save=True):
    from dynamic_kb_demo import knowledge_quality as quality
    question=fields['question'];by_doc={d['id']:d for d in documents};threshold=options['image_threshold']
    blank=bool(fields.get('_image_without_content'))
    remote=hierarchy.remote.images.search(documents,nodes,fields,options) if not blank else dict(hits=[],candidates=0,images=0,synced_documents=[],calls=0,notice='空白图片未进行检索或模型调用')
    candidates=[]
    for hit in remote['hits']:
        node=hit['node'];d=by_doc[node['document_id']]
        candidates.append(dict(node,title=d['title'],jurisdiction=d['jurisdiction'],version=d['edition'],source_ids=[node['id']],source_object_id=node['id'],
            origins=['RAGFlow 图片向量召回'],relevance=hit['score'],final_score=hit['score'],visual_similarity=hit['score'],feedback_applied=False,
            text=node['text'] or '图片对象；请结合原图、图注和相邻原文核对。',ragflow_chunk_id=hit['remote_chunk']))
    effective,quality_feedback=quality.apply(db,[n for n in candidates if n['relevance']>=threshold],nodes,documents,fields,options)
    lookup={n['id']:n for n in nodes};evidence=[]
    for item in effective[:6]:
        related=[lookup[k] for k in item.get('related_ids',[]) if k in lookup]
        if not related:related=[n for n in nodes if n['document_id']==item['document_id'] and n['page']==item['page'] and n['kind']!='image'][:2]
        evidence.append(dict(item,evidence_id='E'+str(len(evidence)+1),context=[dict(n,version=by_doc[n['document_id']]['edition']) for n in related]))
    result=dict(question=question,active=active,fingerprint=fingerprint,options=options,mode='千问图片模型 + RAGFlow/Infinity 图片向量检索；未调用回答模型',
        ranker_note=remote['notice'],visual_candidates=[dict(id=n['id'],similarity=n['relevance']) for n in candidates],query_terms=[],
        scope=dict(documents=len(documents),document_ids=sorted(by_doc),objects=len(nodes),retrieval_records=remote['images'],excluded=excluded),
        missing_identifiers=[],identifier_notice='',document_ranking=[],feedback_checks=notes,local_ids=[e['id'] for e in evidence],global_ids=[],
        candidates=candidates,evidence=evidence,status='EVIDENCE_FOUND' if evidence else 'INSUFFICIENT_EVIDENCE',
        context_budget=dict(unit='characters',limit=18000,used=sum(len(e['text']) for e in evidence),note='图片关联原文预览'),
        source_notice='图片相似不等于缺陷诊断；仅查询当前有效版本与可访问资料。',elapsed_ms=round((time.perf_counter()-started)*1000,2),created_at=now(),
        quality_feedback=quality_feedback,quality_revision=quality_feedback['revision'],
        image_retrieval=dict(backend='ragflow',model='qwen3-vl-embedding',threshold=threshold,images=remote['images'],returned=len(evidence),filtered=len(candidates)-len(effective),new_model_calls=remote['calls'],notice=remote['notice']),
        ragflow=dict(backend='RAGFlow 图片索引',queried_documents=[dict(id=d['id'],title=d['title'],version=d['edition']) for d in documents if d['id'] in remote['synced_documents']],pending_documents=[],pending_document_details=[],warnings=[],notice=remote['notice']))
    if save:
        quality.receipt(db,result,nodes,documents,fields)
        db.db.execute('INSERT INTO hierarchy_runs(created,result) VALUES(?,?)',(now(),json.dumps(result,ensure_ascii=False)));db.db.commit()
    return result
