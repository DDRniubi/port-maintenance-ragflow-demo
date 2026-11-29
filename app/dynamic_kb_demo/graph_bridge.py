"""Reuse the user's real Microsoft GraphRAG index in live, version-scoped retrieval.

GraphRAG supplies extracted entities/relationships/communities. The existing
project relation selector and bounded two-edge expansion locate original text
units. Graph descriptions are retrieval hints, never substituted for evidence.
"""
from collections import Counter,defaultdict
from functools import lru_cache
import importlib.util
import json
from pathlib import Path
import re
import sys

from .core import digest,norm,read
from .workbench import ROOT,url

SOURCE_ID='USACE-GRAPHRAG-MANUAL'
BASE=ROOT/'graphrag_manual_demo'
TABLES=('documents','text_units','entities','relationships','communities','community_reports')
ALIASES={
 '断丝':('broken wires','broken wire','wire breaks'),
 '疲劳':('bending fatigue','fatigue','cyclic bending'),
 '润滑':('lubrication','lubricant','lubricants'),
 '腐蚀':('corrosion',),'检查':('inspection','inspect'),
 '内部':('internal','nondestructive','magnetic'),
 '磨损':('abrasion','wear'),'滑轮':('sheave','sheaves'),
 '卷筒':('drum','drums'),'记录':('inspection records','record','reports'),
 '选型':('selection','design','construction'),'直径':('diameter',),
 '钢丝绳':('wire rope',),'弯曲':('bending',),
}
LABELS={'WIRE ROPE':'钢丝绳','BROKEN WIRES':'断丝','BROKEN WIRE':'断丝',
 'FATIGUE':'疲劳','BENDING FATIGUE':'弯曲疲劳','LUBRICATION':'润滑',
 'CORROSION':'腐蚀','INSPECTION':'检查','SHEAVE':'滑轮','SHEAVES':'滑轮',
 'LUBRICANTS':'润滑剂','WIRE ROPE INSPECTION':'钢丝绳检查','ABRASION':'磨蚀',
 'VISUAL INSPECTION':'目视检查','PERIODIC INSPECTION':'定期检查','INSPECTION METHOD':'检查方法',
 'INSPECTION FOR BROKEN WIRES AND VALLEY BREAKS':'断丝与股谷断丝检查','6X36 WIRE ROPE':'6×36 钢丝绳'}


def strings(value):
    return [] if value is None or isinstance(value,(str,float)) else [str(x) for x in value]


@lru_cache(maxsize=1)
def index():
    # Reuse the project's installed Parquet reader, without replacing the active
    # NumPy/ONNX runtime or downloading/executing another GraphRAG installation.
    if importlib.util.find_spec('pyarrow') is None:sys.path.append(str(ROOT/'graphrag_demo/vendor'))
    import pandas as pd
    from graphrag_manual_demo.graph_retrieval import indexed_pages
    tables={name:pd.read_parquet(BASE/'output'/f'{name}.parquet') for name in TABLES}
    manifest=read(BASE/'source_manifest.json')
    source=BASE/'source'/manifest['pdf_file']
    if digest(source.read_bytes())!=manifest['pdf_sha256']:raise ValueError('GraphRAG 原始手册与登记指纹不同')
    _,page_by_unit,source_pages=indexed_pages(tables['documents'],tables['text_units'])
    units={str(r.id):dict(id=str(r.id),text=str(r.text),page=page_by_unit.get(str(r.id)),document_id=str(r.document_id)) for r in tables['text_units'].itertuples()}
    entities={str(r.title):dict(id=str(r.id),name=str(r.title),type=str(r.type),description=str(r.description),degree=int(r.degree),units=strings(r.text_unit_ids)) for r in tables['entities'].itertuples()}
    relations={str(r.id):dict(id=str(r.id),source=str(r.source),target=str(r.target),description=str(r.description),weight=float(r.weight),units=strings(r.text_unit_ids)) for r in tables['relationships'].itertuples()}
    communities={int(r.community):dict(id=int(r.community),title=str(r.title),entity_ids=strings(r.entity_ids),relation_ids=strings(r.relationship_ids),units=strings(r.text_unit_ids)) for r in tables['communities'].itertuples()}
    for r in tables['community_reports'].itertuples():
        if int(r.community) in communities:communities[int(r.community)].update(summary=str(r.summary),rank=float(r.rank))
    files={str(BASE/'output'/f'{n}.parquet'):digest((BASE/'output'/f'{n}.parquet').read_bytes()) for n in TABLES}
    files[str(BASE/'source_manifest.json')]=digest((BASE/'source_manifest.json').read_bytes())
    files[str(source)]=manifest['pdf_sha256']
    return dict(tables=tables,manifest=manifest,source=source,units=units,entities=entities,relations=relations,communities=communities,
                page_by_unit=page_by_unit,source_pages=source_pages,files=files,signature=digest(files))


