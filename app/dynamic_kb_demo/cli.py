from __future__ import annotations
import argparse,json,sys
from pathlib import Path
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamic_kb_demo.core import Store,read

def main():
    p=argparse.ArgumentParser(description='动态知识库原型：版本更新、关键词/语义检索及可选千问回答')
    p.add_argument('--db',type=Path,required=True)
    p.add_argument('--semantic-index',action='store_true',help='Use actual version-bound text embeddings')
    p.add_argument('--multimodal-index',action='store_true',help='Use version-bound text and real image embeddings')
    sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('stage');s.add_argument('--manifest',type=Path,required=True);s.add_argument('--base')
    s.add_argument('--allow-api-call',action='store_true')
    s=sub.add_parser('approve');s.add_argument('--version',required=True);s.add_argument('--manifest-hash',required=True);s.add_argument('--reviewer',required=True)
    s=sub.add_parser('publish');s.add_argument('--version',required=True);s.add_argument('--expected-base');s.add_argument('--manifest-hash',required=True)
    s=sub.add_parser('query');s.add_argument('--question',required=True);s.add_argument('--top-k',type=int,default=5)
    s.add_argument('--qwen',action='store_true');s.add_argument('--allow-api-call',action='store_true');s.add_argument('--model',default='qwen-plus')
    s.add_argument('--retrieval-mode',choices=['lexical','semantic','hybrid'],default='hybrid')
    s=sub.add_parser('image-query');g=s.add_mutually_exclusive_group(required=True)
    g.add_argument('--image',type=Path);g.add_argument('--text')
    s.add_argument('--top-k',type=int,default=3);s.add_argument('--allow-api-call',action='store_true')
    s.add_argument('--qwen',action='store_true');s.add_argument('--question');s.add_argument('--model',default='qwen-plus')
    s=sub.add_parser('revoke');s.add_argument('--node-id',required=True);s.add_argument('--reason',required=True)
    s=sub.add_parser('status');s.add_argument('--version')
    a=p.parse_args()
    if a.command=='image-query' and not a.multimodal_index:p.error('image-query requires --multimodal-index')
    if a.command=='image-query' and a.qwen and not a.question:p.error('--qwen requires --question for the source-based answer')
    if a.multimodal_index:
        from dynamic_kb_demo.semantic import Embedder
        from dynamic_kb_demo.visual import MultimodalStore,VisualEmbedder
        allow=getattr(a,'allow_api_call',False)
        db=MultimodalStore(a.db,Embedder(a.db.parent/'embedding_calls',allow),VisualEmbedder(a.db.parent/'visual_calls',allow))
    elif a.semantic_index:
        from dynamic_kb_demo.semantic import SemanticStore,Embedder
        db=SemanticStore(a.db,Embedder(a.db.parent/'embedding_calls',getattr(a,'allow_api_call',False)))
    else:db=Store(a.db)
    try:
        if a.command=='stage':
            m=read(a.manifest);out=db.stage(a.manifest.parent/m['file'],m,a.db.parent/'assets',a.base)
            out={k:out[k] for k in ['id','state','manifest_hash','stats']}
        elif a.command=='approve':db.approve(a.version,a.manifest_hash,a.reviewer);out={'state':db.version(a.version)['state']}
        elif a.command=='publish':out=db.publish(a.version,a.expected_base,a.manifest_hash)
        elif a.command=='query':
            out=db.query(a.question,a.top_k,a.retrieval_mode) if (a.semantic_index or a.multimodal_index) else db.query(a.question,a.top_k)
            if a.qwen:
                from dynamic_kb_demo.qwen_answer import generate
                from dynamic_kb_demo.core import digest
                snapshot=out
                answer=generate(snapshot,a.db.parent/'qwen_calls',a.allow_api_call,a.model)
                current=db.query(a.question,a.top_k,a.retrieval_mode) if (a.semantic_index or a.multimodal_index) else db.query(a.question,a.top_k)
                if current['version']!=snapshot['version'] or current['generation']!=snapshot['generation'] or digest(current['evidence'])!=digest(snapshot['evidence']):
                    raise RuntimeError('Knowledge changed while generating; discard answer and query again')
                out=dict(retrieval=snapshot,qwen=answer)
        elif a.command=='image-query':
            out=db.query_image(image=a.image,text=a.text,top_k=a.top_k)
            if a.qwen:
                from dynamic_kb_demo.qwen_answer import generate
                from dynamic_kb_demo.core import digest
                snapshot=dict(out,query=a.question,image_retrieval_input=out['query'])
                answer=generate(snapshot,a.db.parent/'qwen_calls',a.allow_api_call,a.model)
                current=db.query_image(image=a.image,text=a.text,top_k=a.top_k)
                if current['version']!=out['version'] or current['generation']!=out['generation'] or digest(current['evidence'])!=digest(out['evidence']):
                    raise RuntimeError('Knowledge changed during image answer generation; retry')
                out=dict(retrieval=snapshot,qwen=answer)
        elif a.command=='revoke':db.revoke(a.node_id,a.reason);out={'revoked':a.node_id}
        else:out=db.version(a.version) if a.version else db.state()
        print(json.dumps(out,ensure_ascii=False,indent=2))
    finally:db.close()
if __name__=='__main__':main()
