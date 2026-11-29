"""Controlled image retrieval and revision tests; no independent field-accuracy claim."""
from __future__ import annotations
import argparse,html,json,shutil,sys
from datetime import datetime
from pathlib import Path
import numpy as np
from PIL import Image
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamic_kb_demo.core import read,write,digest,now,parse_pdf
from dynamic_kb_demo.semantic import Embedder
from dynamic_kb_demo.visual import MultimodalStore,VisualEmbedder,VISUAL_CONFIG
from dynamic_kb_demo.qwen_answer import generate

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'datasets/dynamic_kb_demo_materials_v1'
TEXT_CACHE=ROOT/'outputs/dynamic_kb_semantic_validation_20261103/common_corpus_final/embedding_calls'
REPLACED='p128-image-y232-x128'

def family(n,version):
    if n['source_page']==124 or (n['source_page']==128 and version=='V2'):return 'source124-figure8-2'
    return n['node_id']

def prepare(out):
    frozen=out/'queries_frozen.json'
    if frozen.exists():return read(frozen)
    parsed={}
    for version in ['V1','V2']:
        m=read(FIX/version/'document_manifest.json');(out/version).mkdir(exist_ok=True)
        for name in [m['file'],'document_manifest.json']:shutil.copy2(FIX/version/name,out/version/name)
        parsed[version]=parse_pdf(out/version/m['file'],m,out/'assets')
    refs=[(n,'V1') for n in parsed['V1'] if n['kind']=='image']
    refs+=[(n,'V2') for n in parsed['V2'] if n['node_id']==REPLACED]
    cases=[]
    for i,(n,version) in enumerate(refs,1):
        for variant in ['resize_jpeg','crop10_jpeg']:
            with Image.open(n['image_path']) as original:
                im=original.convert('RGB')
                if variant=='crop10_jpeg':
                    w,h=im.size;im=im.crop((round(w*.1),round(h*.1),round(w*.9),round(h*.9)))
                else:im=im.resize((max(32,round(im.width*.65)),max(32,round(im.height*.65))))
                file=out/'query_images'/f'I{i:02}_{variant}.jpg';file.parent.mkdir(exist_ok=True);im.save(file,quality=70)
            expected={v:[x['node_id'] for x in ns if x['kind']=='image' and family(x,v)==family(n,version)] for v,ns in parsed.items()}
            cases.append(dict(id=f'I{i:02}_{variant}',kind='image',image=str(file.resolve()),variant=variant,
                parent_node=n['node_id'],parent_version=version,parent_image=n['image_path'],family=family(n,version),expected=expected))
    cases.extend([
        dict(id='T01',kind='text',text='钢丝绳缠绕在大型卷筒上，局部有断丝。',expected={'V1':['p124-image-y224-x184'],'V2':['p124-image-y224-x184',REPLACED]}),
        dict(id='T02',kind='text',text='滑轮轮槽尺寸测量工具和轮槽的剖面示意图。',expected={'V1':['p134-image-y144-x256'],'V2':['p134-image-y144-x256']}),
        dict(id='T03',kind='text',text='钢丝绳与滑轮轮槽接触的横截面示意图。',expected={v:['p134-image-y504-x96','p134-image-y504-x264','p134-image-y504-x424'] for v in ['V1','V2']})
    ])
    write(frozen,cases)
    write(out/'protocol.json',dict(created_at=now(),config=VISUAL_CONFIG,image_candidates=6,image_queries=14,text_queries=3,
        inputs='Image vectors receive pixels only. Text queries use the same multimodal model, not text-embedding-v4.',
        ground_truth='Deterministic source lineage for transformed images; three text labels manually authored by developer from displayed images, not expert-reviewed.',
        duplicate_policy='V2 source124 and source128 contain the same original photo and are both relevant.',
        metric='Hit@1 / Hit@3 over queries with at least one effective relevant image; absent originals excluded, evaluated by stale-member checks.',
        controls='RGB12x12 baseline and real visual vectors rank identical effective six image candidates. No labels/captions sent with image embedding.',
        transformations='0.65 resizing + JPEG70; centered removal of 10% per edge + JPEG70; not new independently collected images.',
        blind_test=False,official_revision=False,
        generation_comparison='Generate against saved V1 and V2 published retrieval snapshots after V2 is active; V1 is historical comparison, not a live V1 response. The Figure8-4 question explicitly filters that slot among actually retrieved Top3; no fallback.') )
    return cases

