"""Download pinned assets with size and SHA-256 verification, no cloud inference."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request
from runtime import ROOT,APP

def fetch(item,path):
    path=path.resolve()
    path.relative_to(ROOT)
    def valid():
        if not path.is_file() or path.stat().st_size!=item['bytes']:return False
        with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()==item['sha256']
    if valid():return 'reused'
    if path.exists():raise ValueError(f'Existing asset differs; move it aside first: {path}')
    path.parent.mkdir(parents=True,exist_ok=True)
    partial=path.with_name(path.name+'.download')
    try:
        with urllib.request.urlopen(item['url'],timeout=60) as response, partial.open('wb') as out:
            shutil.copyfileobj(response,out)
        if partial.stat().st_size!=item['bytes']:raise ValueError('Download size mismatch')
        with partial.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
        if actual!=item['sha256']:raise ValueError('Download SHA-256 mismatch')
        partial.replace(path)
    finally:
        if partial.exists():partial.unlink()
    return 'downloaded'

def main():
    p=argparse.ArgumentParser();p.add_argument('--models',action='store_true');p.add_argument('--documents',action='store_true');args=p.parse_args()
    if not args.models and not args.documents:p.error('Choose --models and/or --documents')
    entries=[]
    if args.models:
        data=json.loads((ROOT/'fixtures/models-manifest.json').read_text(encoding='utf-8-sig'))
        entries += [(x,APP/'models/kb_local'/x['model']/x['file']) for x in data['files']]
    if args.documents:
        entries += [(x,ROOT/x['path']) for x in json.loads((ROOT/'fixtures/public-downloads.json').read_text())]
    for item,path in entries:print(fetch(item,path)+': '+str(path.relative_to(ROOT)),flush=True)

if __name__=='__main__':main()
