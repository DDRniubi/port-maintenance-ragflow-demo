"""Frozen development questions: lexical vs dense vs RRF, plus version updates."""
from __future__ import annotations
import argparse,html,json,shutil,sys
from datetime import datetime
from pathlib import Path
import numpy as np
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamic_kb_demo.core import read,write,digest,now
from dynamic_kb_demo.semantic import SemanticStore,Embedder,EMBED_CONFIG
from dynamic_kb_demo.qwen_answer import generate

ROOT=Path(__file__).resolve().parents[1];FIX=ROOT/'datasets/dynamic_kb_demo_materials_v1'
QUESTION_PATH=ROOT/'dynamic_kb_demo/semantic_questions.json'

def run(out,allow=False):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    frozen=out/'questions_frozen.json'
    if frozen.exists():questions=read(frozen)
    else:
        questions=read(QUESTION_PATH);write(frozen,questions)
        write(out/'protocol.json',dict(created_at=now(),question_file_sha256=digest(QUESTION_PATH.read_bytes()),
          question_count=len(questions),paraphrases=12,modes=['lexical','semantic','hybrid'],top_k=5,
          fusion='RRF equal weight, k=60, top20 per channel; no label-dependent tuning',
          embedding_config=EMBED_CONFIG,default_mode='hybrid',blind_test=False,
          baseline='Existing BM25 with small fixed Chinese-English glossary; same corpus and source filters',
          generation_cases=['S01','S16'],explicit_identifier_no_answer_guard_shared_by_all_modes=True))
    embedder=Embedder(out/'embedding_calls',allow);db=SemanticStore(out/'knowledge.sqlite',embedder)
    checks=[]
    def check(name,passed,detail=None):
        checks.append(dict(name=name,passed=bool(passed),detail=detail));write(out/'checks_in_progress.json',checks)
        if not passed:raise AssertionError(name+': '+str(detail))
    def stage(v,base=None):
        existing=db.db.execute('SELECT 1 FROM versions WHERE id=?',(v,)).fetchone()
        if existing:
            entry=db.version(v)
            return db.finish_semantic(v) if entry['state']=='PROCESSING_SEMANTIC' else entry
        (out/v).mkdir(exist_ok=True);m=read(FIX/v/'document_manifest.json')
        shutil.copy2(FIX/v/m['file'],out/v/m['file']);shutil.copy2(FIX/v/'document_manifest.json',out/v/'document_manifest.json')
        return db.stage(out/v/m['file'],m,out/'assets',base)
    def evaluate(label):
        file=out/(label+'_queries.json')
        if file.exists():return read(file)
        rows=[]
        for q in questions:
            for mode in ['lexical','semantic','hybrid']:
                snapshot=db.query(q['query'],5,mode)
                rows.append(dict(question_id=q['id'],group=q['group'],**snapshot))
        write(file,rows);return rows
    def generation(label,rows):
        file=out/(label+'_qwen_answers.json')
        answers=[]
        for row in rows:
            if row['retrieval_mode']!='hybrid' or row['question_id'] not in ['S01','S16']:continue
            answer=generate(row,out/'qwen_calls',allow)
            answers.append(dict(question_id=row['question_id'],**answer))
            write(file,answers);print(label,row['question_id'],answer['raw_answer']['status'],flush=True)
        return answers
    if not allow:
        write(out/'prepared_plan.json',dict(question_count=len(questions),new_Qwen_calls_expected=4,
            embedding_documents_estimate=56+2+56,query_texts=len(questions),no_api_calls=True))
        db.close();print('Prepared frozen questions and API plan; rerun with --allow-api-call',flush=True);return
    # Batch query embeddings in advance, with no labels or answers sent.
    embedder.embed([q['query'] for q in questions],'query')
    v1=stage('V1');write(out/'V1_stage.json',v1)
    if not db.state()['version']:
        db.approve('V1',v1['manifest_hash'],'automated_workflow_test_NOT_human_review')
        db.publish('V1',None,v1['manifest_hash'])
    before=evaluate('01_V1_published');a1=generation('01_V1_published',before)
    v2=stage('V2','V1');write(out/'V2_stage.json',v2)
    if db.state()['version']=='V1':
        pending=db.query(questions[-1]['query'],5,'hybrid');write(out/'02_pending_query.json',pending)
        check('V2向量已暂存但查询仍使用V1',pending['version']=='V1' and pending['status']=='INSUFFICIENT_EVIDENCE')
        if v2['state']=='REVIEW_REQUIRED':db.approve('V2',v2['manifest_hash'],'automated_workflow_test_NOT_human_review')
        approved=db.query(questions[-1]['query'],5,'hybrid');write(out/'03_approved_query.json',approved)
        check('审批但未发布仍使用V1',approved['version']=='V1')
        db.publish('V2','V1',v2['manifest_hash'])
    after=evaluate('04_V2_published');a2=generation('04_V2_published',after)
    check('真实文档向量生成且维度正确',v1['stats']['text_vectors']>0 and EMBED_CONFIG['dimension']==1024)
    changed=v2['stats']['embedding_created'];reused=v2['stats']['embedding_reused']
    check('V2只重算发生变化的正文及图注向量',len(changed)==2,[x['node_id'] for x in changed])
    check('未变化文本向量复用',len(reused)==v2['stats']['text_vectors']-2)
    for row in after:
        check(row['question_id']+' '+row['retrieval_mode']+'仅返回有效V2成员',all(e['version']=='V2' for e in row['evidence']))
    # Full V2 indexing uses an independent provider cache: real new calls,
    # rather than pretending a cached API response is a fresh full rebuild.
    full=SemanticStore(out/'full_V2.sqlite',Embedder(out/'full_embedding_calls',allow))
    m=read(out/'V2/document_manifest.json')
    if full.db.execute("SELECT 1 FROM versions WHERE id='V2'").fetchone():
        vf=full.version('V2')
        if vf['state']=='PROCESSING_SEMANTIC':vf=full.finish_semantic('V2')
    else:vf=full.stage(out/'V2'/m['file'],m,out/'full_assets')
    if not full.state()['version']:
        full.approve('V2',vf['manifest_hash'],'automated_workflow_test_NOT_human_review');full.publish('V2',None,vf['manifest_hash'])
    write(out/'V2_full_stage.json',vf)
    def vectors(store):
        rows=store.db.execute("SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version='V2' AND a.kind='text_embedding'").fetchall()
        return {r['node_id']:(r['input_hash'],read_value(r)['embedding']) for r in rows}
    x,y=vectors(db),vectors(full)
    check('增量和独立全量V2拥有相同文本向量成员',x.keys()==y.keys())
    errors=[];cosines=[]
    for k in x:
        check(k+' 输入及依赖指纹一致',x[k][0]==y[k][0])
        errors.append(float(np.max(np.abs(np.asarray(x[k][1])-np.asarray(y[k][1])))))
        av=np.asarray(x[k][1]);bv=np.asarray(y[k][1]);cosines.append(float(av@bv/(np.linalg.norm(av)*np.linalg.norm(bv))))
    # Retain the initially failed strict component-wise comparison. External API
    # responses are not rewritten or replaced to force bitwise equivalence.
    numeric_comparison=dict(initial_max_abs_tolerance=1e-5,initial_componentwise_check_passed=max(errors)<1e-5,
        observed_max_abs_error=max(errors),minimum_pairwise_cosine=min(cosines),
        interpretation='Numerical variation reported separately; functional checks concern inputs, membership and actual evidence rankings')
    # Query-role vectors can be shared: this comparison isolates corpus rebuild.
    full.embedder=embedder
    full_rows=[]
    for q in questions:full_rows.append(dict(question_id=q['id'],**full.query(q['query'],5,'hybrid')))
    write(out/'05_full_V2_hybrid_queries.json',full_rows)
    actual=[r for r in after if r['retrieval_mode']=='hybrid']
    check('增量和全量V2的混合检索Top5顺序一致',[[e['node_id'] for e in r['evidence']] for r in actual]==[[e['node_id'] for e in r['evidence']] for r in full_rows])
    full.close()
    for a in a1+a2:check(a['active_version']+' '+a['question_id']+' 千问引文存在',not a['validation_errors'],a['validation_errors'])
    old=next(a for a in a1 if a['question_id']=='S16');new=next(a for a in a2 if a['question_id']=='S16')
    check('语义接入后V1仍不编造新编号',old['raw_answer']['status']=='insufficient_evidence' and 'DEMO-ROPE-002' not in old['raw_answer']['answer'])
    check('V2发布后千问使用新增编号',new['raw_answer']['status']=='answered' and 'DEMO-ROPE-002' in new['raw_answer']['answer'])
    for a in a1+a2:
        if a['question_id']=='S01':check(a['active_version']+' 语义改写问题可由千问作答',a['raw_answer']['status']=='answered')
    # Revocation also filters embeddings whose numbered-list context uses a node.
    copy=SemanticStore(out/'revoke_test.sqlite',embedder);db.db.backup(copy.db)
    copy.revoke('p131-text-y296-x72','automated_test')
    revoked=copy.query(questions[-1]['query'],5,'hybrid')
    check('撤销正文后语义通道不返回该正文',all(e['node_id']!='p131-text-y296-x72' for e in revoked['evidence']))
    copy.close()
    metrics=[]
    for version,rows in [('V1',before),('V2',after)]:
        for group in ['all','paraphrase']:
            for mode in ['lexical','semantic','hybrid']:
                evaluated=[]
                for q in questions:
                    if group!='all' and q['group']!=group:continue
                    if version=='V1' and q.get('V1_no_answer'):continue
                    row=next(r for r in rows if r['question_id']==q['id'] and r['retrieval_mode']==mode)
                    matches=[i for i,e in enumerate(row['evidence'],1) if e['node_id'] in q['relevant']]
                    evaluated.append(dict(id=q['id'],hit1=bool(matches and min(matches)==1),hit5=bool(matches),rr5=1/min(matches) if matches else 0))
                metrics.append(dict(version=version,group=group,mode=mode,n=len(evaluated),
                    hit_at_1=sum(x['hit1'] for x in evaluated)/len(evaluated),hit_at_5=sum(x['hit5'] for x in evaluated)/len(evaluated),
                    MRR_at_5=sum(x['rr5'] for x in evaluated)/len(evaluated),per_question=evaluated))
    responses=[]
    for folder in ['embedding_calls','full_embedding_calls']:
        for p in (out/folder).glob('*_raw_response.json'):
            raw=read(p);responses.append(dict(folder=folder,request_id=raw.get('request_id'),tokens=raw.get('usage',{}).get('total_tokens',0)))
    report=dict(status='PASS_FUNCTIONAL_WITH_NUMERIC_VARIATION' if max(errors)>=1e-5 else 'PASS',checks=checks,metrics=metrics,V1_stats=v1['stats'],V2_stats=v2['stats'],
        embedding_config=EMBED_CONFIG,independent_full_vector_max_abs_error=max(errors),
        numerical_comparison=numeric_comparison,
        embedding_requests=responses,embedding_tokens=sum(x['tokens'] for x in responses),qwen_answers=a1+a2,
        scope='16 fixed development questions, not blind acceptance; baseline uses a small hand-written bilingual glossary; dense text only, no visual embeddings or learned reranker')
    write(out/'semantic_validation_report.json',report);export(out,report,before,after)
    db.close();print(json.dumps(dict(output=str(out),status=report['status'],checks=len(checks),vector_reused=len(reused),vector_created=len(changed),
        metrics=[{k:v for k,v in m.items() if k!='per_question'} for m in metrics]),ensure_ascii=False),flush=True)

