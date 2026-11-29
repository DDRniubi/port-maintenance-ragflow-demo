"""Generate source-bound answers from the current version; no secret logging."""
from __future__ import annotations
import json,os,re,time,urllib.request,urllib.error,base64,io
from pathlib import Path
from .core import digest,now,read,write,norm

ENDPOINT='https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions'
SYSTEM='''你负责从文档证据中摘录和翻译信息，回答当前问题，不进行额外运维判定。
按以下顺序处理：找出证据里已经写明的相关信息；直接用中文回答这些信息；给出逐字引文；最后确定status。
只使用本次请求的有效版本证据，不使用其他版本、之前对话或模型记忆。保持字段名、编号、图号和数值准确。
用户询问“列出了哪些”时，回答原文已列举的项目即可。不要自行增加“完整、全部、穷尽、结构化清单”的要求，不要因为原文含etc而说没有证据。
demo_revision也是当前请求提供的有效演示内容，可以回答它写明的字段，只需明确标注“演示修订”或“模拟内容”；不得因其不是官方修订而拒绝回答，也不得把模拟字段称为官方要求。
图像问题仅根据图注及来源说明，区分图片出现位置和图片原始出处，不声称已经看过图片。
只要证据支持问题所需信息，就直接回答并设status=answered；有部分信息也回答已知部分，说明缺失部分。
仅当证据为空或没有任何能回答该问题的依据时，设status=insufficient_evidence，说当前版本未提供，不猜测。
每个关键结论须有引用。citations只能使用给定证据ID；quote必须是该证据原文中连续的原句或短语，不得翻译或改写quote。
只返回JSON：{"status":"answered或insufficient_evidence","answer":"中文答案","citations":[{"id":"E1","quote":"逐字证据原文"}]}。'''

def prepare(snapshot,model='qwen-plus'):
    evidence=[dict(id=f'E{i}',node_id=e['node_id'],kind=e['kind'],text=e['excerpt'],
        source_type=e['source_type'],active_version=e['version'],source_pdf_page=e['source_pdf_page'],
        package_pdf_page=e['package_pdf_page'],media_origin_source_page=e.get('media_origin_source_page'))
        for i,e in enumerate(snapshot['evidence'],1)]
    for item,original in zip(evidence,snapshot['evidence']):
        for key in ('source_document_id','document_revision','feedback_scope','related_source_page'):
            if original.get(key) is not None:item[key]=original[key]
        if original.get('image_attached'):item['image_attached']=True
    user=dict(question=snapshot['query'],active_version=snapshot['version'],generation=snapshot['generation'],
              retrieval_status=snapshot['status'],evidence=evidence)
    if snapshot.get('scope_notice'):user['scope_notice']=snapshot['scope_notice']
    if 'quality_revision' in snapshot:user['quality_revision']=snapshot['quality_revision']
    if snapshot.get('citation_retry'):
        user['citation_retry']={'validation_errors':snapshot['citation_retry'],
            'instruction':'上一份回答的引文未通过检查。每条 quote 只摘取证据中的一个连续短句，不拼接、不省略中间句子、不翻译引文。需要多个位置时分成多条 citations。'}
    text=json.dumps(user,ensure_ascii=False)
    if len(text)>24000:raise ValueError('Evidence budget exceeded; no silent truncation')
    system=SYSTEM
    images=snapshot.get('vision_images',[])
    if images:
        system=system.replace('图像问题仅根据图注及来源说明，区分图片出现位置和图片原始出处，不声称已经看过图片。',
            '本次附带了真实图片。区分图片观察、资料原文要求和不确定之处，不根据相似外观自行作出安全处置判定。图像引用使用给定证据ID、type=image及observation，不虚构逐字图片引文；文字结论仍须逐字引用。')
        system+='\n图像引用格式为 {"id":"E1","type":"image","observation":"基于该图片的观察与不确定性"}；只能引用已实际附图的证据ID。'
    if snapshot.get('scope_notice'):
        system+='\n这是多来源资料检索。逐条说明资料身份、地域与版本；不同范围要求不能自动合并为现场操作标准。存在冲突时列出来源与差异，资料不足时明确缺失。'
    if any(e['source_type'] in ('user_feedback','user_revision') for e in evidence):
        system+='\nuser_feedback 是已确认的补充反馈，user_revision 是用户确认的演示资料修订；它们不是官方手册修订。只在当前问题和适用范围内采用，说明其身份。反馈包含有依据的纠正时，结合原文回答并引用实际采用的反馈证据。若存在未消解冲突，说明冲突，不把反馈身份当成正确性证明。'
    if snapshot.get('citation_retry'):
        system+='\n这是一轮引文校验重试。quote 优先使用证据中一段较短的连续原文；严禁将不相邻的原句拼接成一条 quote。'
    payload=dict(model=model,messages=[dict(role='system',content=system),dict(role='user',content=text)],
                 temperature=0,max_tokens=1100,response_format=dict(type='json_object'),enable_thinking=False)
    if images:
        from PIL import Image
        parts=[{'type':'text','text':text}]
        for picture in images[:4]:
            path=Path(picture['path'])
            with Image.open(path) as im:
                im=im.convert('RGB');im.thumbnail((1200,1200));buffer=io.BytesIO();im.save(buffer,format='JPEG',quality=85)
            parts.extend([{'type':'text','text':'图片身份：'+picture['id']},
                {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(buffer.getvalue()).decode()}}])
        payload['messages'][1]['content']=parts
    return payload,evidence

