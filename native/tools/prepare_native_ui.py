"""Keep the official UI and apply one isolated frontend editing fix.

The shared RAGFlow image, files, and backend are never modified.
"""
from hashlib import sha256
from pathlib import Path
import json
import urllib.request
ROOT=Path(__file__).resolve().parents[1]
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

ASSET='/chunk/js/use-user-setting-request-CjF0HB-t.js'
OLD='content:(t=e.content)!=null?t:e.content_with_weight,important_keywords:(a=e.important_keywords)!=null?a:e.important_kwd,questions:(n=e.questions)!=null?n:e.question_kwd'
NEW='content:(t=e.content_with_weight)!=null?t:e.content,important_keywords:Array.isArray(e.important_kwd)?e.important_kwd:Array.isArray(e.important_keywords)?e.important_keywords:[],questions:Array.isArray(e.question_kwd)?e.question_kwd:Array.isArray(e.questions)?e.questions:[]'


def prepare():
    with urllib.request.urlopen('http://127.0.0.1:8780'+ASSET,timeout=20) as r:raw=r.read()
    source=raw.decode('utf-8')
    if source.count(OLD)!=1:raise RuntimeError('Pinned RAGFlow UI asset differs; refusing an unverified patch')
    patched=source.replace(OLD,NEW).encode('utf-8')
    dest=ROOT/'official-ui';dest.mkdir(exist_ok=True)
    (dest/'chunk-service.original.js').write_bytes(raw)
    (dest/'chunk-service.patched.js').write_bytes(patched)
    report=dict(upstream='http://127.0.0.1:8780',ui='http://127.0.0.1:8785',official_version='v1.0.0',
        commit='db1cd5929a7885a3074547791f5ecc4d2f891739',asset_path=ASSET,
        original_sha256=sha256(raw).hexdigest(),patched_sha256=sha256(patched).hexdigest(),
        changes=['Prefer edited content_with_weight over stale content',
                 'Prefer editable important_kwd/question_kwd arrays over stale canonical fields'],
        existing_service_modified=False,custom_frontend=False,retrieval_proxy_logic=False)
    save(dest/'manifest.json',report)
    print(json.dumps(report,ensure_ascii=True))


if __name__=='__main__':prepare()
