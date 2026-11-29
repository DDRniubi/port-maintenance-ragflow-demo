"""Auditable multi-document retrieval on the original SQLite session; no hidden API calls.

The default ranker is an explicit local rule baseline, not a learned reranker or a
probability model. Public PDF objects and live original-RAG objects are ranked
together; feedback is never promoted past the relevance/scope gates.
"""
from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import unquote as urllib_unquote

from .core import digest, norm, now, read, source_valid
from .semantic import expanded
from .workbench import ROOT, url
from . import knowledge_quality as quality
from ragflow_comparison.index import RemoteIndex

DATA = ROOT / 'datasets/hierarchical_retrieval_v1'
LEXICON = {
    '起重机':'crane cranes derrick', '岸桥':'crane cranes terminal', '钢丝绳':'wire rope', '断丝':'broken wires',
    '检查':'inspection inspect examination', '检验':'examination inspection', '记录':'record records report reports',
    '保存':'kept retained maintained retention', '签名':'signed signature', '日期':'dated date',
    '认证':'certification certificated certificate', '证书':'certificate certificates', '月检':'monthly inspection',
    '年检':'annual annually examination', '四年':'quadrennial four years', '维护':'maintenance repair',
    '保养':'maintenance', '润滑':'lubrication lubricant lubricants', '腐蚀':'corrosion', '吊具':'spreader lifting accessory',
    '作用':'function functions',
    '载荷':'load loads rated', '合格':'competent qualified', '人员':'person persons', '频次':'frequency intervals',
    '多久':'months years retained kept', '危险':'danger defect', '损坏':'damage damaged', '电气':'electrical electric',
}
DEVICES = {'all','wire_rope','crane','lifting'}
CATEGORIES = {'all','manual','regulation','guide','feedback'}
DEVICES.add('all')
CATEGORIES.update({'report','procedure'})


def terms(text, expand=False):
    text = norm(text).lower()
    words = re.findall(r'[a-z]+(?:[_-][a-z0-9]+)*|\d+(?:\.\d+)?',text)
    for run in re.findall(r'[\u4e00-\u9fff]+',text):
        words += [run[i:i+2] for i in range(len(run)-1)]
    if expand:
        for word, translations in LEXICON.items():
            if word in text:words += translations.split()
    return [w[:-1] if len(w)>4 and w.endswith('s') else w for w in words]


def lexical_rank(question, records, text_key='text'):
    """Two genuine local channels: BM25 and term coverage, then RRF deduplication."""
    q = set(terms(question,True))
    if not records or not q:return []
    counts = {r['id']:Counter(r['_term_counts']) if '_term_counts' in r else Counter(terms(r.get('retrieval_text',r[text_key]))) for r in records}
    df = Counter()
    for c in counts.values():df.update(c.keys())
    average = sum(sum(c.values()) for c in counts.values())/len(records)
    scored=[]
    for r in records:
        c=counts[r['id']];length=sum(c.values());bm=0
        for t in q:
            if c[t]:bm+=math.log(1+(len(records)-df[t]+.5)/(df[t]+.5))*c[t]*2.5/(c[t]+1.5*(.25+.75*length/max(average,1)))
        coverage=len(q & c.keys())/len(q)
        if not bm:continue
        # Fixed, inspectable heuristic. Never represented as model confidence.
        relevance=.60*coverage+.40*bm/(bm+4)
        scored.append(dict(r,bm25=round(bm,6),coverage=round(coverage,6),relevance=round(relevance,6)))
    channels=[sorted(scored,key=lambda r:(-r['bm25'],r['id'])),sorted(scored,key=lambda r:(-r['coverage'],r['id']))]
    fused=Counter()
    for channel in channels:
        for i,r in enumerate(channel,1):fused[r['id']]+=.5/(60+i)
    for r in scored:r['rrf']=round(fused[r['id']],8)
    return sorted(scored,key=lambda r:(-r['rrf'],r['id']))