def run(out,allow=False):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True);cases=prepare(out)
    if not allow:
        write(out/'prepared_plan.json',dict(no_api_calls=True,index_images=7,query_embeddings=17,independent_full_images=6,qwen_answers=2))
        print('Prepared queries and protocol; add --allow-api-call for real execution');return
    if not (out/'embedding_calls').exists() and TEXT_CACHE.exists():
        shutil.copytree(TEXT_CACHE,out/'embedding_calls')
        write(out/'text_cache_provenance.json',dict(source=str(TEXT_CACHE),reuse='Previously obtained text vectors, unchanged model/config/input; not new calls'))
    visual=VisualEmbedder(out/'visual_calls',allow);texts=Embedder(out/'embedding_calls',allow)
    store=MultimodalStore(out/'knowledge.sqlite',texts,visual);checks=[]
    def check(name,condition,detail=None):
        checks.append(dict(name=name,passed=bool(condition),detail=detail));write(out/'checks_in_progress.json',checks)
        if not condition:raise AssertionError(name+': '+str(detail))
    def stage(db,version,base=None,assets=None):
        if db.db.execute('SELECT 1 FROM versions WHERE id=?',(version,)).fetchone():
            v=db.version(version)
            if v['state']=='PROCESSING_SEMANTIC':v=db.finish_semantic(version)
            if not v['stats'].get('visual_config'):
                return db.finish_visual(version) if v['state']=='PROCESSING_VISUAL' else db.start_visual(version)
            return v
        m=read(out/version/'document_manifest.json')
        return db.stage(out/version/m['file'],m,assets or out/'assets',base)
    def evaluate(version):
        rows=[];nodes=store.version(version)['nodes'];candidates=[n for n in nodes if n['kind']=='image']
        for q in cases:
            args=dict(image=q['image']) if q['kind']=='image' else dict(text=q['text'])
            snapshot=store.query_image(**args,top_k=3)
            rows.append(dict(id=q['id'],kind=q['kind'],expected=q['expected'][version],**snapshot))
            if q['kind']=='image':
                def rgb(path):
                    with Image.open(path) as im:return np.asarray(im.convert('RGB').resize((12,12)),dtype=float).ravel()/255
                target=rgb(q['image']);rank=sorted(candidates,key=lambda n:(float(np.linalg.norm(target-rgb(n['image_path']))),n['node_id']))
                rows.append(dict(id=q['id'],kind='image',version=version,expected=q['expected'][version],retrieval_mode='rgb_baseline',
                    evidence=[dict(node_id=n['node_id'],image=n['image_path']) for n in rank[:3]]))
        write(out/(version+'_queries.json'),rows);return rows
    v1=stage(store,'V1');write(out/'V1_stage.json',v1)
    if not store.state()['version']:
        store.approve('V1',v1['manifest_hash'],'automated_workflow_test_NOT_human_review');store.publish('V1',None,v1['manifest_hash'])
    # Run all queries before V2 publication. Recover completed snapshots on resume.
    before=read(out/'V1_queries.json') if (out/'V1_queries.json').exists() else evaluate('V1')
    v2=stage(store,'V2','V1');write(out/'V2_stage.json',v2)
    replacement=next(n for n in v2['nodes'] if n['node_id']==REPLACED)
    probe=next(q for q in cases if q.get('parent_version')=='V2' and q.get('variant')=='resize_jpeg')
    if store.state()['version']=='V1':
        pending=store.query_image(image=probe['image'],top_k=6);write(out/'02_pending_query.json',pending)
        check('V2图片暂存后仍仅返回V1成员',pending['version']=='V1' and all(e['version']=='V1' for e in pending['evidence']))
        if v2['state']=='REVIEW_REQUIRED':store.approve('V2',v2['manifest_hash'],'automated_workflow_test_NOT_human_review')
        approved=store.query_image(image=probe['image']);write(out/'03_approved_query.json',approved)
        check('审批未发布仍查询V1图片',approved['version']=='V1')
        store.publish('V2','V1',v2['manifest_hash'])
    after=evaluate('V2')
    check('V1和V2均有6个真实图片向量',v1['stats']['image_vectors']==v2['stats']['image_vectors']==6)
    check('V2只重算替换位置的1个图片向量',[x['node_id'] for x in v2['stats']['image_embedding_created']]==[REPLACED])
    check('V2复用5个未变图片向量',len(v2['stats']['image_embedding_reused'])==5)
    check('V2依旧复用54个文本向量并更新2个',len(v2['stats']['embedding_reused'])==54 and len(v2['stats']['embedding_created'])==2)
    old_hash=next(n for n in v1['nodes'] if n['node_id']==REPLACED)['image_hash']
    for r in after:
        if r['retrieval_mode']=='rgb_baseline':continue
        check(r['id']+' 仅返回当前图片与正确版本',all(e['version']=='V2' and e['image_hash']!=old_hash for e in r['evidence']))
    all_images=store.query_image(image=probe['image'],top_k=6);write(out/'04_V2_replacement_query.json',all_images)
    replaced_result=next(e for e in all_images['evidence'] if e['node_id']==REPLACED)
    check('替图来源区分出现页128与原照片页124',replaced_result['source_pdf_page']==128 and replaced_result['media_origin_source_page']==124)
    check('替图使用V2当前图注','DEMO' in replaced_result['excerpt'])
    # Two real answers use the retrieved caption at this logical location.
    # The answer model receives text citations, not the query image pixels.
    answers=[]
    for version,rows in [('V1',before),('V2',after)]:
        # Source-position question is explicitly supplied; no relevance labels enter generation.
        v=store.version(version);n=next(n for n in v['nodes'] if n['node_id']==REPLACED)
        # Take the image result actually returned by vector retrieval, not a manufactured caption.
        query_image=next(q for q in cases if q.get('parent_version')==version and q.get('parent_node')==REPLACED and q.get('variant')=='resize_jpeg')
        row=next(r for r in rows if r['id']==query_image['id'] and r['retrieval_mode']=='image_to_image')
        evidence=[e for e in row['evidence'] if e['node_id']==REPLACED]
        if not evidence:raise AssertionError('Replacement slot not in retrieved Top3; no fabricated evidence fallback')
        snapshot=dict(row,query='请说明Figure 8-4的图注内容、出现位置与图片原始出处；若为演示替换请说明。',evidence=evidence)
        answer=generate(snapshot,out/'qwen_calls',allow);answers.append(answer)
        check(version+' 图片召回图注的千问答案引用有效',not answer['validation_errors'] and answer['raw_answer']['status']=='answered')
    write(out/'qwen_answers.json',answers)
    # Fresh independent provider requests for a full V2 corpus; text cache reused explicitly.
    full=MultimodalStore(out/'full_V2.sqlite',texts,VisualEmbedder(out/'full_visual_calls',allow))
    vf=stage(full,'V2',assets=out/'full_assets')
    if not full.state()['version']:
        full.approve('V2',vf['manifest_hash'],'automated_workflow_test_NOT_human_review');full.publish('V2',None,vf['manifest_hash'])
    def vectors(db):
        rows=db.db.execute("SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version='V2' AND a.kind='image_embedding'").fetchall()
        return {r['node_id']:(r['input_hash'],np.asarray(json.loads(r['value'])['embedding'],dtype=float)) for r in rows}
    x,y=vectors(store),vectors(full)
    check('增量与独立全量拥有相同图片成员及输入依赖指纹',x.keys()==y.keys() and all(x[k][0]==y[k][0] for k in x))
    full.visual_embedder=visual;agreements=[];full_rows=[]
    for q in cases:
        row=full.query_image(**(dict(image=q['image']) if q['kind']=='image' else dict(text=q['text'])),top_k=3)
        old=next(r for r in after if r['id']==q['id'] and r['retrieval_mode']!='rgb_baseline')
        agreements.append([e['node_id'] for e in row['evidence']]==[e['node_id'] for e in old['evidence']]);full_rows.append(dict(id=q['id'],**row))
    write(out/'05_full_V2_queries.json',full_rows);full.close()
    numerical=dict(max_abs_error=max(float(np.max(np.abs(x[k][1]-y[k][1]))) for k in x),
        minimum_pairwise_cosine=min(float(x[k][1]@y[k][1]/(np.linalg.norm(x[k][1])*np.linalg.norm(y[k][1]))) for k in x),
        top3_exact_agreement=sum(agreements),queries=len(agreements),note='Provider numerical and ranking differences are reported, not overwritten or forced equal.')
    # Revoke caption in a separate DB: image results must respect the association.
    revoked=MultimodalStore(out/'revoke_test.sqlite',texts,visual);store.db.backup(revoked.db)
    revoked.revoke(replacement['caption_node'],'automated_caption_revocation_test')
    result=revoked.query_image(image=probe['image'],top_k=6);write(out/'06_caption_revoked_query.json',result)
    check('撤销图注后相关图片不再返回',all(e['node_id']!=REPLACED for e in result['evidence']));revoked.close()
    # Text retrieval on the same published DB continues to consume the updated source.
    text=store.query('演示记录的record_id和document_version分别是什么？',5,'hybrid');write(out/'07_text_regression.json',text)
    check('图像接入后文本检索仍使用V2新增字段',text['version']=='V2' and any('DEMO-ROPE-002' in e['excerpt'] for e in text['evidence']))
    metrics=[]
    for version,rows in [('V1',before),('V2',after)]:
        for mode in ['rgb_baseline','image_to_image','text_to_image']:
            subset=[r for r in rows if r['retrieval_mode']==mode and r['expected']];details=[]
            for r in subset:
                ranks=[i for i,e in enumerate(r['evidence'],1) if e['node_id'] in r['expected']]
                details.append(dict(id=r['id'],hit1=bool(ranks and min(ranks)==1),hit3=bool(ranks),rank=min(ranks) if ranks else None))
            metrics.append(dict(version=version,mode=mode,n=len(subset),hit1=sum(d['hit1'] for d in details)/len(details),hit3=sum(d['hit3'] for d in details)/len(details),details=details))
    calls=[]
    for folder in ['visual_calls','full_visual_calls']:
        for p in (out/folder).glob('*_raw_response.json'):
            raw=read(p);calls.append(dict(folder=folder,request_id=raw.get('request_id'),usage=raw.get('usage',{})))
    report=dict(status='PASS_FUNCTIONAL',checks=checks,metrics=metrics,numerical_comparison=numerical,V1_stats=v1['stats'],V2_stats=v2['stats'],
        generation_comparison='Saved V1/V2 published retrieval snapshot comparison; V1 generation is historical, not a live current-version request.',
        visual_requests=calls,visual_total_tokens=sum(c['usage'].get('total_tokens',0) for c in calls),qwen_answers=answers,
        scope='Source-known transformed-image tests on six candidates and three developer-authored text queries. Not independent field-image accuracy or full GraphRAG.')
    write(out/'visual_validation_report.json',report);export(out,report,cases,before,after)
    store.close();print(json.dumps(dict(output=str(out),status=report['status'],checks=len(checks),metrics=[{k:v for k,v in m.items() if k!='details'} for m in metrics],numerical=numerical),ensure_ascii=False),flush=True)

