"""Local development evaluation; no generated or fabricated model answers."""
import json
import math
from pathlib import Path
from .core import now, read, write
from .hierarchical import Hierarchical, DATA, feedback_gate, lexical_rank
from .workbench import Workbench


def feedback_experiment(weight=.2):
    if not math.isfinite(weight) or not 0<=weight<=2:raise ValueError('反馈权重须为 0–2')
    question='wire rope inspection records signed dated reports'
    candidates=[dict(id='manual-test',text='Wire rope inspection records: signed and dated reports shall be kept for the life of the rope.'),
                dict(id='feedback-test',text='Wire rope inspection records signed dated reports. DEMO ONLY: distinguish public manual requirements from demonstration record fields.')]
    ranks={r['id']:r for r in lexical_rank(question,candidates)}
    scenarios=[('适用反馈',dict(question=question,device='wire_rope'),True,'wire_rope','R-current',True,True),
               ('其他设备',dict(question=question,device='crane'),True,'wire_rope','R-current',False,False),
               ('原文已更新',dict(question=question,device='wire_rope'),False,'wire_rope','R-current',False,False),
               ('版本不匹配',dict(question=question,device='wire_rope',target_revision='R-old'),True,'wire_rope','R-current',False,False),
               ('问题无关',dict(question='electrical motor overheating circuit protection',device='wire_rope'),True,'wire_rope','R-current',False,False),
               ('范围未登记',dict(question=question),True,'wire_rope','R-current',True,False)]
    rows=[]
    for label,scope,valid,device,revision,expected,expected_boost in scenarios:
        eligible,boost,reason=feedback_gate(scope,question,device,valid,revision)
        r=ranks['feedback-test']['relevance'];baseline=r if eligible else None
        final=round(r*(1+weight if boost else 1),6) if eligible else None
        rows.append(dict(label=label,eligible=eligible,boost=boost,reason=reason,relevance=r,lambda_zero=baseline,
            weighted=final,passed=eligible==expected and boost==expected_boost))
    threshold=.5
    unrelated=lexical_rank('motor overload electrical trip',[candidates[1]])
    low=unrelated[0]['relevance'] if unrelated else 0
    rows.append(dict(label='无关反馈不填满预留名额',eligible=low>=threshold,boost=False,relevance=low,lambda_zero=None,weighted=None,
                     reason='先检查相关性阈值，再计算加权；不强行填满预留名额',passed=low<threshold))
    return dict(notice='受控算法测试：临时测试候选，不写入正式知识库；分数由真实本地规则计算，不是模型返回分数。',
                question=question,weight=weight,manual_relevance=ranks['manual-test']['relevance'],rows=rows,
                passed=all(r['passed'] for r in rows),formula='final = relevance × (1 + λ)，仅对通过范围和阈值的适用反馈生效')


def evaluate(workbench=None,save=True):
    h=Hierarchical(workbench or Workbench());cases=read(DATA/'questions.json');results=[];fingerprint=None
    for case in cases['examples']:
        r=h.retrieve(case,save=False)
        fingerprint=r['fingerprint']
        docs={e['document_id'] for e in r['evidence']}
        text=' '.join(e['text']+' '+' '.join(c['text'] for c in e['context']) for e in r['evidence']).lower()
        expected=set(case.get('expected_documents',[]))
        retrieved=bool(expected & docs) if expected else not r['evidence']
        phrase=any(t.lower() in text for t in case.get('expected_terms',[])) if case.get('expected_terms') else True
        scope_ok=all(e['document_id'] in r['scope']['document_ids'] for e in r['evidence'])
        results.append(dict(label=case['label'],question=case['question'],passed=retrieved and phrase and scope_ok,
            expected_documents=sorted(expected),actual_documents=sorted(docs),expected_terms=case.get('expected_terms',[]),
            phrase_hit=phrase,elapsed_ms=r['elapsed_ms'],evidence_ids=[e['id'] for e in r['evidence']]))
    experiment=feedback_experiment()
    report=dict(created_at=now(),fingerprint=fingerprint,notice=cases['notice'],ranker='local-bm25-coverage-rrf-rules-v1',model_api_calls=0,
                total=len(results),passed=sum(r['passed'] for r in results),cases=results,feedback=experiment,
                all_passed=all(r['passed'] for r in results) and experiment['passed'])
    if save:write(DATA/'evaluation_report.json',report)
    return report


if __name__=='__main__':
    report=evaluate()
    print(json.dumps(report,ensure_ascii=False,indent=2))
