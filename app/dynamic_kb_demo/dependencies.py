"""Persistent processing DAG, validated artifact reuse and versioned publication.

Only real inputs form dependency edges. Document adjacency is never an edge.
Output hashes, rather than upstream execution counts, drive downstream reuse.
"""
from collections import Counter, defaultdict, deque
from copy import deepcopy
import json
import math
import time
import inspect

from .core import digest, now

RECIPE='processing-dag-v1'
KINDS={'source':'原始内容','position':'位置与章节','configuration':'加工配置','text':'文字内容',
       'image':'图片内容','ocr':'OCR结果','record':'检索记录','encoding_text':'实际编码文字',
       'keywords':'关键词表示','text_embedding':'文本向量','image_embedding':'图片向量',
       'overview':'文档概况（原文摘录）','citation':'来源锚点','graph_extraction':'领域关系抽取',
       'graph_relations':'图谱关系与支持','graph_groups':'动态分组与原文摘要','graph_release':'图谱版本',
       'legacy_relation':'既有图谱关系','legacy_description':'既有实体描述','legacy_report':'既有社区报告','reference_check':'反馈依据校验'}


def ensure(db):
    db.db.executescript('''
    CREATE TABLE IF NOT EXISTS workspace_dependency_manifests(
      id TEXT PRIMARY KEY,document_id TEXT NOT NULL,revision INTEGER NOT NULL,
      payload TEXT NOT NULL,signature TEXT NOT NULL,created TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS workspace_processing_artifacts(
      key TEXT PRIMARY KEY,kind TEXT NOT NULL,payload TEXT NOT NULL,signature TEXT NOT NULL,created TEXT NOT NULL);
    ''')


def load(db,identifier):
    row=db.db.execute('SELECT payload,signature FROM workspace_dependency_manifests WHERE id=?',(identifier,)).fetchone()
    if not row:raise ValueError('加工依赖版本不存在，请重新处理资料')
    value=json.loads(row[0])
    if digest(value)!=row[1]:raise ValueError('加工依赖清单指纹不一致')
    return value


def save(db,value):
    signature=digest(value);identifier='M-'+signature[:24]
    db.db.execute('INSERT OR IGNORE INTO workspace_dependency_manifests VALUES(?,?,?,?,?,?)',
        (identifier,value['document_id'],value['revision'],json.dumps(value,ensure_ascii=False),signature,now()))
    return identifier


def vector(value,dimensions):
    return isinstance(value,list) and len(value)==dimensions and all(isinstance(v,(float,int)) and math.isfinite(v) for v in value)


def validate_output(kind,value):
    if kind=='text_embedding' and not vector(value,384):raise ValueError('文本向量输出不完整或含非有限值')
    if kind=='image_embedding' and not vector(value,512):raise ValueError('图片向量输出不完整或含非有限值')
    if kind in ('text','encoding_text','overview') and not isinstance(value,str):raise ValueError('文字派生结果类型错误')
    if kind=='keywords' and (not isinstance(value,dict) or any(not isinstance(v,int) or v<1 for v in value.values())):raise ValueError('关键词计数无效')


def fingerprint(kind,inputs,config):
    return digest(dict(recipe=RECIPE,kind=kind,inputs=inputs,configuration=config))


