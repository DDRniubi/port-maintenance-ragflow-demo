"""Live V1 -> pending V2 -> published V2 Qwen answer validation."""
from __future__ import annotations
import argparse,html,json,shutil,sys
from datetime import datetime
from pathlib import Path
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamic_kb_demo.core import Store,read,write,digest
from dynamic_kb_demo.qwen_answer import generate,prepare

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'datasets/dynamic_kb_demo_materials_v1'

def run(out,allow,model='qwen-plus'):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    questions=read(FIX/'test_questions.json')
    db=Store(out/'knowledge.sqlite');api_dir=out/'qwen_calls'
    def stage(v,base=None):
        path=out/v;path.mkdir(exist_ok=True);m=read(FIX/v/'document_manifest.json')
        shutil.copy2(FIX/v/m['file'],path/m['file']);shutil.copy2(FIX/v/'document_manifest.json',path/'document_manifest.json')
        return db.stage(path/m['file'],m,out/'assets',base)
    if not db.state()['version']:
        v=stage('V1');db.approve('V1',v['manifest_hash'],'automated_test_NOT_human_review');db.publish('V1',None,v['manifest_hash'])
    def snapshots(label):
        p=out/(label+'_retrieval.json')
        if p.exists():return read(p)
        rows=[dict(question_id=q['id'],**db.query(q['query'],5)) for q in questions]
        write(p,rows);return rows
    def answer_batch(label,rows):
        output=[]
        for row in rows:
            answer=generate(row,api_dir,allow,model)
            output.append(dict(question_id=row['question_id'],**answer))
            write(out/(label+'_answers.json'),output)
            print(f"{label} {row['question_id']}: {answer['raw_answer']['status']}; citation_errors={len(answer['validation_errors'])}; cache={answer['cache_hit']}",flush=True)
        return output
    before=snapshots('01_V1_published')
    if any(x['version']!='V1' for x in before):raise ValueError('V1 snapshot invalid')
    if not allow:
        write(out/'request_plan.json',dict(model=model,new_calls_expected=14,questions=7,stages=['V1','V2'],
            paid_api_allowed=False,prompts=[prepare(x,model)[0] for x in before]))
        db.close();print('Prepared V1; use --allow-api-call to execute authorized calls',flush=True);return
    answers1=answer_batch('01_V1_published',before)
    if not db.db.execute("SELECT 1 FROM versions WHERE id='V2'").fetchone():
        staged=stage('V2','V1');write(out/'V2_stage.json',staged)
    if db.state()['version']=='V1':
        pending=db.query(questions[3]['query'],5)
        pending_answer=generate(pending,api_dir,allow,model)
        write(out/'02_V2_pending_answer.json',pending_answer)
        assert pending['version']=='V1' and pending_answer['cache_key']==answers1[3]['cache_key']
        v=db.version('V2')
        if v['state']=='REVIEW_REQUIRED':db.approve('V2',v['manifest_hash'],'automated_test_NOT_human_review')
        approved=db.query(questions[3]['query'],5)
        approved_answer=generate(approved,api_dir,allow,model)
        write(out/'03_V2_approved_answer.json',approved_answer)
        assert approved_answer['cache_key']==answers1[3]['cache_key']
        db.publish('V2','V1',v['manifest_hash'])
    after=snapshots('04_V2_published')
    assert all(x['version']=='V2' for x in after)
    answers2=answer_batch('04_V2_published',after)
    checks=[]
    def check(name,passed,detail=None):checks.append(dict(name=name,passed=bool(passed),detail=detail))
    for label,answers in [('V1',answers1),('V2',answers2)]:
        for a in answers:
            check(label+' '+a['question_id']+' 引用ID及逐字引文校验',not a['validation_errors'],a['validation_errors'])
            expected_status='insufficient_evidence' if label=='V1' and a['question_id']=='Q04' else 'answered'
            check(label+' '+a['question_id']+' 有证据回答与无证据拒答检查',a['raw_answer']['status']==expected_status,a['raw_answer']['status'])
    a=answers1[3]['raw_answer'];b=answers2[3]['raw_answer']
    check('V1不编造V2新字段',a['status']=='insufficient_evidence' and 'DEMO-ROPE-002' not in a['answer'])
    check('V2回答使用新增记录编号',b['status']=='answered' and 'DEMO-ROPE-002' in b['answer'] and 'V2' in b['answer'])
    check('V2对模拟修订作出明确区分',bool(__import__('re').search('演示|模拟',b['answer'])))
    check('发布前仍使用V1答案缓存',read(out/'02_V2_pending_answer.json')['cache_key']==answers1[3]['cache_key'])
    check('审批但未发布时仍使用V1答案',read(out/'03_V2_approved_answer.json')['cache_key']==answers1[3]['cache_key'])
    check('发布后答案缓存键随版本变化',answers1[3]['cache_key']!=answers2[3]['cache_key'])
    for label,answers in [('V1',answers1),('V2',answers2)]:
        fig=answers[4];cited={x['id'] for x in fig['raw_answer']['citations']}
        used=[e for e in fig['evidence'] if e['id'] in cited]
        check(label+' 图8-4回答引用当前图注',any(e['source_pdf_page']==128 and e['kind'] in ('caption','image') for e in used))
    text=answers2[4]['raw_answer']['answer']
    check('V2图片区分替换来源与出现位置','124' in text and bool(__import__('re').search('演示|模拟|替换|替图',text)),text)
    unique={x['cache_key']:x for x in answers1+answers2}
    totals={k:sum(x['usage'].get(k,0) for x in unique.values()) for k in ['prompt_tokens','completion_tokens','total_tokens']}
    report=dict(status='PASS' if all(x['passed'] for x in checks) else 'REVIEW_REQUIRED',checks=checks,
        model=model,unique_successful_api_calls=len(unique),usage=totals,V1_answers=answers1,V2_answers=answers2,
        source_mode='Live retrieval per publication stage; Qwen raw JSON answers with verbatim quote validation',
        automatic_quote_check_is_not_full_semantic_grounding=True,independent_accuracy_benchmark=False,
        images_sent_to_qwen=False,scope='Qwen uses retrieved text/captions, not original-image recognition; no semantic/image vector retrieval added')
    write(out/'qwen_validation_report.json',report)
    export(out,report)
    db.close();print(json.dumps(dict(output=str(out),status=report['status'],checks=len(checks),calls=len(unique),usage=totals),ensure_ascii=False),flush=True)

