"""Run actual V1/V2 ingestion; expected fixture changes are read only afterwards."""
from __future__ import annotations
import argparse,html,json,shutil,sys,time
from datetime import datetime
from pathlib import Path
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamic_kb_demo.core import Store,read,write,digest

ROOT=Path(__file__).resolve().parents[1]
FIXTURES=ROOT/'datasets/dynamic_kb_demo_materials_v1'

def run(out):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    for v in ['V1','V2']:
        m=read(FIXTURES/v/'document_manifest.json');(out/v).mkdir()
        shutil.copy2(FIXTURES/v/m['file'],out/v/m['file'])
        shutil.copy2(FIXTURES/v/'document_manifest.json',out/v/'document_manifest.json')
    db=Store(out/'knowledge.sqlite');checks=[];timeline=[]
    def check(name,condition,detail=None):
        checks.append(dict(name=name,passed=bool(condition),detail=detail))
        write(out/'checks_in_progress.json',checks)
        if not condition:raise AssertionError(name+': '+str(detail))
    def stage(version,base=None):
        m=read(out/version/'document_manifest.json')
        return db.stage(out/version/m['file'],m,out/'assets',base)
    def results(label):
        questions=read(FIXTURES/'test_questions.json')
        rows=[dict(question_id=q['id'],**db.query(q['query'],5)) for q in questions]
        write(out/f'{label}.json',rows);return rows
    v1=stage('V1');write(out/'V1_stage.json',v1)
    check('staged V1 is not queryable',db.state()['version'] is None)
    blocked=False
    try:db.publish('V1',None,v1['manifest_hash'])
    except ValueError:blocked=True
    check('publication without review rejected',blocked)
    db.approve('V1',v1['manifest_hash'],'automated_test_harness_NOT_human_review')
    db.publish('V1',None,v1['manifest_hash']);before=results('01_V1_published_queries')
    check('V1 does not invent new V2 fields',before[3]['status']=='INSUFFICIENT_EVIDENCE')
    timeline.append(dict(step='发布V1',version='V1',generation=1,review='自动测试审批，非人工内容审核'))
    v2=stage('V2','V1');write(out/'V2_stage.json',v2)
    waiting=results('02_V2_pending_queries')
    check('pending V2 does not leak into online queries',before==waiting)
    timeline.append(dict(step='暂存V2',visible_version=db.state()['version'],state=v2['state']))
    bad=False
    try:db.approve('V2','stale-manifest','automated_test')
    except ValueError:bad=True
    check('stale review hash rejected',bad)
    db.approve('V2',v2['manifest_hash'],'automated_test_harness_NOT_human_review')
    still_old=results('03_V2_approved_not_published_queries')
    check('approval alone does not publish V2',still_old==before)
    db.publish('V2','V1',v2['manifest_hash']);after=results('04_V2_published_queries')
    check('V2 publication increments generation',db.state()==dict(singleton=1,version='V2',generation=2))
    field_nodes=[e for e in after[3]['evidence'] if 'DEMO-ROPE-002' in e['excerpt']]
    check('published V2 new record fields can be retrieved',bool(field_nodes),[e['node_id'] for e in field_nodes])
    image_nodes=[e for e in after[4]['evidence'] if e['kind']=='image' and e['source_pdf_page']==128]
    check('changed figure returns image and original media source',bool(image_nodes) and image_nodes[0]['media_origin_source_page']==124)
    timeline.append(dict(step='审核并发布V2',version='V2',generation=2))
    # Expected fixture positions and evaluation labels enter only after ingestion,
    # alignment, cache lookup and queries have completed.
    expected=read(FIXTURES/'changes.json')
    modified=[x for x in v2['stats']['changes'] if x['change']=='modified']
    unexpected=[x for x in v2['stats']['changes'] if x['change'] in ('added','deleted')]
    check('change detector finds only source pages 128 and 131',{x['source_page'] for x in modified}=={x['source_pdf_page'] for x in expected},modified)
    check('same-position objects aligned without add/delete',not unexpected,unexpected)
    check('actual unchanged artifacts are reused',len(v2['stats']['reused'])>0)
    check('new image descriptor computed',any(x['kind']=='image_descriptor' for x in v2['stats']['created']))
    check('dependent chapter and document cards recomputed',all(any(x['kind']==kind for x in v2['stats']['created']) for kind in ('chapter_card','document_card')))
    # An independently built V2 has no access to V1 artifacts.
    full=Store(out/'V2_full_rebuild.sqlite');m=read(out/'V2/document_manifest.json')
    rebuilt=full.stage(out/'V2'/m['file'],m,out/'full_assets')
    full.approve('V2',rebuilt['manifest_hash'],'automated_test_harness_NOT_human_review');full.publish('V2',None,rebuilt['manifest_hash'])
    write(out/'V2_full_rebuild_stage.json',rebuilt)
    def canonical(store,version):
        rows=store.db.execute('SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version=? ORDER BY a.node_id,a.kind',(version,)).fetchall()
        return [(r['node_id'],r['kind'],r['input_hash'],json.loads(r['value'])) for r in rows]
    check('incremental and full V2 artifacts are identical',canonical(db,'V2')==canonical(full,'V2'))
    def evidence_signature(rows):
        return [(r['question_id'],r['status'],[(e['node_id'],e['excerpt'],e['source_pdf_page'],e['package_pdf_page'],e['source_type']) for e in r['evidence']]) for r in rows]
    full_queries=[dict(question_id=q['id'],**full.query(q['query'],5)) for q in read(FIXTURES/'test_questions.json')]
    write(out/'05_V2_full_rebuild_queries.json',full_queries)
    check('incremental and full V2 evidence rankings are identical',evidence_signature(after)==evidence_signature(full_queries))
    full.close()
    # Test revocation on a separate copy, preserving the demonstration V2.
    db.db.commit();rev=Store(out/'revocation_test.sqlite');db.db.backup(rev.db)
    target=field_nodes[0]['node_id'];rev.revoke(target,'automated revocation check')
    revoked_query=rev.query('DEMO-ROPE-002 record_id document_version')
    write(out/'06_revocation_query.json',revoked_query)
    check('immediate revocation prevents affected record retrieval',all(e['node_id']!=target for e in revoked_query['evidence']) and revoked_query['status']=='INSUFFICIENT_EVIDENCE')
    rev.close()
    # Development questions only; not a blind retrieval benchmark.
    question_metrics=[]
    for label,queries in [('V1',before),('V2',after)]:
        for q,row in zip(read(FIXTURES/'test_questions.json'),queries):
            no_answer=q['id']=='Q04' and label=='V1'
            hit=not no_answer and bool({e['source_pdf_page'] for e in row['evidence']} & set(q['source_pdf_pages']))
            question_metrics.append(dict(version=label,question_id=q['id'],hit_at_5=None if no_answer else hit,
                correct_no_answer=row['status']=='INSUFFICIENT_EVIDENCE' if no_answer else None))
    write(out/'development_question_results.json',question_metrics)
    report=dict(status='PASS',checks=checks,timeline=timeline,V1=v1['stats'],V2=v2['stats'],full_V2=rebuilt['stats'],
        development_questions=question_metrics,scope=dict(api_calls=0,semantic_embedding=False,learned_reranker=False,
            OCR=False,image_retrieval=False,query_mode='BM25 + small explicit Chinese-English glossary; original evidence excerpts',
            cards='deterministic extractive cards; stored for dependencies, not hierarchical routing',
            matching='controlled same-layout PDF objects; uncertain matches require review',
            review='automated workflow test approval, not human technical-content approval'))
    write(out/'test_report.json',report)
    export_html(out,report,before,after)
    db.close();print(json.dumps(dict(output=str(out),checks=len(checks),passed=True,reused=len(v2['stats']['reused']),created=len(v2['stats']['created'])),ensure_ascii=False),flush=True)
    return out