class Engine:
    def __init__(self,db,metadata,previous=None,staged=None):
        self.db=db;self.metadata=metadata;self.previous=previous or {};self.old=self.previous.get('nodes',{})
        self.nodes=deepcopy((staged or {}).get('nodes',{}));self.actions=deepcopy((staged or {}).get('actions',{}))
        self.started=time.perf_counter();self.elapsed=(staged or {}).get('elapsed_ms',0)
        self.records=deepcopy((staged or {}).get('records',[]));self.document_index=deepcopy((staged or {}).get('document_index',{}))
        self.graph_ready=(staged or {}).get('graph_ready',False)
        self.external_dependents=deepcopy((staged or {}).get('external_dependents',[]))

    def source(self,key,kind,value,label=''):
        signature=digest(value);old=self.old.get(key)
        self.nodes[key]=dict(id=key,kind=kind,inputs=[],configuration={},input_hash=signature,
                             output_hash=signature,value=deepcopy(value),label=label or key,source=True)
        self.actions[key]=dict(action='unchanged' if old and old['output_hash']==signature else 'changed' if old else 'added',reason='实际输入指纹比较')
        return value

    def derive(self,key,kind,inputs,config,compute,label='',validator=None):
        if any(k not in self.nodes for k in inputs):raise ValueError('派生结果缺少实际输入：'+key)
        signatures=[self.nodes[k]['output_hash'] for k in inputs]
        signature=fingerprint(kind,signatures,config);old=self.old.get(key)
        value=None;action='computed';reason='实际输入、上下文或加工配置变化'
        if self.db is None:
            value=compute();validate_output(kind,value);action='imported';reason='从不可变既有产物登记来源，不追造历史加工过程'
        if old and old['input_hash']==signature and digest(old['value'])==old['output_hash']:
            try:
                validate_output(kind,old['value'])
                if validator:validator(old['value'])
                value=deepcopy(old['value']);action='reused';reason='全部实际输入一致，历史输出校验通过'
            except (ValueError,KeyError,TypeError):pass
        if value is None:
            row=self.db.db.execute('SELECT payload,signature FROM workspace_processing_artifacts WHERE key=?',(signature,)).fetchone()
            if row:
                cached=json.loads(row[0])
                if digest(cached)==row[1]:
                    try:
                        validate_output(kind,cached)
                        if validator:validator(cached)
                        value=cached;action='cached';reason='完整输入指纹命中已校验加工缓存'
                    except (ValueError,KeyError,TypeError):pass
        if value is None:
            value=compute();validate_output(kind,value)
            if validator:validator(value)
            self.db.db.execute('INSERT OR REPLACE INTO workspace_processing_artifacts VALUES(?,?,?,?,?)',
                (signature,kind,json.dumps(value,ensure_ascii=False),digest(value),now()))
            self.db.db.commit()  # Cache writes never activate a document revision.
        self.nodes[key]=dict(id=key,kind=kind,inputs=list(inputs),configuration=deepcopy(config),input_hash=signature,
                            output_hash=digest(value),value=deepcopy(value),label=label or key,source=False)
        self.actions[key]=dict(action=action,reason=reason)
        return deepcopy(value)

    def manifest(self,graph_expected=False):
        changed={k for k in set(self.old)|set(self.nodes)
                 if k not in self.old or k not in self.nodes or self.old[k]['output_hash']!=self.nodes[k]['output_hash']}
        # Both old and new edges matter: removed sources can invalidate old summaries.
        successors=defaultdict(set)
        for collection in (self.old,self.nodes):
            for key,n in collection.items():
                for parent in n['inputs']:successors[parent].add(key)
        reached=set(changed);queue=deque(sorted(changed))
        while queue:
            for key in successors[queue.popleft()]:
                if key not in reached:reached.add(key);queue.append(key)
        removed=sorted(set(self.old)-set(self.nodes));rows=[]
        for key,n in self.nodes.items():
            if n['source']:continue
            rows.append(dict(id=key,kind=n['kind'],label=n['label'],inputs=n['inputs'],
                             affected=key in reached,**self.actions[key]))
        for key in removed:
            n=self.old[key]
            if not n['source']:rows.append(dict(id=key,kind=n['kind'],label=n['label'],inputs=n['inputs'],affected=True,action='withdrawn',reason='已无当前有效输入或支持，退出当前版本'))
        counts=Counter(r['action'] for r in rows)
        return dict(recipe=RECIPE,document_id=self.metadata['id'],revision=self.metadata['revision'],
            nodes=self.nodes,actions=self.actions,records=self.records,document_index=self.document_index,
            source_ids=sorted(k[4:] for k,n in self.nodes.items() if k.startswith('src:')),
            graph_expected=graph_expected,graph_ready=self.graph_ready,ready=not graph_expected or self.graph_ready,
            changes=rows,affected=sorted(reached),removed=removed,
            external_dependents=self.external_dependents,
            stats=dict(total=len(rows),computed=counts['computed'],reused=counts['reused'],cached=counts['cached'],withdrawn=counts['withdrawn'],edges=sum(len(n['inputs']) for n in self.nodes.values())),
            elapsed_ms=round(self.elapsed+(time.perf_counter()-self.started)*1000,2),created=now(),
            capabilities=dict(image_description=False,generated_community_reports=False,
                              note='未启用的生成式图片描述和社区报告不伪造依赖节点；原有 GraphRAG 报告按原文有效性停用。'))