def read_value(row):return json.loads(row['value'])
def export(out,r,before,after):
    esc=html.escape
    mode_names=dict(lexical='关键词（原基线）',semantic='纯文本语义',hybrid='关键词＋语义融合')
    table=''.join(f"<tr><td>{m['version']}</td><td>{'全部可回答题' if m['group']=='all' else '12个改写问题'}</td><td>{mode_names[m['mode']]}</td><td>{m['n']}</td><td>{m['hit_at_1']:.1%}</td><td>{m['hit_at_5']:.1%}</td><td>{m['MRR_at_5']:.3f}</td></tr>" for m in r['metrics'])
    qs=read(out/'questions_frozen.json');examples=[]
    # Display every question, not just improvements.
    for q in qs:
        columns=[]
        for mode in ['lexical','semantic','hybrid']:
            row=next(x for x in after if x['question_id']==q['id'] and x['retrieval_mode']==mode)
            evidence=''.join(f"<li>{'✓ ' if e['node_id'] in q['relevant'] else ''}<a href='V2/{esc(next((out/'V2').glob('*.pdf')).name)}#page={e['package_pdf_page']}'>原PDF P{e['source_pdf_page']}</a> {esc(e['excerpt'][:220])}</li>" for e in row['evidence'])
            columns.append(f"<article><h4>{mode_names[mode]}</h4><ol>{evidence or '<li>未召回证据</li>'}</ol></article>")
        examples.append(f"<section><h3>{esc(q['id'])} {esc(q['query'])}</h3><div class='three'>{''.join(columns)}</div></section>")
    answers=''.join(f"<article><h3>{a['active_version']} {a['question_id']}</h3><p>{esc(a['raw_answer']['answer'])}</p><p>状态：{esc(a['raw_answer']['status'])}；逐字引文校验：{'通过' if not a['validation_errors'] else '需检查'}</p></article>" for a in r['qwen_answers'])
    checks=''.join(f"<li>{'通过' if c['passed'] else '失败'}：{esc(c['name'])}</li>" for c in r['checks'])
    stats=r['V2_stats']
    page=f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>文本语义检索与知识更新对照</title>