def export_html(out,report,before,after):
    esc=html.escape
    def href(path):
        return esc(Path(path).resolve().relative_to(out).as_posix())
    def show(query):
        if not query['evidence']:return '<p>当前有效版本中未找到所需字段。</p>'
        items=[]
        for e in query['evidence'][:3]:
            image=f"<img src='{href(e['image'])}'>" if e.get('image') else ''
            items.append(f"<details open><summary>{esc(e['kind'])} · 原PDF P{e['source_pdf_page']} · {esc(e['source_type'])}</summary><p>{esc(e['excerpt'])}</p>{image}<a href='{href(e['pdf'])}#page={e['package_pdf_page']}'>打开该版本PDF第{e['package_pdf_page']}页</a></details>")
        return ''.join(items)
    changes=''.join(f"<tr><td>{esc(c['node_id'])}</td><td>{esc(c['kind'])}</td><td>{c['source_page']}</td><td>{esc(c['change'])}</td></tr>" for c in report['V2']['changes'] if c['change']!='unchanged')
    types=''.join(f"<tr><td>{esc(k)}</td><td>{v['reused']}</td><td>{v['created']}</td></tr>" for k,v in report['V2']['reuse_by_type'].items())
    cases=''.join(f"<section><h3>{esc(a['question_id'])} {esc(a['query'])}</h3><div class='pair'><article><h4>V1已发布</h4>{show(a)}</article><article><h4>V2已发布</h4>{show(b)}</article></div></section>" for a,b in zip(before,after))
    names={
        'staged V1 is not queryable':'暂存V1不会提前进入查询',
        'publication without review rejected':'未审核的发布请求被拒绝',
        'V1 does not invent new V2 fields':'V1不返回仅V2具有的新字段',
        'pending V2 does not leak into online queries':'V2暂存时在线仍使用V1',
        'stale review hash rejected':'过期内容清单不能用于审批',
        'approval alone does not publish V2':'审批通过但未发布时仍使用V1',
        'V2 publication increments generation':'发布V2后版本代次正确递增',
        'published V2 new record fields can be retrieved':'发布后能检索V2新记录字段',
        'changed figure returns image and original media source':'替换图及图片原始出处正确返回',
        'change detector finds only source pages 128 and 131':'自动识别的变化仅位于预期两页',
        'same-position objects aligned without add/delete':'同位内容保持身份，未被误判为新增或删除',
        'actual unchanged artifacts are reused':'未受影响的派生对象实际复用',
        'new image descriptor computed':'变化图片的本地特征实际重算',
        'dependent chapter and document cards recomputed':'受影响的章节与文档卡片实际重算',
        'incremental and full V2 artifacts are identical':'V2增量与独立全量处理的派生对象一致',
        'incremental and full V2 evidence rankings are identical':'V2增量与独立全量处理的本组证据排序一致',
        'immediate revocation prevents affected record retrieval':'即时撤销后不再返回受影响记录',
    }
    check_html=''.join(f"<li>{'通过' if c['passed'] else '失败'}：{esc(names.get(c['name'],c['name']))}</li>" for c in report['checks'])
    page=f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>动态知识库更新流程测试</title>