def verify(value,metadata,nodes,ready=True):
    if value['document_id']!=metadata['id'] or value['revision']!=metadata['revision']:raise ValueError('加工版本与来源修订不一致')
    if ready and not value['ready']:raise ValueError('加工依赖尚未全部准备完成')
    entries=value['nodes'];visited=set();visiting=set()
    def walk(key):
        if key not in entries:raise ValueError('加工依赖引用不存在：'+key)
        if key in visiting:raise ValueError('加工依赖包含环，拒绝发布')
        if key in visited:return
        visiting.add(key);n=entries[key]
        for parent in n['inputs']:walk(parent)
        if digest(n['value'])!=n['output_hash']:raise ValueError('加工输出校验失败：'+key)
        expected=n['output_hash'] if n['source'] else fingerprint(n['kind'],[entries[k]['output_hash'] for k in n['inputs']],n['configuration'])
        if expected!=n['input_hash']:raise ValueError('加工输入指纹不一致：'+key)
        validate_output(n['kind'],n['value']);visiting.remove(key);visited.add(key)
    for key in entries:walk(key)
    if sorted(n['id'] for n in nodes)!=value['source_ids']:raise ValueError('加工来源集合不一致')
    lookup={n['id']:n for n in nodes}
    for identifier,n in lookup.items():
        expected=source_value(n)
        if entries['src:'+identifier]['value']!=expected:raise ValueError('加工来源内容已改变：'+identifier)
        expected_position=dict(page=n['page'],bbox=n['bbox'],section=n['section'],location=n.get('location'),source_url=n.get('source_url'))
        if entries['pos:'+identifier]['value']!=expected_position:raise ValueError('来源位置与加工锚点不一致：'+identifier)
        if entries['links:'+identifier]['value']!=n.get('related_ids',[]):raise ValueError('图文关联与加工输入不一致：'+identifier)
    for r in value['records']:
        if not r['source_ids'] or any(k not in lookup for k in r['source_ids']):raise ValueError('检索记录来源映射不完整')
        if not vector(r['_embedding'],384):raise ValueError('检索记录缺少已验证向量')
        expected=entries[r['_record_artifact']]['value']
        if any(expected[k]!=r[k] for k in expected):raise ValueError('检索记录与加工产物不一致')
        if r['_embedding']!=entries[r['_embedding_artifact']]['value'] or r['_term_counts']!=entries[r['_terms_artifact']]['value']:raise ValueError('检索记录的向量或关键词绑定错误')
        if r['retrieval_text']!=entries[r['_retrieval_artifact']]['value']:raise ValueError('检索文字与实际加工输入不一致')
        if r.get('_image_artifact') and r['_image_embedding']!=entries[r['_image_artifact']]['value']:raise ValueError('图片向量绑定错误')


def verify_configuration(value,models):
    for kind in ('text_embedding','image_embedding','ocr'):
        if value['nodes']['cfg:'+kind]['value']!=model_configuration(models,kind):
            raise ValueError('模型或加工配置在准备后发生变化，请重新处理：'+kind)
    from .materials import chunks
    from .hierarchical import terms
    if value['nodes']['cfg:chunks']['value']['implementation']!=digest(inspect.getsource(chunks)):raise ValueError('分片加工实现已变化，请重新处理')
    for n in value['nodes'].values():
        if n['kind']=='keywords' and n['configuration'].get('implementation')!=digest(inspect.getsource(terms)):raise ValueError('关键词加工实现已变化，请重新处理')