def validate(answer,evidence):
    errors=[];ids={e['id']:e for e in evidence}
    if answer.get('status') not in ['answered','insufficient_evidence']:errors.append('invalid_status')
    if not isinstance(answer.get('answer'),str) or not answer['answer'].strip():errors.append('empty_answer')
    cites=answer.get('citations')
    if not isinstance(cites,list):return ['citations_not_array']+errors
    for c in cites:
        if not isinstance(c,dict) or c.get('id') not in ids:errors.append('unknown_citation');continue
        if c.get('type')=='image':
            if ids[c['id']]['kind']!='image' or not ids[c['id']].get('image_attached') or not str(c.get('observation','')).strip():errors.append('invalid_image_citation')
            continue
        quote=c.get('quote','')
        if not isinstance(quote,str) or not quote.strip() or norm(quote) not in norm(ids[c['id']]['text']):errors.append('quote_not_in_evidence')
    if answer.get('status')=='answered' and not cites:errors.append('answered_without_citation')
    if not evidence and (answer.get('status')!='insufficient_evidence' or cites):errors.append('empty_context_not_respected')
    return errors

def generate(snapshot,directory,allow_api_call=False,model='qwen-plus'):
    from ragflow_comparison.client import load
    if load().get('answer_backend','ragflow')=='ragflow':
        from ragflow_comparison.llm import generate as ragflow_generate
        return ragflow_generate(snapshot,directory,allow_api_call,model)
    payload,evidence=prepare(snapshot,model);key=digest(payload);folder=Path(directory);folder.mkdir(parents=True,exist_ok=True)
    result_path=folder/(key+'.json')
    if result_path.exists():
        cached=read(result_path)
        if cached.get('completed'):
            if cached.get('validation_errors') and not snapshot.get('citation_retry'):
                return generate(dict(snapshot,citation_retry=cached['validation_errors']),directory,allow_api_call,model)
            return dict(cached,cache_hit=True)
    if not allow_api_call:raise PermissionError('Explicit --allow-api-call is required')
    secret=os.environ.get('DASHSCOPE_API_KEY','').strip()
    if not secret:raise RuntimeError('DASHSCOPE_API_KEY missing')
    request=urllib.request.Request(ENDPOINT,data=json.dumps(payload,ensure_ascii=False).encode(),
        headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'},method='POST')
    started=time.perf_counter()
    write(folder/(key+'_request.json'),dict(created_at=now(),request=payload,cache_key=key))
    try:
        with urllib.request.urlopen(request,timeout=90) as response:
            raw=json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        body=e.read().decode('utf-8','replace').replace(secret,'[REDACTED]')
        write(folder/(key+'_error.json'),dict(status=e.code,body=body,time=now()))
        raise RuntimeError(f'Qwen HTTP {e.code}; see sanitized error file') from None
    except (urllib.error.URLError,TimeoutError) as e:
        write(folder/(key+'_error.json'),dict(error=str(e).replace(secret,'[REDACTED]'),time=now()))
        raise RuntimeError('Qwen connection failed; no answer fabricated, see error file') from None
    write(folder/(key+'_raw_response.json'),raw)
    content=raw['choices'][0]['message']['content']
    answer=json.loads(content)
    result=dict(completed=True,cache_key=key,cache_hit=False,created_at=now(),elapsed_seconds=time.perf_counter()-started,
        model_requested=model,model_returned=raw.get('model'),request_id=raw.get('id'),usage=raw.get('usage',{}),
        active_version=snapshot['version'],generation=snapshot['generation'],question=snapshot['query'],
        raw_answer=answer,validation_errors=validate(answer,evidence),evidence=evidence,
        answer_source='qwen_api_raw_no_fallback',finish_reason=raw['choices'][0].get('finish_reason'))
    result['citation_retry_used']=bool(snapshot.get('citation_retry'))
    write(result_path,result)
    if result['validation_errors'] and not snapshot.get('citation_retry'):
        return generate(dict(snapshot,citation_retry=result['validation_errors']),directory,allow_api_call,model)
    return result