<style>body{{font-family:Arial,'Microsoft YaHei';max-width:1280px;margin:30px auto;padding:0 20px;color:#243145;line-height:1.65}}h1,h2,h3{{color:#172e4a}}table{{border-collapse:collapse;width:100%;margin:16px 0}}td,th{{border:1px solid #cdd4de;padding:9px;text-align:left;overflow-wrap:anywhere}}th{{background:#edf2f7}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}article{{min-width:0}}section{{border-top:1px solid #ddd;margin-top:28px}}details{{margin:12px 0;padding:12px;background:#f7f9fb}}details p{{white-space:pre-wrap;overflow-wrap:anywhere}}img{{max-width:100%;max-height:360px}}a{{color:#145ba1}}@media(max-width:800px){{.pair{{grid-template-columns:1fr}}}}</style>
<h1>动态知识库增量更新流程测试</h1><p>真实PDF解析 → V1发布 → V2暂存 → 模拟审核 → V2发布 → 与V2全量处理对照。</p>
<p><b>本轮为本地更新机制与关键词证据检索测试。</b>未调用千问，未接入语义向量、学习型重排、OCR、图片相似检索或完整层级路由。图片作为实际提取的证据随文字检索返回。审批由测试程序模拟，不代表完成了人工内容审核。</p>
<h2>流程结果</h2><p>{len(report['checks'])}项机制检查通过。V2发布前始终查询V1；发布后查询V2。V2增量处理与独立全量处理的派生对象及本组问题证据排序一致。</p>
<h2>实际变化对象</h2><table><tr><th>稳定标识</th><th>类型</th><th>原PDF物理页</th><th>变化</th></tr>{changes}</table>
<h2>派生对象重算与复用</h2><table><tr><th>派生类型</th><th>复用</th><th>新算</th></tr>{types}</table>
<p>V2共{report['V2']['total_artifacts']}个派生对象，复用{len(report['V2']['reused'])}个，新算{len(report['V2']['created'])}个。此处为实际本地分词索引、低分辨率图片特征和摘录卡片，不是大模型向量的节省量。PDF仍整份重新解析，复用发生在后续派生对象层。</p>
<p>派生阶段：增量{report['V2']['artifact_seconds']:.4f}秒，全量{report['full_V2']['artifact_seconds']:.4f}秒。微型样例受磁盘、缓存和运行次序影响，不据此宣称生产环境加速比例。</p>
<h2>修改前后同题证据对照</h2><p>以下7题是已知开发样例，展示原文证据，不是模型生成的中文答案，也不是独立验收准确率。</p>{cases}
<h2>机制核验</h2><ul>{check_html}</ul><p><a href='test_report.json'>完整机器记录</a> · <a href='V2_stage.json'>V2差异及缓存对象</a> · <a href='development_question_results.json'>开发题证据命中记录</a></p></html>"""
    (out/'index.html').write_text(page,encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'outputs/dynamic_kb_update_demo_20261102'/datetime.now().strftime('run_%Y%m%d_%H%M%S'))
    run(p.parse_args().output)