def verify_graph_binding(value,snapshot):
    from .graph_updates import validate_relations,configuration
    entries=value['nodes']
    if 'cfg:graph_extraction' in entries and entries['cfg:graph_extraction']['value']!=configuration():raise ValueError('图谱抽取配置已变化，请重新准备')
    for n in entries.values():
        if n['kind']=='graph_extraction':
            span=entries[n['inputs'][0]]['value']
            validate_relations(dict(relations=n['value']['relations']),span)
    if entries.get('graph:relations',{}).get('value')!=snapshot['relations']:raise ValueError('加工清单与领域关系版本不一致')
    if entries.get('graph:groups',{}).get('value')!=snapshot.get('communities',[]):raise ValueError('分组摘要与加工版本不一致')
    if entries.get('graph:release',{}).get('value',{}).get('source_signature')!=snapshot['source_signature']:raise ValueError('图谱发布来源签名不一致')


def public_summary(value):
    return {k:value.get(k,[] if k=='external_dependents' else None) for k in ('recipe','document_id','revision','ready','stats','changes','affected','removed','elapsed_ms','capabilities','external_dependents')}


def external_impacts(documents,old_nodes,new_nodes,document_id,role):
    current={n['id']:n['source_hash'] for n in new_nodes};old_ids={n['id'] for n in old_nodes};out=[]
    for d in documents:
        if d['id']==document_id or role not in d.get('allowed_roles',['reader','editor','reviewer']):continue
        references=d.get('references',[])
        if any(r['node_id'] in old_ids and current.get(r['node_id'])!=r['content_hash'] for r in references):
            out.append(dict(document_id=d['id'],title=d['title'],action='停用失效反馈及其图谱支持',reason='引用的原文已修改或删除，需更新反馈依据；保留历史记录'))
    return out


def source_value(n):
    return dict(kind=n['kind'],text=n['text'],cells=n.get('cells'),image_hash=n.get('image_hash'),
                manual_override=n.get('manual_override',False))


def model_configuration(models,kind):
    if hasattr(models,'configuration'):return models.configuration(kind)
    # Explicit test adapters have no production weights. Never label them real models.
    if type(models).__name__!='WorkflowModels':raise ValueError('加工模型未提供可验证配置')
    return dict(adapter='TEST-ONLY-WorkflowModels',kind=kind)