def export(out,r):
    esc=html.escape
    def cell(a):
        citations=''.join(f"<li>{esc(c['id'])}：{esc(c['quote'])}</li>" for c in a['raw_answer'].get('citations',[]))
        links=[]
        for e in a['evidence']:
            if e['id'] not in {c['id'] for c in a['raw_answer'].get('citations',[])}:continue
            version=a['active_version'];filename=next((out/version).glob('*.pdf')).name
            links.append(f"<a href='{version}/{esc(filename)}#page={e['package_pdf_page']}'>{esc(e['id'])}：{version}第{e['package_pdf_page']}页，原PDF P{e['source_pdf_page']}</a>")
        return f"<p><b>{esc(a['raw_answer']['status'])}</b> · {esc(a['model_returned'] or a['model_requested'])}</p><p class='answer'>{esc(a['raw_answer']['answer'])}</p><ul>{citations}</ul><p>{'<br>'.join(links)}</p>"
    blocks=[]
    for a,b in zip(r['V1_answers'],r['V2_answers']):
        blocks.append(f"<section><h2>{esc(a['question_id'])} {esc(a['question'])}</h2><div class='pair'><article><h3>V1已发布时</h3>{cell(a)}</article><article><h3>V2发布后</h3>{cell(b)}</article></div></section>")
    checks=''.join(f"<li>{'通过' if c['passed'] else '需检查'}：{esc(c['name'])}</li>" for c in r['checks'])
    page=f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>千问答案随知识版本变化验证</title>
<style>body{{font-family:Arial,'Microsoft YaHei';max-width:1280px;margin:32px auto;padding:0 24px;line-height:1.75;color:#243145}}h1,h2{{color:#163c60}}section{{border-top:1px solid #ccd5e0;margin-top:30px}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:30px}}article{{min-width:0}}.answer{{white-space:pre-wrap;font-size:17px}}li{{overflow-wrap:anywhere}}a{{color:#165d97}}@media(max-width:800px){{.pair{{grid-template-columns:1fr}}}}</style>
<h1>千问答案随知识版本变化验证</h1><p>V1发布并查询 → V2暂存（仍用V1）→ 模拟审批（仍用V1）→ 发布V2并查询。下列答案均为真实API返回，没有使用人工编写的兜底答案。</p>
<p>模型：{esc(r['model'])}；成功调用{r['unique_successful_api_calls']}次；合计{r['usage']['total_tokens']} Token。测试状态：{esc(r['status'])}。</p>
<p>先查看Q04：旧版缺少字段，新版回答演示记录编号。再查看Q05：替换图的原始来源与当前出现位置。系统提示词和检索证据均随请求保存，可核对模型实际收到什么。</p>
<p>本轮只传检索文字、图注和来源信息，未让千问重新识别图片。逐字引用校验只能确认引文存在，仍需检查中文回答是否忠实表达证据。7题是开发样例，不代表独立验收准确率。</p>
{''.join(blocks)}<h2>机制与引用检查</h2><ul>{checks}</ul><p><a href='qwen_validation_report.json'>完整测试结果</a> · <a href='V2_stage.json'>V2变化和复用记录</a></p></html>"""
    (out/'index.html').write_text(page,encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'outputs/dynamic_kb_qwen_validation_20261103'/datetime.now().strftime('run_%Y%m%d_%H%M%S'))
    p.add_argument('--model',default='qwen-plus');p.add_argument('--allow-api-call',action='store_true');a=p.parse_args()
    run(a.output,a.allow_api_call,a.model)
