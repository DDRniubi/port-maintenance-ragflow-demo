"""Real RAGFlow REST client. Never substitutes local search for a failed request."""
import json
import os
from pathlib import Path
import secrets
import urllib.error
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'private'
class RagflowError(ValueError):pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def load():
    path=PRIVATE/'connection.json'
    value=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    for name,key in [('RAGFLOW_BASE_URL','base_url'),('RAGFLOW_API_KEY','api_key')]:
        if os.environ.get(name):value[key]=os.environ[name]
    return value

def public(value=None):
    v=load() if value is None else value
    return {k:v.get(k,'') for k in ['base_url','api_profile','embedding_model','rerank_id','chat_model','answer_backend']}|dict(has_key=bool(v.get('api_key')),configured=bool(v.get('api_key') and v.get('base_url')))

def configure(fields):
    previous=load();v={k:str(fields.get(k,previous.get(k,''))).strip() for k in ['base_url','api_profile','embedding_model','rerank_id','chat_model','answer_backend']}
    v['answer_backend']=v['answer_backend'] or 'ragflow'
    if v['answer_backend'] not in ('ragflow','qwen'):raise ValueError('请选择RAGFlow聊天模型或直连千问')
    v['base_url']=v['base_url'].rstrip('/')
    if v['base_url'].endswith('/api/v1'):v['base_url']=v['base_url'][:-7]
    p=urllib.parse.urlsplit(v['base_url'])
    if p.scheme not in ('http','https') or not p.netloc or p.username or p.password or p.query or p.fragment:raise ValueError('请填写 http(s) 服务地址，不要包含用户名、密码、参数或片段')
    v['api_profile']=v['api_profile'] or '1.0'
    if v['api_profile'] not in ('1.0','0.x'):raise ValueError('API 版本请选择 1.0 或 0.x')
    same_service=v['base_url']==str(previous.get('base_url','')).rstrip('/')
    v['api_key']=str(fields.get('api_key','')).strip() or (previous.get('api_key','') if same_service else '')
    if not same_service and not v['api_key']:raise ValueError('服务地址已改变，请填写这个服务新创建的API Key；云端密钥不能直接用于本机RAGFlow。')
    if not v['api_key'] or any(c in v['api_key'] for c in '\r\n'):raise ValueError('请填写有效的 RAGFlow API Key')
    PRIVATE.mkdir(exist_ok=True);tmp=PRIVATE/'connection.tmp'
    if not same_service and previous.get('api_key'):
        from dynamic_kb_demo.core import digest
        history=PRIVATE/'connection-history';history.mkdir(exist_ok=True)
        (history/(digest(previous)[:20]+'.json')).write_text(json.dumps(previous,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(PRIVATE/'connection.json')
    return public(v)

class Client:
    def __init__(self,settings=None,transport=None):
        self.settings=load() if settings is None else settings
        self.transport=transport
    @property
    def scope(self):
        from dynamic_kb_demo.core import digest
        return digest([self.settings.get('base_url'),self.settings.get('api_key'),self.settings.get('embedding_model'),self.settings.get('api_profile','1.0')])
    def request(self,method,path,data=None,files=None,raw_response=False):
        s=self.settings;key=s.get('api_key','')
        if not key or not s.get('base_url'):raise RagflowError('RAGFlow 未连接：请先填写服务地址和 RAGFlow API Key；未切换为本地检索。')
        headers={'Authorization':'Bearer '+key,'Accept':'application/json'}
        payload=None
        if files:
            boundary='kb-'+secrets.token_hex(20);parts=[]
            for filename,raw in files:
                safe=filename.replace('"','_').replace('\r','_').replace('\n','_')
                parts.extend([('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="'+safe+'"\r\nContent-Type: application/octet-stream\r\n\r\n').encode(),raw,b'\r\n'])
            parts.append(('--'+boundary+'--\r\n').encode());payload=b''.join(parts)
            headers['Content-Type']='multipart/form-data; boundary='+boundary
        elif data is not None:
            payload=json.dumps(data,ensure_ascii=False).encode();headers['Content-Type']='application/json'
        try:
            if self.transport is not None:response=self.transport(method,path,data,files)
            else:
                req=urllib.request.Request(s['base_url']+'/api/v1'+path,data=payload,headers=headers,method=method)
                with urllib.request.build_opener(NoRedirect()).open(req,timeout=90) as r:
                    response=json.load(r)
            if raw_response and isinstance(response,dict) and 'choices' in response:return response
            if not isinstance(response,dict) or response.get('code')!=0:
                message=str(response.get('message','服务响应格式不符合 RAGFlow API')) if isinstance(response,dict) else '服务响应格式不符合 RAGFlow API'
                raise RagflowError(message.replace(key,'[REDACTED]')[:400])
            return response.get('data')
        except urllib.error.HTTPError as e:
            message={401:'密钥无效或已过期',403:'该密钥没有访问权限',404:'接口不存在，请检查服务地址和 API 版本',429:'请求受限或额度不足'}.get(e.code,'服务请求失败')
            raise RagflowError(f'RAGFlow HTTP {e.code}：{message}；没有使用本地结果代替。') from None
        except RagflowError:
            raise
        except (urllib.error.URLError,TimeoutError,OSError,ValueError) as e:
            raise RagflowError('RAGFlow 连接或响应失败，请检查服务地址、网络和 API 版本；没有使用本地结果代替。') from None
    def test(self):
        result=self.request('GET','/datasets?page=1&page_size=1')
        return dict(connected=True,api_profile=self.settings.get('api_profile','1.0'),notice='已通过真实 RAGFlow 鉴权接口；尚不代表嵌入模型或检索效果已验收。')
    def dataset(self,name):
        body=dict(name=name,permission='me',language='Chinese')
        if self.settings.get('api_profile','1.0')=='1.0':body.update(parse_type=1,parser_id='general')
        else:body['chunk_method']='naive'
        if self.settings.get('embedding_model'):body['embedding_model']=self.settings['embedding_model']
        result=self.request('POST','/datasets',body)
        if not isinstance(result,dict) or not result.get('id'):raise RagflowError('创建知识库未返回 ID')
        return result['id']
    def upload(self,dataset_id,filename,raw):
        result=self.request('POST',f'/datasets/{dataset_id}/documents',files=[(filename,raw)])
        if not isinstance(result,list) or not result or not result[0].get('id'):raise RagflowError('文档上传未返回 ID')
        return result[0]['id']
    def add(self,dataset_id,document_id,content,image=None):
        if not isinstance(content,str) or not content.strip():raise ValueError('RAGFlow 片段正文不能为空；未发送写入请求')
        body=dict(content=content)
        if image:body['image_base64']=image
        result=self.request('POST',f'/datasets/{dataset_id}/documents/{document_id}/chunks',body)
        if isinstance(result,dict) and isinstance(result.get('chunk'),dict):result=result['chunk']
        if not isinstance(result,dict) or not result.get('id'):raise RagflowError('片段写入未返回 ID')
        return result['id']
    def retrieval(self,dataset_id,document_ids,question,threshold=.15):
        if not document_ids:return []  # Never interpret an empty whitelist as an unrestricted search.
        result=self.request('POST','/retrieval',dict(question=question,dataset_ids=[dataset_id],document_ids=list(document_ids),page=1,page_size=100,
            **({'rerank_candidates_count':100} if self.settings.get('api_profile','1.0')=='1.0' else {}),
            similarity_threshold=threshold,keywords_similarity_weight=.3,**({'rerank_id':self.settings['rerank_id']} if self.settings.get('rerank_id') else {})))
        if not isinstance(result,dict) or not isinstance(result.get('chunks'),list):raise RagflowError('检索接口没有返回 chunks 列表')
        return result['chunks']
    def delete_documents(self,dataset_id,document_ids):
        ids=list(document_ids)
        if not dataset_id or not ids or any(not isinstance(i,str) or not i for i in ids):
            raise ValueError('移除必须明确指定资料对应的远程文档，禁止整库删除')
        # Both profiles accept ids; never send delete_all or an empty list.
        for identifier in ids:
            known_name=None
            def exists():
                nonlocal known_name
                try:
                    result=self.request('GET',f'/datasets/{dataset_id}/documents?'+urllib.parse.urlencode(dict(id=identifier,page=1,page_size=1)))
                except RagflowError:
                    # 1.0 reports missing IDs as "you don't own the document".
                    # Prove absence through a successful dataset listing instead
                    # of interpreting an authorization error as deletion success.
                    page=1
                    while True:
                        fields=dict(page=page,page_size=100)
                        if known_name:fields['keywords']=known_name
                        result=self.request('GET',f'/datasets/{dataset_id}/documents?'+urllib.parse.urlencode(fields))
                        if not isinstance(result,dict) or not isinstance(result.get('docs'),list):raise RagflowError('无法核对远程文档是否已移除，请稍后重试')
                        if any(str(d.get('id'))==identifier for d in result['docs']):return True
                        if len(result['docs'])<100:return False
                        page+=1
                if not isinstance(result,dict) or not isinstance(result.get('docs'),list):raise RagflowError('无法核对远程文档是否已移除，请稍后重试')
                found=next((d for d in result['docs'] if str(d.get('id'))==identifier),None)
                if found:known_name=found.get('name')
                return bool(found)
            # Also handles an acknowledged deletion whose response was lost, and
            # a document already manually removed through the RAGFlow backend.
            if exists():
                self.request('DELETE',f'/datasets/{dataset_id}/documents',dict(ids=[identifier]))
                if exists():raise RagflowError('远程文档尚未移除，请稍后重试')