def build(db,metadata,nodes,models,previous=None,settings=None):
    from .materials import chunks
    from .hierarchical import terms
    settings=settings or {};engine=Engine(db,metadata,previous);lookup={n['id']:n for n in nodes}
    config={kind:model_configuration(models,kind) for kind in ('text_embedding','image_embedding','ocr')}
    for kind,value in config.items():engine.source('cfg:'+kind,'configuration',value,KINDS.get(kind,kind)+'配置')
    engine.source('cfg:chunks','configuration',dict(chars=settings.get('chunk_chars',1400),recipe='structure-chunks-v3',implementation=digest(inspect.getsource(chunks))),'分片配置')
    text_keys={}
    for n in nodes:
        key=n['id'];label=n.get('location',key)
        engine.source('src:'+key,'source',source_value(n),label)
        engine.source('pos:'+key,'position',dict(page=n['page'],bbox=n['bbox'],section=n['section'],location=n.get('location'),source_url=n.get('source_url')),label+'位置')
        engine.source('links:'+key,'source',n.get('related_ids',[]),label+'实际关联')
        engine.derive('anchor:'+key,'citation',['pos:'+key],{'document':metadata['id'],'edition':metadata['edition']},
            lambda n=n:dict(source_url=n.get('source_url'),page=n['page'],location=n.get('location'),version=metadata['edition']),label+'引用位置')
        if n.get('image_path'):
            from pathlib import Path
            actual=digest(Path(n['image_path']).read_bytes())
            engine.source('pixels:'+key,'image',actual,label+'像素文件')
            value=engine.derive('vision:'+key,'image_embedding',['pixels:'+key,'cfg:image_embedding'],{},
                lambda n=n:models.images([n['image_path']])[0].tolist(),label+'图片向量')
        text_keys[key]='text:'+key
        inputs=['src:'+key]
        if n.get('derived_from') in lookup:
            parent=n['derived_from']
            if 'pixels:'+parent not in engine.nodes:
                from pathlib import Path
                engine.source('pixels:'+parent,'image',digest(Path(lookup[parent]['image_path']).read_bytes()),lookup[parent].get('location',parent)+'像素文件')
            ocr_key='cfg:ocr'
            if n.get('manual_override'):
                ocr_key='ocr-manual:'+key;engine.source(ocr_key,'source',{'manual_override':True,'text':n['text']},label+'人工校正')
            elif n.get('ocr_configuration') is None:
                ocr_key='ocr-legacy:'+key;engine.source(ocr_key,'configuration',{'origin':'历史OCR配置未知，保留原结果'},label+'历史OCR状态')
            elif n['ocr_configuration']!=config['ocr']:raise ValueError('OCR加工配置与实际结果不一致，请重新提取：'+label)
            inputs+=['pixels:'+parent,ocr_key]
        engine.derive(text_keys[key],'ocr' if n['kind']=='ocr' else 'text',inputs,{'origin':'已解析并保留的OCR输出' if n['kind']=='ocr' else '原文文字'},lambda n=n:n['text'],label+'文字')
    records,mapping=chunks(nodes,settings.get('chunk_chars',1400));prepared=[];indices=Counter()
    for r in records:
        parent=r['source_ids'][0];index=indices[parent];indices[parent]+=1;key=f'{parent}:{index}'
        label=lookup[parent].get('location',parent)+f' / 片段 {index+1}'
        inputs=[text_keys[k] for k in r['source_ids']]+['links:'+parent,'cfg:chunks']
        record=engine.derive('record:'+key,'record',inputs,{'record_id':r['id'],'source_ids':r['source_ids']},lambda r=r:r,label)
        actual_text=r['text']+' '+' '.join(lookup[k]['text'] for k in r['source_ids'][1:])
        actual_text=engine.derive('retrieval:'+key,'text',['record:'+key]+[text_keys[k] for k in r['source_ids'][1:]],{},lambda:actual_text,label+'完整召回文字')
        encoded=engine.derive('encoded:'+key,'encoding_text',['retrieval:'+key],{'limit_chars':2200},lambda:actual_text[:2200],label+'实际编码输入')
        emb=engine.derive('embedding:'+key,'text_embedding',['encoded:'+key,'cfg:text_embedding'],{},lambda encoded=encoded:models.embeddings([encoded])[0].tolist(),label+'文本向量')
        lexical=engine.derive('terms:'+key,'keywords',['retrieval:'+key],{'terms':'bilingual-v1','implementation':digest(inspect.getsource(terms))},lambda actual_text=actual_text:dict(Counter(terms(actual_text))),label+'关键词')
        record.update(retrieval_text=actual_text,_embedding=emb,_term_counts=lexical,
                      _record_artifact='record:'+key,_embedding_artifact='embedding:'+key,_terms_artifact='terms:'+key,_retrieval_artifact='retrieval:'+key)
        if 'vision:'+parent in engine.nodes:record['_image_embedding']=engine.nodes['vision:'+parent]['value'];record['_image_artifact']='vision:'+parent
        prepared.append(record)
    engine.records=prepared
    engine.source('document:title','source',metadata['title'],'资料名称')
    overview=engine.derive('document:overview','overview',list(text_keys.values()),{'recipe':'extractive-first-700'},
        lambda:' '.join(n['text'] for n in nodes)[:700],'文档概况（原文摘录）')
    # Explicit user topics are an independent authoritative input.
    if metadata.get('topics_explicit'):
        engine.source('document:topics','source',metadata['topics'],'指定文档概况')
        overview=metadata['topics'];overview_key='document:topics'
    else:metadata['topics']=overview;overview_key='document:overview'
    doc_text=engine.derive('document:encoded','encoding_text',['document:title',overview_key],{'limit_chars':2200},lambda:(metadata['title']+' '+overview)[:2200],'文档级编码输入')
    emb=engine.derive('document:embedding','text_embedding',['document:encoded','cfg:text_embedding'],{},lambda:models.embeddings([doc_text])[0].tolist(),'文档级文本向量')
    counts=engine.derive('document:terms','keywords',['document:encoded'],{'terms':'bilingual-v1','implementation':digest(inspect.getsource(terms))},lambda:dict(Counter(terms(doc_text))),'文档级关键词')
    engine.document_index=dict(text=metadata['title']+' '+overview,_embedding=emb,_term_counts=counts)
    references=metadata.get('references',[])
    if references:
        keys=[]
        for reference in references:
            key='reference:'+reference['node_id'];engine.source(key,'source',reference,'反馈所引用的原文及内容指纹');keys.append(key)
        engine.derive('feedback:references','reference_check',keys,{'recipe':'active-source-hash-v1'},lambda:references,'反馈逐字依据与原文版本绑定')
    register_legacy(engine,nodes)
    return engine,mapping