def export(out,r,cases,before,after):
    esc=html.escape
    def local(path):return esc(Path(path).resolve().relative_to(out).as_posix(),quote=True)
    def card(e):
        if not e:return '<p>该版本没有此来源图片；不计入图片命中率分母。</p>'
        return f"<img src='{local(e['image'])}'><p>{esc(e['node_id'])} · 相似度 {e['score']:.4f}</p><p>{esc(e['excerpt'] or '独立示意图对象，未提取到紧邻图注')}</p><p><a href='{local(e['pdf'])}#page={e['package_pdf_page']}'>出现位置：原手册物理P{e['source_pdf_page']} / 摘录P{e['package_pdf_page']}</a>；图片原始出处P{e['media_origin_source_page']}</p>"
    table=''.join(f"<tr><td>{m['version']}</td><td>{esc(m['mode'])}</td><td>{m['n']}</td><td>{m['hit1']:.1%}</td><td>{m['hit3']:.1%}</td></tr>" for m in r['metrics'])
    sections=[]
    for q in cases:
        columns=[]
        for version,rows in [('V1',before),('V2',after)]:
            row=next(x for x in rows if x['id']==q['id'] and x['retrieval_mode']!='rgb_baseline')
            matched=bool(row['evidence'] and row['evidence'][0]['node_id'] in q['expected'][version])
            columns.append(f"<article><h4>{version} 第一名：{'命中来源' if matched else '未命中来源' if q['expected'][version] else '旧来源已移出当前版本'}</h4>{card(row['evidence'][0] if row['evidence'] else None)}<details><summary>查看实际Top3与预先标注的来源</summary><pre>{esc(json.dumps(dict(expected=q['expected'][version],actual=[dict(node=e['node_id'],score=e['score']) for e in row['evidence']]),ensure_ascii=False,indent=2))}</pre></details></article>")
        query=f"<img src='{local(q['image'])}'>" if q['kind']=='image' else f"<p>{esc(q['text'])}</p>"
        sections.append(f"<section><h3>{q['id']}</h3><div class='three'><article><h4>输入</h4>{query}</article>{''.join(columns)}</div></section>")
    answers=''.join(f"<article><h3>{a['active_version']} 图片召回 → 图注 → 千问回答</h3><p>{esc(a['raw_answer']['answer'])}</p><pre>{esc(json.dumps(a['raw_answer']['citations'],ensure_ascii=False,indent=2))}</pre></article>" for a in r['qwen_answers'])
    live_file=out/'08_live_cli_image_answer.json';live=''
    if live_file.exists():
        a=read(live_file)
        live=f"<h3>当前V2的实时CLI串联结果</h3><p>{esc(a['qwen']['raw_answer']['answer'])}</p><p>输入I07_resize_jpeg.jpg → 实际Top3图片检索 → 千问回答 → 发送前重查版本及证据。<a href='08_live_cli_image_answer.json'>查看这次真实调用及检索结果</a></p>"
    stats=r['V2_stats'];checks=''.join(f"<li>通过：{esc(c['name'])}</li>" for c in r['checks'])
    page=f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>图片检索与局部替图验证</title>
