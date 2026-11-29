"""Create only this checkout's image credentials; never print the cloud API key."""
import argparse
import getpass
import json
import os
import secrets
from runtime import APP,environment

def main():
    p=argparse.ArgumentParser();p.add_argument('--model-id');args=p.parse_args();environment()
    private=APP/'private';private.mkdir(exist_ok=True)
    config=private/'image-embedding.json'
    if not config.exists():
        key=os.environ.get('IMAGE_EMBEDDING_API_KEY') or getpass.getpass('Qwen image embedding API key (hidden): ')
        if not key.strip():raise SystemExit('API key required')
        config.write_text(json.dumps(dict(api_key=key.strip(),endpoint='https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding',model='qwen3-vl-embedding',dimensions=1024,max_requests_per_validation=12)),encoding='utf-8')
    path=private/'image-live-runtime.json'
    state=json.loads(path.read_text()) if path.exists() else {'bridge_key':secrets.token_urlsafe(32)}
    if args.model_id:
        state.update(model_id=args.model_id,base_url=os.environ.get('RAGFLOW_BASE_URL','http://127.0.0.1:8780').rstrip('/'))
    path.write_text(json.dumps(state,indent=2),encoding='utf-8')
    print('Saved only to app/private. Start tools/run_images.py; register its model in RAGFlow, then rerun with --model-id. No inference called.')

if __name__=='__main__':main()