def bootstrap_legacy(metadata,nodes):
    engine=Engine(None,metadata)
    for n in nodes:
        key=n['id'];engine.source('src:'+key,'source',source_value(n),n.get('location',key))
        engine.derive('text:'+key,'text',['src:'+key],{'origin':'原文文字'},lambda n=n:n['text'],n.get('location',key)+'文字')
    register_legacy(engine,nodes)
    return engine.manifest()


def register_legacy(engine,nodes):
    """Import recorded dependencies, not invented historical model configurations."""
    if engine.metadata['id']!='USACE-GRAPHRAG-MANUAL':return
    from .graph_bridge import index,SOURCE_ID
    from .core import norm
    data=index();lookup={n['id']:n for n in nodes}
    valid={uid for uid,u in data['units'].items() if SOURCE_ID+':'+uid in lookup and norm(lookup[SOURCE_ID+':'+uid]['text'])==norm(u['text'])}
    engine.source('legacy:index','configuration',{'signature':data['signature'],'origin':'原有Parquet导入；不追造历史模型输入配置'},'原GraphRAG不可变索引指纹')
    active_relations=set()
    for rid,r in data['relations'].items():
        if not r['units'] or not set(r['units'])<=valid:continue
        active_relations.add(rid)
        engine.derive('legacy-relation:'+rid,'legacy_relation',['legacy:index']+['text:'+SOURCE_ID+':'+u for u in r['units']],
            {'origin':'existing-parquet'},lambda r=r:dict(id=r['id'],description_hash=digest(r['description']),units=r['units']),r['source']+' / '+r['target'])
    for name,e in data['entities'].items():
        if not e['units'] or not set(e['units'])<=valid:continue
        engine.derive('legacy-entity:'+e['id'],'legacy_description',['legacy:index']+['text:'+SOURCE_ID+':'+u for u in e['units']],
            {'origin':'existing-parquet'},lambda e=e:dict(id=e['id'],description_hash=digest(e['description']),units=e['units']),name)
    for cid,c in data['communities'].items():
        if not c['units'] or not set(c['units'])<=valid or not set(c['relation_ids'])<=active_relations:continue
        engine.derive('legacy-report:'+str(cid),'legacy_report',['legacy:index']+['text:'+SOURCE_ID+':'+u for u in c['units']]+['legacy-relation:'+r for r in c['relation_ids']],
            {'origin':'existing-parquet'},lambda c=c:dict(id=c['id'],summary_hash=digest(c.get('summary','')),units=c['units']),c['title'])