<style>body{{font:16px/1.7 Arial,'Microsoft YaHei';max-width:1360px;margin:30px auto;padding:0 22px;color:#21364a}}h1,h2{{color:#12496b}}.three{{display:grid;grid-template-columns:repeat(3,1fr);gap:22px}}.two{{display:grid;grid-template-columns:repeat(2,1fr);gap:24px}}img{{width:100%;height:270px;object-fit:contain;background:#f4f6f8}}section{{border-top:1px solid #d2dce4;margin:24px 0}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #cad7e1;padding:10px;text-align:left}}th{{background:#edf3f7}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}}a{{color:#176c9e}}article{{min-width:0}}.note{{background:#edf4f8;padding:16px}}@media(max-width:850px){{.three,.two{{grid-template-columns:1fr}}}}</style>
<h1>图片检索与局部替图验证</h1><p>输入图片 → qwen3-vl-embedding真实图片向量 → 当前版本图片索引 → 返回相似图片、图注和页码 → 千问根据检索图注生成带来源的说明。</p>
<div class='note'>本页测试6个图片对象。14个输入由已知来源图片缩放、JPEG压缩或裁剪得到；3个文字问题由开发者预先编写。来源关系不参与向量计算。结果验证检索与更新功能，不表示现场缺陷识别准确率。相似度是排序分数，不是断丝概率；候选只有6张。</div>
<h2>1. 图片能否找回对应来源</h2><p>Hit@1：第一名为预先标注的来源；Hit@3：前三名至少一个是该来源。V2已删除旧照片的2个输入没有有效答案，不计入命中率分母，另检查它们不能取回旧资产。V2中同一原照片出现在P124与演示替图P128，两个位置均为有效来源。</p><table><tr><th>版本</th><th>方法</th><th>有效查询数</th><th>Hit@1</th><th>Hit@3</th></tr>{table}</table><p>rgb_baseline为旧的12×12颜色外观对照；image_to_image为真实视觉向量以图搜图；text_to_image为同一多模态模型以文搜图。文字对照仅3题，不作为稳定效果结论。</p>
<h2>2. 替图后实际更新了什么</h2><p>V2共6个图片向量：复用{len(stats['image_embedding_reused'])}个，仅重新生成{len(stats['image_embedding_created'])}个。文本向量仍是54个复用、2个更新。像素向量与图注分开记录依赖，图注来源在查询时绑定当前版本；V2是受控演示修订。</p><p>替换位置：原手册物理P128，摘录P6；替换照片的原始出处：原手册物理P124，Figure 8-2。暂存、审批未发布、发布三个阶段的查询分别保存在02、03、04开头的JSON中。</p>
<h2>3. 千问根据图片检索结果生成说明</h2><p>这里的千问回答模型读取检索所得图注和来源字段；图片像素由前面的视觉向量模型处理。两个步骤功能不同。以下使用已保存的V1、V2已发布检索快照做历史对照，不是同时在线运行两个版本。问题明确询问Figure 8-4，从实际Top3中过滤该图号后生成，不回填未召回证据。原始请求、响应、逐字引用校验保存在qwen_calls。使用CLI实时问答时，会在发送答案前重新检查当前有效版本和证据。</p><div class='two'>{answers}</div>{live}
<h2>4. 每个输入与实际返回结果</h2>{''.join(sections)}
<h2>5. 增量与独立全量对照</h2><pre>{esc(json.dumps(r['numerical_comparison'],ensure_ascii=False,indent=2))}</pre><p>独立全量对6张图片重新调用模型，文本向量明确复用前一轮缓存；对照报告实际数值与Top3顺序差异，不宣称模型向量逐位一致。</p>
<h2>6. 功能检查与原始记录</h2><details><summary>{len(r['checks'])}项功能检查</summary><ul>{checks}</ul></details><p><a href='visual_validation_report.json'>完整统计</a> · <a href='queries_frozen.json'>测试输入与预先标注来源</a> · <a href='protocol.json'>测试方法</a> · <a href='README.md'>文件说明</a> · <a href='V1_queries.json'>V1全部返回</a> · <a href='V2_queries.json'>V2全部返回</a></p><p>模型接口依据：<a href='https://help.aliyun.com/zh/model-studio/multimodal-embedding-api-reference'>阿里云多模态向量API官方文档</a>。本轮实际视觉请求{len(r['visual_requests'])}次，响应usage合计{r['visual_total_tokens']} tokens；版本对照的千问回答另2次{'，实时CLI问答另1次' if live else ''}。历史文本缓存不计为本轮新调用。</p></html>"""
    (out/'index.html').write_text(page,encoding='utf-8')
    (out/'README.md').write_text('''# 图片检索与局部替图验证

先打开 index.html，按顺序查看图片来源命中、替图复用统计、千问图注回答和逐例结果。

- queries_frozen.json：调用前冻结的14个变换图片输入、3个文字问题及来源标签。标签由确定的图片来源关系和开发者对照图像制定，不是甲方验收金标准。
- protocol.json：模型、输入、来源判定、指标及测试边界。
- V1_stage.json、V2_stage.json：各版本节点、变化、真实文本/图片向量复用与重算。
- V1_queries.json、V2_queries.json：所有查询的真实Top3及RGB基线。
- 02_pending_query.json、03_approved_query.json、04_V2_replacement_query.json：暂存、审批未发布、发布后的有效版本及完整图片结果。
- qwen_answers.json、qwen_calls：根据检索图注生成的两份真实千问回答、请求与原始响应；不是千问直接判读输入图片。
- full_V2.sqlite、full_visual_calls、05_full_V2_queries.json：独立全量图片向量调用及检索对照；文本沿用已有真实缓存。
- 06_caption_revoked_query.json、revoke_test.sqlite：独立副本中撤销图注后，其关联图片被排除。主库不受影响。
- 07_text_regression.json：同一数据库的文本检索仍使用V2新增字段。
- 08_live_cli_image_answer.json（如存在）：当前V2实时输入图片、检索、千问带引用回答及发送前版本检查的完整CLI结果。
- visual_validation_report.json：功能检查、指标、独立全量数值差异和API请求ID、usage。
- knowledge.sqlite：本次独立知识库，已发布V2。支持文本及图片CLI查询。
- visual_calls：图片/文字输入身份指纹、参数、向量与真实API响应；不含API Key。请求清单不保存冗长base64，原图片保存在assets与query_images。
- embedding_calls、text_cache_provenance.json：此前真实文本向量的缓存与来源。
- assets、query_images、V1、V2：提取的图片、变换输入及两版本文档。

图片命中率描述已知来源图片的检索能力，不能作为独立现场图像、断丝检测或报废判定准确率。3个文字检索样例也不代表正式验收。V2仅为演示修订，不是USACE正式版本。本轮没有新建因果GraphRAG或完成生产级多服务部署。
''',encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'outputs/dynamic_kb_visual_validation_20261103'/datetime.now().strftime('run_%H%M%S'))
    p.add_argument('--allow-api-call',action='store_true');a=p.parse_args();run(a.output,a.allow_api_call)
