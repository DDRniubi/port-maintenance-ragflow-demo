"""Use the RAGFlow account's chat model with application-validated evidence."""
import json
from pathlib import Path
import secrets
import time
import threading
from .client import Client, load, RagflowError, PRIVATE
from dynamic_kb_demo.core import digest,now,read,write
CHAT_LOCK=threading.RLock()

def configuration():
    c=Client();return dict(provider='RAGFlow OpenAI-compatible chat',scope=c.scope,model=c.settings.get('chat_model') or 'assistant_default')

def complete(workbench,messages,client=None):
    client=client or Client();scope=digest([client.scope,client.settings.get('chat_model')])
    # Graph processing can hold the application DB transaction; use a separate,
    # protected handle file rather than opening a competing SQLite writer.
    with CHAT_LOCK:
        path=PRIVATE/'chat_handles.json';handles=read(path) if path.exists() else {}
        chat=handles.get(scope)
        if not chat:
            body=dict(name='码头对比-受控证据回答-'+secrets.token_hex(4),dataset_ids=[])
            if client.settings.get('chat_model'):body['llm_id']=client.settings['chat_model']
            result=client.request('POST','/chats',body)
            if not isinstance(result,dict) or not result.get('id'):raise RagflowError('RAGFlow未返回聊天助手ID，请先配置可用的聊天模型')
            chat=result['id'];handles[scope]=chat;PRIVATE.mkdir(exist_ok=True)
            temporary=path.with_suffix('.tmp');write(temporary,handles);temporary.replace(path)
    path=f'/openai/{chat}/chat/completions' if client.settings.get('api_profile','1.0')=='1.0' else f'/chats_openai/{chat}/chat/completions'
    return client.request('POST',path,dict(model=client.settings.get('chat_model') or 'model',messages=messages,stream=False),raw_response=True)

def parse_json(content):
    if not isinstance(content,str):raise ValueError('模型未返回文字JSON')
    value=content.strip()
    if value.startswith('```'):
        lines=value.splitlines();value='\n'.join(lines[1:-1]) if len(lines)>2 and lines[-1].strip()=='```' else value
    return json.loads(value)

def generate(snapshot,directory,allow_api_call=False,model=None):
    from dynamic_kb_demo.qwen_answer import prepare,validate
    config=configuration();payload,evidence=prepare(snapshot)
    key=digest([config,payload]);folder=Path(directory);folder.mkdir(parents=True,exist_ok=True);path=folder/(key+'.json')
    if path.exists():
        saved=read(path)
        if saved.get('completed') and not saved.get('validation_errors'):return dict(saved,cache_hit=True)
    if not allow_api_call:raise PermissionError('请先允许模型调用；每次生成回答仍需单独勾选')
    started=time.perf_counter();raw=complete(None,payload['messages'])
    try:answer=parse_json(raw['choices'][0]['message']['content'])
    except (KeyError,IndexError,TypeError,ValueError) as e:raise RagflowError('RAGFlow聊天模型未返回可校验的答案JSON；未填入人工答案。请检查聊天模型配置。') from e
    errors=validate(answer,evidence)
    result=dict(completed=True,cache_key=key,cache_hit=False,created_at=now(),elapsed_seconds=time.perf_counter()-started,
        model_requested=config['model'],model_returned=raw.get('model'),request_id=raw.get('id'),usage=raw.get('usage',{}),
        active_version=snapshot['version'],generation=snapshot['generation'],question=snapshot['query'],raw_answer=answer,
        validation_errors=errors,evidence=evidence,answer_source='ragflow_chat_api_no_fallback',finish_reason=raw['choices'][0].get('finish_reason'))
    write(path,result)
    if errors and not snapshot.get('citation_retry'):return generate(dict(snapshot,citation_retry=errors),directory,allow_api_call,model)
    return result

def extract_graph(text,context,directory,allow):
    from dynamic_kb_demo.graph_updates import SYSTEM,RECIPE,cache_key,validate_relations
    folder=Path(directory);folder.mkdir(parents=True,exist_ok=True);key=cache_key(text,context);path=folder/(key+'.json')
    if path.exists():
        saved=read(path)
        if saved.get('origin')!='ragflow_chat_api' or saved.get('key')!=key or saved.get('output_hash')!=digest(saved['output']):raise ValueError('RAGFlow图谱缓存指纹无效')
        return dict(saved,relations=validate_relations(saved['output'],text),cache_hit=True)
    if not allow:raise PermissionError('新领域关系需要调用RAGFlow聊天模型。请在连接设置中允许模型调用，或先关闭该新资料的图谱准备选项。')
    raw=complete(None,[dict(role='system',content=SYSTEM),dict(role='user',content=json.dumps(dict(context=context,text=text),ensure_ascii=False))])
    try:
        choice=raw['choices'][0]
        if choice.get('finish_reason') not in (None,'stop'):raise ValueError('图谱模型输出未正常结束，可能被截断')
        output=parse_json(choice['message']['content']);relations=validate_relations(output,text)
    except (KeyError,IndexError,TypeError,ValueError) as e:
        reason='JSON 格式不正确' if isinstance(e,json.JSONDecodeError) else '原文校验失败：'+str(e) if isinstance(e,ValueError) else '响应缺少必要字段'
        raise RagflowError('RAGFlow 领域图谱'+reason+'；草稿与旧版本保留。') from e
    value=dict(recipe=RECIPE,key=key,origin='ragflow_chat_api',output=output,output_hash=digest(output),request_id=raw.get('id'),
        model_returned=raw.get('model'),usage=raw.get('usage',{}),created=now())
    write(path,value);return dict(value,relations=relations,cache_hit=False)