def feedback_gate(scope, question, device, references_valid=True, expected_revision=None):
    if not references_valid:return False,False,'引用原文已变更，旧反馈失效'
    named=scope.get('device')
    if named and named!='all' and device!='all' and named!=device:
        return False,False,'设备范围不匹配'
    if expected_revision and scope.get('target_revision') and expected_revision!=scope['target_revision']:
        return False,False,'指定适用版本不匹配'
    original=set(terms(scope.get('question',''),True));current=set(terms(question,True))
    overlap=len(original & current)/max(1,len(original))
    if overlap<.16:return False,False,'问题范围不相容'
    if scope.get('conflict'):return True,False,'反馈依据存在待核对冲突，不额外加权'
    if not named or named!='all' and device=='all':
        return True,False,'设备适用范围尚未明确，不额外加权'
    return True,True,'设备、问题与引用版本适用'


class Hierarchical:
    def __init__(self,workbench):self.w=workbench;self.remote=RemoteIndex(workbench)

    def ensure(self,db):
        self.remote.ensure(db)
        quality.ensure(db)
        from .graph_updates import ensure as ensure_graph
        ensure_graph(db)
        from .dependencies import ensure as ensure_dependencies
        ensure_dependencies(db)
        db.db.executescript('''
        CREATE TABLE IF NOT EXISTS hierarchy_documents(id TEXT PRIMARY KEY,revision INTEGER,metadata TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS hierarchy_nodes(id TEXT PRIMARY KEY,document_id TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS hierarchy_runs(id INTEGER PRIMARY KEY AUTOINCREMENT,created TEXT,result TEXT NOT NULL);
        ''')
        corpus=read(DATA/'corpus.json')
        for doc in corpus['documents']:
            row=db.db.execute('SELECT metadata FROM hierarchy_documents WHERE id=?',(doc['id'],)).fetchone()
            if row:
                registered=json.loads(row[0])
                if registered.get('managed_by')=='workspace':continue
                if registered['sha256']!=doc['sha256']:raise ValueError('登记资料发生变化，须显式重新接入：'+doc['id'])
                continue
            path=(ROOT/doc['path']).resolve()
            if not path.is_relative_to(ROOT) or digest(path.read_bytes())!=doc['sha256']:raise ValueError('来源文件指纹不匹配')
            metadata={k:v for k,v in doc.items() if k!='nodes'}
            db.db.execute('INSERT INTO hierarchy_documents VALUES(?,?,?)',(doc['id'],doc['revision'],json.dumps(metadata,ensure_ascii=False)))
            for n in doc['nodes']:
                db.db.execute('INSERT INTO hierarchy_nodes VALUES(?,?,?)',(n['id'],doc['id'],json.dumps(n,ensure_ascii=False)))
        db.db.commit()

    def collection(self,db):
        self.ensure(db)
        db.db.execute('BEGIN')
        registered=[json.loads(row[0]) for row in db.db.execute('SELECT metadata FROM hierarchy_documents ORDER BY id')]
        registered_ids={d['id'] for d in registered}
        documents=[d for d in registered if d.get('status','ACTIVE')!='REVOKED']
        nodes=[]
        by_doc={d['id']:d for d in documents}
        for d in documents:
            if digest((ROOT/d['path']).read_bytes())!=d['sha256']:raise ValueError('公开来源文件已变化，请先核对：'+d['id'])
            for filename,signature in d.get('source_files',{}).items():
                path=Path(filename).resolve()
                if not path.is_relative_to(ROOT) or digest(path.read_bytes())!=signature:raise ValueError('修订原文、图片或预览文件指纹发生变化：'+d['id'])
        for row in db.db.execute('SELECT document_id,payload FROM hierarchy_nodes ORDER BY id'):
            if row['document_id'] not in by_doc:continue
            n=json.loads(row['payload']);d=by_doc[row['document_id']]
            nodes.append(dict(n,document_id=d['id'],version=d['edition'],source_type=n.get('source_type',d.get('source_kind','public_source')),
                              source_url=n.get('source_url') or url(ROOT/d['path'],'#page='+str(n['page'])),image_url=n.get('image_url'),scope=d.get('feedback_scope')))
        active=db.state();v=db.version(active['version']);manual_id=v['doc_id']
        manual=dict(id=manual_id,title='USACE 钢丝绳手册 · 当前有效资料',publisher='美国陆军工程兵团 / 用户演示修订',
                    edition=active['version'],revision=active['generation'],device='wire_rope',category='manual',jurisdiction='US',
                    path=str(Path(v['pdf']).relative_to(ROOT)),sha256=digest(Path(v['pdf']).read_bytes()),
                    topics='钢丝绳 检查 断丝 润滑 记录 inspection wire rope broken wires lubrication reports',
                    scope_note='原公开手册与已确认演示修订；修订身份分别标注，原 PDF 保留。')
        if manual_id not in registered_ids:documents.append(manual)
        raw={n['node_id']:n for n in v['nodes']}
        blocked={row[0] for row in db.db.execute('SELECT node_id FROM revokes')}
        for n in v['nodes']:
            if n['node_id'] in blocked:continue
            retrieval_text,children=expanded(n,v['nodes'])
            if set(children)&blocked:continue
            feedback=n['source_type']=='user_feedback';doc_id=n.get('document_id',manual_id) if feedback else manual_id
            if doc_id in registered_ids:continue
            path=n.get('source_file') or v['pdf']
            if n.get('source_file_hash') and digest(Path(path).read_bytes())!=n['source_file_hash']:raise ValueError('原 RAG 来源文件指纹已变更')
            if feedback:
                documents.append(dict(manual,id=doc_id,title='补充反馈 '+doc_id,category='feedback',revision=n.get('document_revision',1),
                    topics=n['text'][:250],device=n.get('feedback_scope',{}).get('device','unspecified'),parent_document=manual_id,
                    references_valid=source_valid(n,raw) and not any(r['node_id'] in blocked for r in n.get('source_references',[])),feedback_scope=n.get('feedback_scope',{})))
            nodes.append(dict(id=n['node_id'],document_id=doc_id,text=n['text'],kind=n['kind'],page=n.get('related_source_page') or n['source_page'],
                              retrieval_text=retrieval_text,
                              bbox=n['bbox'],section=str(n['chapter']),source_hash=n['content_hash'],version=active['version'],
                              source_type=n['source_type'],source_url=url(path,'#page='+str(n['package_page']) if str(path).endswith('.pdf') else ''),
                              image_url=url(n['image_path']) if n.get('image_path') else None,scope=n.get('feedback_scope'),
                              references_valid=source_valid(n,raw),related_ids=children+([n['caption_node']] if n.get('caption_node') else [])+
                              [x['node_id'] for x in v['nodes'] if x.get('caption_node')==n['node_id']]))
        unified={n['id']:n for n in nodes}
        for d in documents:
            if d['category']=='feedback':
                references=d.get('references') or [r for n in nodes if n['document_id']==d['id'] for r in n.get('source_references',[])]
                d['references_valid']=d.get('references_valid',True) and all(r['node_id'] in unified and unified[r['node_id']]['source_hash']==r['content_hash'] for r in references)
        local_manifest=ROOT/'models/kb_local/manifest.json'
        from .graph_updates import load as load_graph
        from .dependencies import load as load_dependencies
        for d in documents:
            if d.get('graph_snapshot_id'):
                d['_graph_snapshot']=load_graph(db,d['graph_snapshot_id'])
            if d.get('maintenance_id'):
                d['_maintenance']=load_dependencies(db,d['maintenance_id'])
        fingerprint=digest(dict(active=active,recipe='workspace-structure-chunks-v2',models=digest(read(local_manifest)) if local_manifest.exists() else None,
                                documents=[(d['id'],d['revision'],d['sha256'],d.get('status','ACTIVE'),d.get('graph_snapshot_id'),d.get('maintenance_id')) for d in documents]))
        db.db.commit()
        return documents,nodes,active,fingerprint

    def catalog(self):
        db=self.w.store()
        try:
            docs,nodes,active,fingerprint=self.collection(db)
            counts=Counter(n['document_id'] for n in nodes)
            report=DATA/'evaluation_report.json'
            return dict(documents=[dict(d,objects=counts[d['id']],source_url=url(ROOT/d['path'])) for d in docs],active=active,fingerprint=fingerprint,
                api_allowed=self.w.allow,mode='local_bm25_coverage_rrf_rules',
                evaluation=read(report) if report.exists() else None,
                scenarios=read(DATA/'questions.json')['examples'])
        finally:db.close()

    @staticmethod
    def options(fields):
        device=fields.get('device','all');category=fields.get('category','all');jurisdiction=fields.get('jurisdiction','all')
        if device not in DEVICES or category not in CATEGORIES or jurisdiction not in {'all','US','UK','CN','DEMO'}:raise ValueError('不支持的筛选条件')
        ids=fields.get('document_ids',[])
        if not isinstance(ids,list) or len(ids)>30 or any(not isinstance(x,str) for x in ids):raise ValueError('资料筛选格式错误')
        edition=fields.get('edition','all')
        if not isinstance(edition,str) or len(edition)>100:raise ValueError('版本筛选格式错误')
        def bounded(name,default,maximum):
            value=float(fields.get(name,default))
            if not math.isfinite(value) or not 0<=value<=maximum:raise ValueError('参数超出范围：'+name)
            return value
        engine=fields.get('engine','rules')
        if engine not in ('rules','learned','graph_hybrid','graph_only'):raise ValueError('未知检索引擎')
        role=fields.get('role','reader')
        if role not in ('reader','editor','reviewer'):raise ValueError('未知演示角色')
        image_backend=fields.get('image_backend','ragflow')
        if image_backend not in ('ragflow','clip'):raise ValueError('未知图片检索通道')
        return dict(device=device,category=category,jurisdiction=jurisdiction,document_ids=ids,edition=edition,engine=engine,role=role,
            image_backend=image_backend,image_threshold=bounded('image_threshold',.65,1),
            threshold=bounded('threshold',.15,1),lambda_document=bounded('lambda_document',.2,2),lambda_content=bounded('lambda_content',.2,2),
            kd=max(1,min(5,int(fields.get('kd',2)))),kf=max(0,min(3,int(fields.get('kf',1)))),
            global_limit=max(0,min(15,int(fields.get('global_limit',6)))))

    def retrieve(self,fields,save=True):
        started=time.perf_counter();question=fields.get('question','')
        if not isinstance(question,str) or not 2<=len(question.strip())<=2000:raise ValueError('请输入 2–2000 字的问题')
        options=self.options(fields);db=self.w.store()
        try:
            docs,nodes,active,fingerprint=self.collection(db)
            corpus_text=' '.join(n['text'] for n in nodes)+' '+' '.join(d['id'] for d in docs)
            missing_identifiers=[code for code in re.findall(r'\b[A-Z]{2,}(?:[-_][A-Z0-9]+)+\b',question) if code not in corpus_text]
            search_blocked=bool(fields.get('_image_without_content'))
            allowed=[];excluded=[];notes=[]
            for d in docs:
                reason=None;feedback=d['category']=='feedback'
                if options['role'] not in d.get('allowed_roles',['reader','editor','reviewer']):reason='当前演示角色无资料访问范围'
                elif options['document_ids'] and d['id'] not in options['document_ids'] and d.get('parent_document') not in options['document_ids'] and not ({r.get('document_id') for r in d.get('references',[])}&set(options['document_ids'])):reason='未选入资料范围'
                elif options['edition']!='all' and options['edition']!=d['edition']:reason='资料版本不匹配'
                elif options['jurisdiction']!='all' and options['jurisdiction']!=d['jurisdiction']:reason='来源地域不匹配'
                elif options['category']!='all' and options['category']!=d['category'] and not feedback:reason='资料类型不匹配'
                elif not feedback and options['device']!='all' and d['device'] not in (options['device'],'all'):reason='设备范围不匹配'
                elif feedback and not d['feedback_scope'].get('device') and options['device']!='all':
                    parent=next((x for x in docs if x['id']==d.get('parent_document')),None)
                    if parent and parent['device']!=options['device']:reason='关联原文设备不在范围，旧反馈未登记独立适用设备'
                boost=False
                if feedback and not reason:
                    target_id=d.get('parent_document') or next((r.get('document_id') for r in d.get('references',[]) if r.get('document_id')),None)
                    target=next((x for x in docs if x['id']==target_id),None)
                    expected=target['edition'] if target else active['version']
                    ok,boost,note=feedback_gate(d['feedback_scope'],question,options['device'],d['references_valid'],expected)
                    if not ok and note=='问题范围不相容' and options['engine']=='learned':
                        from .local_models import LocalModels
                        pair=LocalModels().embeddings([d['feedback_scope'].get('question',''),question],'query')
                        similarity=float(pair[0]@pair[1])
                        if similarity>=.82:
                            ok=True;named=d['feedback_scope'].get('device');boost=bool(not d['feedback_scope'].get('conflict') and named and (named=='all' or named==options['device']))
                            note=f'问题语义相容（E5={similarity:.3f}）'+('，设备与原文版本适用' if boost else '，设备范围未明确，不额外加权')
                    notes.append(dict(document_id=d['id'],eligible=ok,boost=boost,reason=note))
                    if not ok:reason=note
                if reason:excluded.append(dict(id=d['id'],title=d['title'],reason=reason))
                else:allowed.append(dict(d,boost=boost))
            unknown=set(options['document_ids'])-{d['id'] for d in docs}
            if unknown:raise ValueError('所选资料不在当前集合中')
            by_doc={d['id']:d for d in allowed};scope_nodes=[n for n in nodes if n['document_id'] in by_doc]
            if fields.get('_query_image_path') and options['image_backend']=='ragflow':
                query_image=Path(fields['_query_image_path']).resolve()
                if not query_image.is_relative_to((ROOT/'outputs/full_demo_queries').resolve()):raise ValueError('图片查询路径不合法')
                from ragflow_comparison.remote_images import retrieve_result
                return retrieve_result(self,db,allowed,scope_nodes,fields,options,active,fingerprint,excluded,notes,started,save=save)
            graph_enabled=options['engine'] in ('graph_hybrid','graph_only')
            graph_only=options['engine']=='graph_only'
            learned=options['engine'] in ('learned','graph_hybrid','graph_only');models=None;visual_scores={};visual_hits=[];query_image=None
            structural_nodes=scope_nodes
            use_ragflow=options['engine'] in ('learned','graph_hybrid')
            remote_documents=[d for d in allowed if not (graph_enabled and d['id']=='USACE-GRAPHRAG-MANUAL')]
            remote_result=self.remote.search(remote_documents,structural_nodes,fields,options) if use_ragflow and not search_blocked else None
            if learned:
                from .local_models import LocalModels
                from .materials import chunks
                import numpy as np
                models=LocalModels()
                lookup_source={n['id']:n for n in structural_nodes}
                generated=[]
                for doc_id in by_doc:
                    if graph_enabled and doc_id=='USACE-GRAPHRAG-MANUAL':continue
                    maintenance=by_doc[doc_id].get('_maintenance')
                    if maintenance:
                        for kind in ('text_embedding','image_embedding'):
                            saved=maintenance['nodes']['cfg:'+kind]['value']
                            if saved.get('files') is not None and saved['files']!=models.configuration(kind)['files']:
                                raise ValueError('模型权重已改变，请重新处理资料后检索：'+by_doc[doc_id]['title'])
                    records=maintenance['records'] if maintenance else chunks([n for n in structural_nodes if n['document_id']==doc_id])[0]
                    for record in records:
                        parent=lookup_source[record['source_ids'][0]]
                        context=[lookup_source[k] for k in record['source_ids'][1:] if k in lookup_source]
                        generated.append(dict(parent,id=record['id'],source_object_id=parent['id'],source_ids=record['source_ids'],
                            text=record['text'],retrieval_text=record.get('retrieval_text',record['text']+' '+' '.join(x['text'] for x in context)),related_ids=record['source_ids'][1:],
                            **{k:record[k] for k in ('_embedding','_term_counts','_image_embedding') if k in record}))
                scope_nodes=generated
                if fields.get('_query_image_path'):
                    query_image=Path(fields['_query_image_path']).resolve()
                    if not query_image.is_relative_to((ROOT/'outputs/full_demo_queries').resolve()):raise ValueError('图片查询路径不合法')
                visual_nodes=[n for n in scope_nodes if n.get('image_url')]
                if visual_nodes and not search_blocked:
                    paths=[ROOT/urllib_unquote(n['image_url'].lstrip('/').split('#')[0]) for n in visual_nodes]
                    vectors=np.asarray([n['_image_embedding'] if '_image_embedding' in n else models.images([p])[0] for n,p in zip(visual_nodes,paths)])
                    vision_query=models.images([query_image])[0] if query_image else models.image_text(' '.join(terms(question,True)))
                    similarities=vectors@vision_query
                    visual_scores={n['id']:float(s) for n,s in zip(visual_nodes,similarities)}
                    visual_hits=sorted(visual_nodes,key=lambda n:(-visual_scores[n['id']],n['id']))[:8]
            def rank(records):
                if use_ragflow:
                    return self.remote.rank(records,remote_result) if remote_result else []
                lexical=lexical_rank(question,records)
                if not learned or not records:return lexical
                query=models.embeddings([question],'query')[0]
                matrix=np.zeros((len(records),384),dtype=np.float32);missing=[i for i,r in enumerate(records) if '_embedding' not in r]
                if missing:
                    calculated=models.embeddings([records[i].get('retrieval_text',records[i]['text'])[:2200] for i in missing])
                    for i,v in zip(missing,calculated):matrix[i]=v
                for i,r in enumerate(records):
                    if '_embedding' in r:matrix[i]=r['_embedding']
                dense={r['id']:float(score) for r,score in zip(records,matrix@query)}
                by_id={r['id']:r for r in records};lex={r['id']:r for r in lexical};fusion=Counter()
                for channel in [[r['id'] for r in lexical[:30]],sorted(dense,key=lambda k:(-dense[k],k))[:30]]:
                    for i,k in enumerate(channel,1):fusion[k]+=.5/(60+i)
                return [dict(by_id[k],bm25=lex.get(k,{}).get('bm25',0),coverage=lex.get(k,{}).get('coverage',0),semantic_cosine=dense[k],
                             relevance=max(0,min(1,(dense[k]-.45)/.45)),rrf=fusion[k]) for k in sorted(fusion,key=lambda k:(-fusion[k],k))]
            cards=[dict(d,**dict({'text':d['title']+' '+d['topics']},**d.get('_maintenance',{}).get('document_index',{}))) for d in allowed if not(graph_enabled and d['id']=='USACE-GRAPHRAG-MANUAL')]
            ranked_docs=rank(cards) if not search_blocked and not graph_only else []
            if learned and ranked_docs:
                scores=[d['relevance'] for d in ranked_docs] if use_ragflow else models.rerank(question,[d['text'][:2200] for d in ranked_docs])
                for d,score in zip(ranked_docs,scores):
                    image_score=max([max(0,(visual_scores.get(n['id'],0)-.15)/.75) for n in visual_hits if n['document_id']==d['id']] or [0])
                    d['relevance']=float(.3*score+.7*image_score) if query_image else float(score)
            for d in ranked_docs:d['final_score']=round(d['relevance']*(1+options['lambda_document'] if d['boost'] else 1),6)
            good=[d for d in ranked_docs if d['relevance']>=options['threshold']]
            ordinary=sorted(good,key=lambda d:(-d['final_score'],d['id']))[:options['kd']]
            reserved=sorted((d for d in good if d['category']=='feedback'),key=lambda d:(-d['final_score'],d['id']))[:options['kf']]
            selected={d['id'] for d in ordinary+reserved}
            local=rank([n for n in scope_nodes if n['document_id'] in selected])[:15] if not graph_only else []
            global_hits=rank(scope_nodes)[:options['global_limit']] if not search_blocked and not graph_only else []
            merged={};origin={}
            channels=[('RAGFlow 内容级召回' if use_ragflow else '限定文档召回',local),('RAGFlow 范围内补充召回' if use_ragflow else '范围内补充召回',global_hits)]
            if learned and not search_blocked and not graph_only:channels.append(('CLIP 图像召回',[n for n in visual_hits if n['document_id'] in selected or options['global_limit']>0]))
            for label,channel in channels:
                for rank_index,n in enumerate(channel,1):
                    merged.setdefault(n['id'],dict(n,fusion_score=0))['fusion_score']+=1/(60+rank_index)
                    origin.setdefault(n['id'],[]).append(label)
            candidates=[]
            same_pool={r['id']:r for r in rank(scope_nodes)} if not search_blocked and not graph_only else {}
            for n in sorted(merged.values(),key=lambda n:(-n['fusion_score'],n['id']))[:24]:
                # Recompute against one identical pool so channel scores are comparable.
                n.update({k:same_pool.get(n['id'],dict(relevance=0,bm25=0,coverage=0))[k] for k in ('relevance','bm25','coverage')})
                d=by_doc[n['document_id']];boost=d['boost']
                n.update(title=d['title'],jurisdiction=d['jurisdiction'],origins=origin[n['id']],feedback_applied=boost,
                         final_score=round(n['relevance']*(1+options['lambda_content'] if boost else 1),6))
                candidates.append(n)
            if learned and candidates:
                scores=[n.get('relevance',0) for n in candidates] if use_ragflow else models.rerank(question,[n.get('retrieval_text',n['text'])[:2200] for n in candidates])
                for n,score in zip(candidates,scores):
                    visual=max(0,min(1,(visual_scores.get(n['id'],0)-.15)/.75))
                    n['text_reranker_score']=float(score);n['visual_similarity']=visual_scores.get(n['id'])
                    n['relevance']=float(.3*score+.7*visual) if query_image else float(score)
                    n['final_score']=round(n['relevance']*(1+options['lambda_content'] if n['feedback_applied'] else 1),6)
            candidates.sort(key=lambda n:(-n['final_score'],-n['fusion_score'],n['id']))
            effective=[n for n in candidates if n['relevance']>=options['threshold']]
            graph_result=None
            if graph_enabled:
                from .graph_bridge import retrieve as graph_retrieve
                graph_result=graph_retrieve(question,options,allowed,structural_nodes,models) if not search_blocked else dict(used=True,available=False,paths=[],relations=[],communities=[],candidates=[],graph=dict(nodes=[],edges=[]),notice='当前问题或图片缺少有效内容，未进行图谱召回。')
                graph_hits=[n for n in graph_result['candidates'] if n['relevance']>=options['threshold']]
                combined={};rank_scores=Counter()
                for weight,channel in ((1.0,effective),(1.01,graph_hits)):
                    for pos,n in enumerate(channel,1):
                        combined[n['id']]=n;rank_scores[n['id']]+=weight/(60+pos)
                effective=[dict(combined[k],hybrid_rank_score=rank_scores[k]) for k in sorted(combined,key=lambda k:(-rank_scores[k],k))]
                candidates+=graph_result['candidates']
            effective,quality_feedback=quality.apply(db,effective,structural_nodes,allowed,fields,options)
            lookup={n['id']:n for n in structural_nodes};evidence=[];used=set();budget=18000;cost=0
            for n in effective:
                if len(evidence)>=6:break
                if n['id'] in used:continue
                related=[lookup[k] for k in n.get('related_ids',[]) if k in lookup]
                # Same-page neighbouring objects are structural context, not a relevance boost.
                if not related:
                    siblings=[x for x in structural_nodes if x['document_id']==n['document_id'] and x['page']==n['page'] and x['section']==n['section'] and x['id']!=n.get('source_object_id',n['id'])]
                    related=sorted(siblings,key=lambda x:(abs(x['bbox'][1]-n['bbox'][1]),x['id']))[:1]
                extra=[x for x in related if x['id'] not in used]
                size=len(n['text'])+sum(len(x['text']) for x in extra)
                if cost+size>budget:continue # Keep complete units; never truncate a safety condition.
                cost+=size;used.add(n['id']);used.update(x['id'] for x in extra)
                evidence.append(dict(n,evidence_id='E'+str(len(evidence)+1),context=[dict(id=x['id'],text=x['text'],source_url=x['source_url'],kind=x['kind'],image_url=x.get('image_url'),version=x['version'],document_id=x['document_id'],page=x['page'],source_type=x['source_type']) for x in extra]))
            result=dict(question=question,active=active,fingerprint=fingerprint,options=options,
                        mode='本地 E5 语义 + BM25 + CLIP 视觉 + MiniLM 学习重排；未调用生成模型' if learned else '本地 BM25 + 覆盖率 RRF + 规则重排；未调用生成模型',
                        ranker_note='MiniLM 输出经 sigmoid 映射，未经现场概率校准；图像查询融合真实 CLIP 相似度。' if learned else '固定规则排序量，未经学习校准，不是正确概率。',
                        visual_candidates=[dict(id=n['id'],similarity=visual_scores[n['id']]) for n in visual_hits],
                        query_terms=sorted(set(terms(question,True))),scope=dict(documents=len(allowed),document_ids=sorted(by_doc),objects=len(structural_nodes),retrieval_records=len(scope_nodes),excluded=excluded),
                        missing_identifiers=missing_identifiers,identifier_notice=('未找到编号 '+', '.join(missing_identifiers)+' 的直接依据；以下仅为相关通用资料，不证明该编号设备的具体要求。') if missing_identifiers else '',
                        document_ranking=[dict(id=d['id'],title=d['title'],category=d['category'],relevance=d['relevance'],final_score=d['final_score'],selected=d['id'] in selected,reserved=d in reserved) for d in ranked_docs],
                        feedback_checks=notes,local_ids=[n['id'] for n in local],global_ids=[n['id'] for n in global_hits],
                        candidates=candidates,evidence=evidence,status='EVIDENCE_FOUND' if evidence else 'INSUFFICIENT_EVIDENCE',
                        context_budget=dict(unit='characters',limit=budget,used=cost,note='本地证据预览按字符预算；不是模型 token 计费估算'),
                        source_notice='公开 US/UK 资料仅用于方法演示。不同地域、设备和版本的要求分别引用，不能自动合并为现场操作要求。',
                        elapsed_ms=round((time.perf_counter()-started)*1000,2),created_at=now())
            if graph_result is not None:
                result['knowledge_graph']=graph_result
                result['mode']='既有 GraphRAG 关系与社区召回 + 原文回查 + 本地学习重排'+(' + 普通 RAG 融合' if not graph_only else '（图谱单独对照）')+'；未调用生成模型'
                result['ranker_note']='原有 Microsoft GraphRAG 索引 + 项目关系排序与两跳扩展；社区用于补充召回，最终证据取原文，不把图谱描述当作手册事实。'
            result['quality_feedback']=quality_feedback
            if use_ragflow:
                result['ragflow']=remote_result or dict(backend='RAGFlow',notice='输入为空白图片，未向服务发送检索请求',pending_documents=[],warnings=[])
                result['mode']='RAGFlow 文档级 + 内容级索引实际召回'+(' + 自定义 GraphRAG 融合' if graph_enabled else '')+(' + 本地 CLIP 图片扩展' if query_image else '')+'；未调用生成模型'
                result['ranker_note']='RAGFlow 返回的检索相似度用于普通召回，图谱与 CLIP 为保留的应用扩展；质量评价在融合后统一降权。'
                result['source_notice']+=' 未同步资料不参与RAGFlow通道；同步覆盖范围见RAGFlow连接与同步。'
            result['quality_revision']=quality_feedback['revision']
            if save:
                quality.receipt(db,result,structural_nodes,allowed,fields)
                db.db.execute('INSERT INTO hierarchy_runs(created,result) VALUES(?,?)',(now(),json.dumps(result,ensure_ascii=False)));db.db.commit()
            return result
        finally:db.close()

    def answer(self,fields):
        """Explicit opt-in cloud answer; retrieval remains available without quota."""
        from .qwen_answer import generate
        result=self.retrieve(fields)
        if fields.get('expected_fingerprint') and fields['expected_fingerprint']!=result['fingerprint']:
            raise ValueError('资料集合已经变化，请重新运行本地检索后再生成回答。')
        if fields.get('expected_quality_revision') is not None and fields['expected_quality_revision']!=result['quality_revision']:
            raise ValueError('资料评价已变化，请重新检索后再生成回答。')
        snapshot=dict(query=result['question'],version=result['fingerprint'],generation=result['active']['generation'],status=result['status'],evidence=[],scope_notice=result['source_notice'])
        snapshot['quality_revision']=result['quality_revision']
        for e in result['evidence']:
            for record in [e]+e['context']:
                if any(n['node_id']==record['id'] for n in snapshot['evidence']):continue
                snapshot['evidence'].append(dict(node_id=record['id'],kind=record['kind'],excerpt=record['text'],source_type=record['source_type'],version=record['version'],
                    source_pdf_page=record['page'],package_pdf_page=record['page'],source_document_id=record['document_id'],feedback_scope=record.get('scope')))
        # The existing generator validates literal quotes and retains real responses.
        answer=generate(snapshot,self.w.output/'model_cache/hierarchical_qwen_calls',self.w.allow and fields.get('allow_api_call') is True)
        if answer['validation_errors']:raise ValueError('模型回答引用校验未通过')
        db=self.w.store()
        try:
            if self.collection(db)[3]!=result['fingerprint']:raise ValueError('回答期间资料版本已变化，请重查')
            if quality.revision(db)!=result['quality_revision']:raise ValueError('回答期间资料评价已变化，请重查')
        finally:db.close()
        return dict(retrieval=result,answer=answer)