def register(workspace):
    """Register the original full-manual text units once; preserve all user edits."""
    data=index();db=workspace.db()
    try:
        if db.db.execute('SELECT 1 FROM hierarchy_documents WHERE id=?',(SOURCE_ID,)).fetchone():return
        meta=dict(id=SOURCE_ID,title='USACE 完整手册 · 既有 GraphRAG 知识库',publisher='U.S. Army Corps of Engineers',
            edition='2016·G1',source_edition='2016',revision=1,device='wire_rope',category='manual',jurisdiction='US',
            path=str(data['source'].relative_to(ROOT)),sha256=data['manifest']['pdf_sha256'],status='ACTIVE',source_kind='existing_graphrag',
            managed_by='graph_bridge',graph_index_signature=data['signature'],source_files=data['files'],allowed_roles=['reader','editor','reviewer'],
            topics='钢丝绳 断丝 弯曲疲劳 内部检查 润滑 腐蚀 选型 wire rope broken wires bending fatigue inspection lubrication corrosion selection',
            scope_note='原有 Microsoft GraphRAG 完整手册索引；领域关系为模型抽取线索，回答依据回到原文。与受控选页演示修订分别标明版本。')
        db.db.execute('INSERT INTO hierarchy_documents VALUES(?,?,?)',(SOURCE_ID,1,json.dumps(meta,ensure_ascii=False)))
        for unit in data['units'].values():
            if unit['page'] is None:continue
            node=dict(id=SOURCE_ID+':'+unit['id'],document_id=SOURCE_ID,kind='text',text=norm(unit['text']),page=unit['page'],
                location=f'完整手册物理第 {unit["page"]} 页 / GraphRAG 文本块',bbox=[0,0,500,500],section='GraphRAG 原文',related_ids=[],
                source_hash=digest(['text',norm(unit['text'])]),graph_unit_id=unit['id'],source_url=url(data['source'],'#page='+str(unit['page'])))
            db.db.execute('INSERT INTO hierarchy_nodes VALUES(?,?,?)',(node['id'],SOURCE_ID,json.dumps(node,ensure_ascii=False)))
        workspace.audit(db,'reviewer','connect_existing_graphrag',dict(source=SOURCE_ID,units=len(data['units']),index_signature=data['signature']))
        db.db.commit()
    finally:db.close()


def active_view(documents,nodes,options=None):
    data=index();options=options or {};role=options.get('role','reader')
    for filename,signature in data['files'].items():
        if digest(Path(filename).read_bytes())!=signature:raise ValueError('原 GraphRAG 索引或来源已变化，请核对并重新接入，不使用旧缓存')
    doc=next((d for d in documents if d['id']==SOURCE_ID),None)
    permitted=bool(doc and role in doc.get('allowed_roles',['reader','editor','reviewer']))
    if doc and options:
        permitted=permitted and (not options.get('document_ids') or SOURCE_ID in options['document_ids'])
        permitted=permitted and options.get('device','all') in ('all','wire_rope') and options.get('category','all') in ('all','manual')
        permitted=permitted and options.get('jurisdiction','all') in ('all','US') and options.get('edition','all') in ('all',doc['edition'])
    source_nodes={n['id']:n for n in nodes if n['document_id']==SOURCE_ID} if permitted else {}
    valid={uid:source_nodes[SOURCE_ID+':'+uid] for uid,u in data['units'].items() if SOURCE_ID+':'+uid in source_nodes and
        norm(source_nodes[SOURCE_ID+':'+uid]['text'])==norm(u['text'])}
    # An aggregated relation is withheld when any cited unit has changed.
    valid_relations={rid:r for rid,r in data['relations'].items() if r['units'] and all(uid in valid for uid in r['units'])}
    return data,doc,valid,valid_relations,permitted


def graph_data(data,relations,focus=(),limit=45,valid_units=None):
    valid_units=set(data['units']) if valid_units is None else set(valid_units)
    focus=set(focus)
    names={name for r in relations for name in (r['source'],r['target'])}
    chosen=sorted(names,key=lambda name:(name not in focus,-data['entities'].get(name,{}).get('degree',0),name))[:limit]
    chosen=set(chosen)
    nodes=[]
    for name in sorted(chosen):
        e=data['entities'].get(name,{})
        pages=sorted({data['page_by_unit'][u] for u in e.get('units',[]) if u in valid_units and data['page_by_unit'].get(u)})
        description=e.get('description','') if set(e.get('units',[]))<=valid_units else '原聚合描述依赖的部分资料已变化，旧描述已停用，请核对当前关系原文。'
        nodes.append(dict(id=name,label=LABELS.get(name,name),name=name,type=e.get('type','ENTITY'),description=description,
                          degree=e.get('degree',0),pages=pages,source_url=url(data['source']),focus=name in focus))
    edges=[dict(r,pages=sorted({data['page_by_unit'][u] for u in r['units'] if data['page_by_unit'].get(u)})) for r in relations if r['source'] in chosen and r['target'] in chosen]
    return dict(nodes=nodes,edges=edges)