<style>body{{font-family:Arial,'Microsoft YaHei';max-width:1450px;margin:30px auto;padding:0 24px;color:#243145;line-height:1.7}}h1,h2{{color:#163c60}}table{{border-collapse:collapse;width:100%;margin:20px 0}}td,th{{border:1px solid #cad4df;padding:9px}}th{{background:#edf2f7}}.three{{display:grid;grid-template-columns:repeat(3,1fr);gap:20px}}article{{min-width:0;overflow-wrap:anywhere}}section{{border-top:1px solid #ccd5e0;margin-top:25px}}a{{color:#145c96}}@media(max-width:900px){{.three{{grid-template-columns:1fr}}}}</style>
<h1>真实文本语义检索与版本更新验证</h1><p>向量模型：text-embedding-v4，1024维。三个通道使用同一资料、版本、撤销规则与问题集；语义通道直接编码原始中文问题，不使用人工翻译答案。</p>
<h2>检索对照</h2><p>Hit@1／Hit@5表示前1／5条是否包含预先标注的相关内容节点，MRR@5反映首个相关节点的名次；不是回答准确率，也不是完整证据覆盖率。V1的无答案字段题不计入可回答题分母。</p>
<table><tr><th>版本</th><th>题组</th><th>检索方式</th><th>题数</th><th>Hit@1</th><th>Hit@5</th><th>MRR@5</th></tr>{table}</table>
<p>本轮仅16个已知开发问题（其中12个中文改写问题），不是独立盲测。基线只带少量固定中英词表，语义模型的收益包含跨语言匹配能力，不能推广为对所有关键词系统的普遍提升。未做图片向量检索、模型重排或完整文档路由。</p>
<h2>真实向量的增量更新</h2><p>V2共{stats['text_vectors']}份文本向量，复用{len(stats['embedding_reused'])}份、重新生成{len(stats['embedding_created'])}份。向量绑定实际文字索引及列表上下文依赖，待发布向量不会进入旧版查询。独立全量V2重新调用嵌入API；与增量向量最大绝对差为{r['independent_full_vector_max_abs_error']:.3g}，最小配对余弦为{r['numerical_comparison']['minimum_pairwise_cosine']:.9f}。初始逐分量1e-5容差检查{'通过' if r['numerical_comparison']['initial_componentwise_check_passed'] else '未通过，原始失败记录保留'}；功能检查分别核对输入、成员与实际证据排序，不宣称向量逐值相同。</p>
<h2>千问答案变化</h2>{answers}<h2>全部问题的V2检索证据对照</h2>{''.join(examples)}<h2>机制检查</h2><ul>{checks}</ul><p><a href='semantic_validation_report.json'>完整结果</a> · <a href='V2_stage.json'>V2索引重算与复用</a> · <a href='questions_frozen.json'>预先固定的问题与证据标注</a></p></html>"""
    (out/'index.html').write_text(page,encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'outputs/dynamic_kb_semantic_validation_20261103'/datetime.now().strftime('run_%Y%m%d_%H%M%S'))
    p.add_argument('--allow-api-call',action='store_true');a=p.parse_args();run(a.output,a.allow_api_call)
