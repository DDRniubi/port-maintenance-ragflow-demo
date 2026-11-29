"""Authenticated image encoder for the business demo; each cloud batch is granted."""
import argparse
import json
from pathlib import Path
import secrets
import shutil
import threading
import time
from .client import PRIVATE
from .image_probe import ImageEmbeddings,OUTPUT as PROBE_OUTPUT,ROOT,REFERENCE,adapter,write

OUTPUT=ROOT/'outputs/ragflow_images'
MODEL='dock-image-qwen3-vl-1024'
RUNTIME=PRIVATE/'image-live-runtime.json'


class LiveEmbeddings(ImageEmbeddings):
    def __init__(self,**kwargs):
        super().__init__(output=OUTPUT,allow=False,**kwargs)
        self.allowed=set();self.expires=0
    def grant(self,references,max_requests):
        if not isinstance(references,list) or len(references)>300 or type(max_requests) is not int or not 0<=max_requests<=12:raise ValueError('Invalid grant')
        if any(not isinstance(r,str) or REFERENCE.fullmatch(r) is None for r in references):raise ValueError('Invalid references')
        with self.lock:
            manifest=self.output/'assets.json'
            assets=json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
            allowed={r.removeprefix('rfimage_') for r in references}
            if allowed-set(assets):raise ValueError('Unregistered image')
            self.assets=assets;self.allowed=allowed
            self.limit=len(self.calls)+max_requests;self.allow=True;self.expires=time.monotonic()+600
    def embed(self,content,identity):
        with self.lock:
            self.allow=bool(identity.startswith('image:') and identity[6:] in self.allowed and time.monotonic()<self.expires)
            return super().embed(content,identity)
    def encode(self,text):
        if not REFERENCE.search(text):raise ValueError('Image service does not embed text')
        return super().encode(text)


def seed_cache():
    """Reuse real pilot outputs with identical model/input cache identities."""
    cache=OUTPUT/'cache';cache.mkdir(parents=True,exist_ok=True)
    for source in (PROBE_OUTPUT/'cache').glob('*.json'):
        if not (cache/source.name).exists():shutil.copyfile(source,cache/source.name)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--proxy');args=parser.parse_args()
    seed_cache();encoder=LiveEmbeddings(proxy=args.proxy)
    settings=json.loads(RUNTIME.read_text(encoding='utf-8')) if RUNTIME.exists() else {}
    if not settings.get('bridge_key'):settings['bridge_key']=secrets.token_urlsafe(32);write(RUNTIME,settings)
    server=adapter(encoder,settings['bridge_key'],port=8774,model=MODEL)
    print('Business image embedding service ready: 8774; cloud requests require scoped grants',flush=True)
    try:threading.Event().wait()
    except KeyboardInterrupt:pass
    finally:server.shutdown();server.server_close()


if __name__=='__main__':main()