def _legacy_overview(documents,nodes,role='reader'):
    data,doc,valid,relations,permitted=active_view(documents,nodes,{'role':role})
    picked=sorted(relations.values(),key=lambda r:(-r['weight'],r['id']))[:100]
    graph=graph_data(data,picked,limit=38,valid_units=valid) if permitted else dict(nodes=[],edges=[])
    feedback=[d for d in documents if d['category']=='feedback' and role in d.get('allowed_roles',['reader','editor','reviewer'])]
    validation_path=ROOT/'outputs/graphrag_integration_validation/report.json'
    validation=read(validation_path) if validation_path.exists() else None
    return dict(connected=bool(doc),available=permitted,source_id=SOURCE_ID,index_signature=data['signature'],validation=validation,
        stats={name:len(data['tables'][name]) for name in TABLES},active_units=len(valid),active_relationships=len(relations),
        invalidated_relationships=len(data['relations'])-len(relations),version=doc['edition'] if doc else None,graph=graph,
        feedback_documents=len(feedback),feedback_valid=sum(bool(d.get('references_valid',True)) for d in feedback),
        legacy=[],
        notice='复用既有 Microsoft GraphRAG 实体、关系、社区及原文索引，运行项目关系检索与两跳扩展；未调用官方 local/global search。原文修改后，相应旧关系退出检索，重新抽取前不伪造新领域关系。')


def query_terms(question):
    q=question.lower();terms=[]
    for alias,words in ALIASES.items():
        if alias in q:terms.extend(words)
    terms.extend(w for w in re.findall(r'[a-z]+(?:\s+[a-z]+)?',q) if len(w)>2 and w not in {'what','how','the','does','and','are'})
    return tuple(dict.fromkeys(terms))


def _legacy_retrieve(question,options,documents,nodes,models):
    from graphrag_manual_demo.graph_retrieval import select_relations
    data,doc,valid,relations,permitted=active_view(documents,nodes,options)
    words=query_terms(question)
    empty=dict(used=True,available=permitted,index_signature=data['signature'],terms=list(words),paths=[],relations=[],communities=[],candidates=[],
        graph=dict(nodes=[],edges=[]),source_id=SOURCE_ID,active_units=len(valid),invalidated_relationships=len(data['relations'])-len(relations),
        notice='图谱关系用于找原文，不能把抽取描述直接当作答案。')
    if not permitted or not words:return empty
    table=data['tables']['relationships'];table=table[table['id'].astype(str).isin(relations)]
    initial=select_relations(table,data['page_by_unit'],words,limit=8)
    if not initial:return empty
    picked=[relations[r['id']] for r in initial];seeds={r['source'] for r in picked}|{r['target'] for r in picked}
    # Bounded genuine two-edge expansion around the selected endpoints.
    more=[]
    for r in relations.values():
        if r['id'] in {x['id'] for x in picked}:continue
        touches=(r['source'] in seeds)+(r['target'] in seeds)
        hits=sum(w in (r['source']+' '+r['target']+' '+r['description']).lower() for w in words)
        if touches and hits and any(valid[u]['page']>=13 for u in r['units'] if u in valid):more.append((touches*3+hits,r))
    more.sort(key=lambda x:(-x[0],x[1]['id']));picked+= [r for _,r in more[:4]]
    selected_ids={r['id'] for r in picked}
    path_rank={r['id']:1/(i+1) for i,r in enumerate(picked)}
    comms=sorted([(len(set(c['relation_ids'])&selected_ids),c) for c in data['communities'].values()],key=lambda x:(-x[0],x[1]['id']))
    comms=[dict(c,overlap=count) for count,c in comms if count and all(u in valid for u in c['units']) and all(r in relations for r in c['relation_ids'])][:2]
    community_units={u for c in comms for u in c['units'] if u in valid}
    unit_rel=defaultdict(list)
    for r in picked:
        for uid in r['units']:
            if uid in valid and valid[uid]['page']>=13:unit_rel[uid].append(r['id'])
    pool=set(unit_rel)|{u for u in community_units if valid[u]['page']>=13}
    ranked=sorted(pool,key=lambda u:(-sum(w in valid[u]['text'].lower() for w in words),-len(unit_rel[u]),u))[:30]
    if not ranked:return empty
    scores=models.rerank(question,[valid[u]['text'][:2200] for u in ranked])
    candidates=[]
    for uid,score in zip(ranked,scores):
        n=valid[uid];origin=['GraphRAG 关系路径召回'] if unit_rel[uid] else []
        if uid in community_units:origin.append('GraphRAG 社区补充召回')
        path_score=max((path_rank[rid] for rid in unit_rel[uid]),default=0)
        candidates.append(dict(n,title=doc['title'],jurisdiction=doc['jurisdiction'],source_object_id=n['id'],source_ids=[n['id']],
            graph_unit_id=uid,graph_relation_ids=unit_rel[uid],graph_path_rank_score=path_score,origins=origin,feedback_applied=False,relevance=float(score),final_score=.75*float(score)+.25*path_score,
            text_reranker_score=float(score),fusion_score=0.0,context=[],version=doc['edition'],source_type=n.get('source_type','existing_graphrag')))
    candidates.sort(key=lambda n:(-n['final_score'],n['id']))
    paths=[];seen=set()
    for a in picked:
        for b in picked:
            if a['id']==b['id']:continue
            shared={a['source'],a['target']}&{b['source'],b['target']}
            if len(shared)!=1:continue
            middle=next(iter(shared));ends=[next(x for x in (a['source'],a['target']) if x!=middle),middle,next(x for x in (b['source'],b['target']) if x!=middle)]
            if ends[0]==ends[2]:continue
            key=tuple(sorted([a['id'],b['id']]))
            if key in seen:continue
            seen.add(key);paths.append(dict(entities=ends,relation_ids=[a['id'],b['id']],pages=sorted({valid[u]['page'] for r in [a,b] for u in r['units'] if u in valid and valid[u]['page']>=13})))
            if len(paths)>=4:break
        if len(paths)>=4:break
    if not paths:paths=[dict(entities=[r['source'],r['target']],relation_ids=[r['id']],pages=sorted({valid[u]['page'] for u in r['units'] if u in valid})) for r in picked[:4]]
    return dict(empty,candidates=candidates,relations=[dict(r,pages=sorted({valid[u]['page'] for u in r['units'] if u in valid})) for r in picked],
        paths=paths,communities=[{k:c.get(k) for k in ['id','title','summary','overlap']} for c in comms],graph=graph_data(data,picked,seeds,valid_units=valid),
        notice='实际读取原有 GraphRAG 关系、文本块与社区；通过关系路径和社区召回原文，再用本地 MiniLM 重排。关系方向与抽取描述需回到原文核对；路径图表示关联，不自动表示因果。')


