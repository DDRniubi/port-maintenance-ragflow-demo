"""Exercise the presentation's real local HTTP workflow and evidence binding."""
from __future__ import annotations
import argparse,json,urllib.request,urllib.error
from pathlib import Path

def run(url,output,online=False):
    checks=[];token=None
    def request(path='/api/state',data=None):
        req=urllib.request.Request(url+path,data=None if data is None else json.dumps(data).encode(),
            headers={'Content-Type':'application/json','X-Demo-Token':token or ''})
        with urllib.request.urlopen(req,timeout=55) as response:return json.loads(response.read())
    def check(name,condition):
        checks.append(dict(name=name,passed=bool(condition)))
        if not condition:raise AssertionError(name)
    def act(action,**kwargs):return request('/api/action',dict(action=action,**kwargs))
    state=request();token=state['token'];state=act('reset')
    check('新一轮实际发布V1且没有暂存V2',state['active']['version']=='V1' and state['staged'] is None)
    state=act('query',preset='records',mode='cached');a=state['results'][-1]
    check('V1原说明回答有P131引用且使用真实缓存',a['version']=='V1' and a['cache_hit'] and any(e['source_pdf_page']==131 for e in a['evidence']))
    check('V1原说明包含报告签名或日期',any(x in a['answer'] for x in ['签名','签署','日期']))
    state=act('query',preset='new_fields',mode='cached')
    check('V1未提供新增编号',state['results'][-1]['status']=='insufficient_evidence')
    state=act('image_query',mode='cached')
    check('V1图片引用原照片页128',any(e.get('media_origin_source_page')==128 for e in state['results'][-1]['evidence']))
    try:act('publish');rejected=False
    except urllib.error.HTTPError as e:rejected=e.code==400
    check('未准备并确认的V2不能发布',rejected)
    state=act('stage')
    check('实际V2差异被识别',len(state['changes'])==3)
    check('准备V2后有效版本仍为V1',state['active']['version']=='V1' and state['staged']=='REVIEW_REQUIRED')
    check('文本54沿用2更新，图片5沿用1更新',state['reuse']==dict(text_reused=54,text_new=2,image_reused=5,image_new=1))
    state=act('query',preset='new_fields',mode='cached')
    check('V2待发布时查询仍不提供新增编号',state['results'][-1]['version']=='V1' and state['results'][-1]['status']=='insufficient_evidence')
    state=act('approve')
    check('确认但未发布仍是V1',state['active']['version']=='V1' and state['staged']=='READY')
    state=act('query',preset='records',mode='cached')
    check('确认后查询原说明仍为V1',state['results'][-1]['version']=='V1')
    state=act('publish')
    check('发布切换到V2及第二发布代次',state['active']['version']=='V2' and state['active']['generation']==2)
    state=act('query',preset='records',mode='cached');a=state['results'][-1]
    check('V2原位置查询新增字段',a['version']=='V2' and 'record_id' in a['answer'] and 'document_version' in a['answer'])
    state=act('query',preset='new_fields',mode='cached')
    check('V2新增编号可以实际查询',state['results'][-1]['version']=='V2' and 'DEMO-ROPE-002' in state['results'][-1]['answer'])
    state=act('image_query',mode='cached');a=state['results'][-1]
    check('V2图片出现页128而原始出处为124',any(e['source_pdf_page']==128 and e.get('media_origin_source_page')==124 for e in a['evidence']))
    check('缓存模式没有伪装成在线调用',all(not r['live_api'] and r['cache_hit'] for r in state['results']))
    if online:
        state=act('query',preset='new_fields',mode='online');a=state['results'][-1]
        check('在线模式真实调用新回答而不读取缓存',a['live_api'] and not a['cache_hit'] and 'DEMO-ROPE-002' in a['answer'])
    for source in state['sources']:
        with urllib.request.urlopen(url+source['url'],timeout=10) as response:head=response.read(5)
        check(source['version']+' PDF来源可以打开',head==b'%PDF-')
    for revision in state['revisions']:
        with urllib.request.urlopen(url+revision['image_url'],timeout=10) as response:head=response.read(8)
        check(revision['version']+' 参考图片可以打开',head==b'\x89PNG\r\n\x1a\n')
    for path in ['/','/app.js','/style.css','/guide']:
        with urllib.request.urlopen(url+path,timeout=10) as response:body=response.read()
        check(path+' 页面资源可访问',len(body)>100)
    last_session=state['session']
    safe_results=[dict(version=r['version'],preset=r['preset'],cache_hit=r['cache_hit'],live_api=r['live_api'],request_id=r['request_id']) for r in state['results']]
    state=act('reset')
    check('结束后新建独立V1记录且保留先前会话',state['active']['version']=='V1' and state['session']!=last_session)
    out=Path(output);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(status='PASS',checks=checks,completed_session=last_session,current_session=state['session'],results=safe_results,
        browser_visual_check='Not completed: Computer Use could not reliably determine the current browser URL; no browser bypass attempted.'),ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(status='PASS',checks=len(checks),output=str(out),current_version=state['active']['version']),ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8766');p.add_argument('--output',type=Path,required=True);p.add_argument('--online',action='store_true')
    a=p.parse_args();run(a.url,a.output,a.online)