def feedback_links(documents,nodes,question=None):
    lookup={n['id']:n for n in nodes};out=[]
    for d in documents:
        if d['category']!='feedback':continue
        scope=d.get('feedback_scope',{})
        if question and norm(scope.get('question',''))!=norm(question):continue
        for ref in d.get('references',[]):
            n=lookup.get(ref['node_id'])
            out.append(dict(feedback_id=d['id'],question=scope.get('question',''),source_id=ref['node_id'],source_document=ref['document_id'],
                valid=bool(n and n['source_hash']==ref['content_hash'] and d.get('references_valid',True)),
                source_url=n['source_url'] if n else None,location=n.get('location',str(n.get('page'))) if n else '来源已退出'))
    return out


def overview(documents,nodes,role='reader'):
    from . import graph_updates as gu
    result=_legacy_overview(documents,nodes,role)
    v=gu.view(documents,nodes,role);dg=gu.graph(v)
    result['graph']=dict(nodes=dg['nodes']+result['graph']['nodes'],edges=dg['edges']+result['graph']['edges'])
    result['dynamic']=dict(versions=v['versions'],entities=len(v['entities']),relationships=len(v['relations']),
        notice='动态关系来自真实抽取，来源支持按有效版本过滤；动态分组为本地连通分组与原文摘录。')
    result['available']=result['available'] or bool(v['versions'])
    result['notice']='原 GraphRAG 索引保留；已启用同步的资料通过版本化动态领域关系参与同一次检索。'
    return result


def retrieve(question,options,documents,nodes,models):
    from . import graph_updates as gu
    result=_legacy_retrieve(question,options,documents,nodes,models)
    dynamic=gu.retrieve(question,options,documents,nodes,models)
    if not dynamic['versions']:return result
    result['available']=result['available'] or dynamic['available']
    result['dynamic_versions']=dynamic['versions']
    result['index_signature']=digest([result['index_signature'],dynamic['versions']])
    for key in ('candidates','relations','paths','communities'):
        result[key]=dynamic[key]+result[key]
    result['candidates'].sort(key=lambda n:(-n['final_score'],n['id']))
    result['graph']=dict(nodes=dynamic['graph']['nodes']+result['graph']['nodes'],edges=dynamic['graph']['edges']+result['graph']['edges'])
    result['notice']='检索同时使用原 GraphRAG 和当前版本动态领域关系；动态关系逐条关联原文，动态社区为连通分组及逐字摘录。'
    return result
