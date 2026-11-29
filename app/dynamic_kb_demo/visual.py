"""Real image embeddings, current-version membership and source-preserving retrieval."""
from __future__ import annotations
import base64,json,math,os,sys,urllib.request,urllib.error
from pathlib import Path
import numpy as np
from .core import digest,read,write,now,source_fields
from .semantic import SemanticStore

VISUAL_CONFIG=dict(model='qwen3-vl-embedding',dimension=1024,enable_fusion=False,input='pixels-only-v1')
ENDPOINT='https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding'

class VisualEmbedder:
    def __init__(self,folder,allow=False):
        self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True);self.allow=allow
    def embed(self,items,kind='image'):
        if kind not in ['image','text']:raise ValueError('Unsupported query modality')
        result=[]
        # One input per request keeps response-to-input provenance unambiguous.
        for item in items:
            if kind=='image':
                path=Path(item);data=path.read_bytes()
                if len(data)>10*1024*1024:raise ValueError('Image exceeds 10MB; no silent resizing')
                mime={'.png':'png','.jpg':'jpeg','.jpeg':'jpeg','.webp':'webp'}.get(path.suffix.lower())
                if not mime:raise ValueError('Use PNG, JPEG or WEBP')
                content={'image':f'data:image/{mime};base64,'+base64.b64encode(data).decode()}
                identity=dict(kind=kind,file_sha256=digest(data))
            else:
                if not item or len(item)>12000:raise ValueError('Invalid text query budget')
                content={'text':str(item)};identity=dict(kind=kind,text=str(item))
            key=digest(dict(config=VISUAL_CONFIG,input=identity));file=self.folder/(key+'.json')
            if file.exists():
                cached=read(file)
                if cached['config']!=VISUAL_CONFIG or cached['input']!=identity:raise ValueError('Visual cache mismatch')
                vector=cached['embedding']
            else:
                if not self.allow:raise PermissionError('New visual embeddings require --allow-api-call')
                secret=os.environ.get('DASHSCOPE_API_KEY','').strip()
                if not secret:raise RuntimeError('DASHSCOPE_API_KEY missing')
                payload=dict(model=VISUAL_CONFIG['model'],input=dict(contents=[content]),
                    parameters=dict(dimension=VISUAL_CONFIG['dimension'],enable_fusion=False))
                # Save public input identity and parameters, not huge base64 or credentials.
                receipt=dict(model=payload['model'],parameters=payload['parameters'],input=identity,
                    payload_sha256=digest(payload),endpoint=ENDPOINT)
                write(self.folder/(key+'_request.json'),receipt)
                request=urllib.request.Request(ENDPOINT,data=json.dumps(payload).encode(),
                    headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'},method='POST')
                try:
                    with urllib.request.urlopen(request,timeout=55) as response:raw=json.loads(response.read().decode('utf-8'))
                except urllib.error.HTTPError as e:
                    write(self.folder/(key+'_error.json'),dict(status=e.code,body=e.read().decode('utf-8','replace').replace(secret,'[REDACTED]')))
                    raise RuntimeError(f'Visual embedding HTTP {e.code}; see sanitized error') from None
                except (urllib.error.URLError,TimeoutError) as e:
                    write(self.folder/(key+'_error.json'),dict(error=str(e).replace(secret,'[REDACTED]')))
                    raise RuntimeError('Visual embedding connection failed; see sanitized error') from None
                write(self.folder/(key+'_raw_response.json'),raw)
                rows=raw.get('output',{}).get('embeddings',[])
                if len(rows)!=1:raise ValueError('Expected exactly one independent visual vector')
                vector=rows[0]['embedding']
                write(file,dict(config=VISUAL_CONFIG,input=identity,embedding=vector,request_id=raw.get('request_id'),created_at=now()))
                print('VISUAL '+kind+': received actual vector',file=sys.stderr,flush=True)
            if len(vector)!=VISUAL_CONFIG['dimension'] or not all(math.isfinite(x) for x in vector) or not any(vector):
                raise ValueError('Invalid visual vector')
            result.append(vector)
        return result

class MultimodalStore(SemanticStore):
    def __init__(self,path,embedder,visual_embedder):
        super().__init__(path,embedder);self.visual_embedder=visual_embedder
    def stage(self,pdf,manifest,assets,base=None):
        version=super().stage(pdf,manifest,assets,base)
        return self.start_visual(version['id'])
    def stage_nodes(self,nodes,manifest,pdf,base=None,parse_seconds=0):
        version=super().stage_nodes(nodes,manifest,pdf,base,parse_seconds)
        return self.start_visual(version['id'])
    def start_visual(self,version):
        v=self.version(version)
        if v['state']!='REVIEW_REQUIRED' or v['stats'].get('visual_config'):raise ValueError('Cannot attach visual index to this revision')
        self.db.execute("UPDATE versions SET state='PROCESSING_VISUAL' WHERE id=?",(version,));self.db.commit()
        return self.finish_visual(version)
    def finish_visual(self,version):
        v=self.version(version)
        if v['state']!='PROCESSING_VISUAL':raise ValueError('Not awaiting image vectors')
        stats=v['stats'];created=[];reused=[];members=[]
        for n in v['nodes']:
            if n['kind']!='image':continue
            # Pixels are a separate dependency. Caption-only edits do not force
            # recomputing visual features; citations are joined at query time.
            fingerprint=digest(dict(doc_id=v['doc_id'],node_id=n['node_id'],pixels=n['image_hash']))
            pixel_id=digest([n['node_id'],'image_pixels',fingerprint])
            self.db.execute('INSERT OR IGNORE INTO artifacts VALUES(?,?,?,?,?)',
                (pixel_id,n['node_id'],'image_pixels',fingerprint,json.dumps(dict(image_hash=n['image_hash']))))
            self.db.execute('INSERT OR IGNORE INTO dependencies VALUES(?,?)',(pixel_id,'raw:'+fingerprint))
            self.db.execute('INSERT OR IGNORE INTO members VALUES(?,?)',(version,pixel_id));members.append(pixel_id)
            input_hash=digest(dict(doc_id=v['doc_id'],node_id=n['node_id'],pixels=pixel_id,config=VISUAL_CONFIG))
            aid=digest([n['node_id'],'image_embedding',input_hash])
            found=self.db.execute('SELECT 1 FROM artifacts WHERE id=?',(aid,)).fetchone()
            if not found:
                vector=self.visual_embedder.embed([n['image_path']])[0]
                value=dict(config=VISUAL_CONFIG,embedding=vector,image_hash=n['image_hash'])
                self.db.execute('INSERT INTO artifacts VALUES(?,?,?,?,?)',(aid,n['node_id'],'image_embedding',input_hash,json.dumps(value)))
                self.db.execute('INSERT INTO dependencies VALUES(?,?)',(aid,pixel_id))
            (reused if found else created).append(dict(node_id=n['node_id'],id=aid,input_hash=input_hash))
            self.db.execute('INSERT OR IGNORE INTO members VALUES(?,?)',(version,aid));members.append(aid)
        stats.update(visual_config=VISUAL_CONFIG,image_vectors=len(created)+len(reused),image_embedding_created=created,image_embedding_reused=reused)
        stats['total_artifacts']=self.db.execute('SELECT count(*) FROM members WHERE version=?',(version,)).fetchone()[0]
        binding=digest(dict(base_binding=v['manifest_hash'],visual_config=VISUAL_CONFIG,image_members=sorted(members)))
        self.db.execute("UPDATE versions SET state='REVIEW_REQUIRED',stats=?,manifest_hash=? WHERE id=?",(json.dumps(stats,ensure_ascii=False),binding,version))
        self.db.commit();return self.version(version)
    def approve(self,version,binding,reviewer):
        v=self.version(version)
        if v['stats'].get('visual_config')!=VISUAL_CONFIG:raise ValueError('Image indexing incomplete or configuration mismatch')
        rows=self.db.execute("SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version=? AND a.kind='image_embedding'",(version,)).fetchall()
        expected={n['node_id']:n for n in v['nodes'] if n['kind']=='image'}
        if {r['node_id'] for r in rows}!=set(expected):raise ValueError('Image membership mismatch')
        for row in rows:
            value=json.loads(row['value']);n=expected[row['node_id']]
            if value['config']!=VISUAL_CONFIG or value['image_hash']!=n['image_hash'] or len(value['embedding'])!=VISUAL_CONFIG['dimension']:
                raise ValueError('Image feature mismatch')
        return super().approve(version,binding,reviewer)
    def query_image(self,image=None,text=None,top_k=3):
        if (image is None)==(text is None):raise ValueError('Supply exactly one of image or text')
        if not 1<=top_k<=100:raise ValueError('top_k must be between 1 and 100')
        active=self.state()
        if not active['version']:raise ValueError('No published revision')
        v=self.version(active['version']);nodes={n['node_id']:n for n in v['nodes']}
        rows=self.db.execute("SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version=? AND a.kind='image_embedding'",(active['version'],)).fetchall()
        if not rows:raise ValueError('No effective image embedding index; no silent fallback')
        vector=np.asarray(self.visual_embedder.embed([image if image is not None else text],'image' if image is not None else 'text')[0],dtype=np.float64)
        blocked={r[0] for r in self.db.execute('SELECT node_id FROM revokes')};found=[]
        for row in rows:
            n=nodes[row['node_id']]
            # Revoking a caption removes its associated image result as well.
            if n['node_id'] in blocked or n.get('caption_node') in blocked:continue
            value=json.loads(row['value'])
            if value['config']!=VISUAL_CONFIG or value['image_hash']!=n['image_hash']:raise ValueError('Stale image artifact')
            other=np.asarray(value['embedding'],dtype=np.float64)
            score=float(other@vector/(np.linalg.norm(other)*np.linalg.norm(vector)))
            found.append(dict(dict(node_id=n['node_id'],kind='image',score=score,cosine_similarity=score,excerpt=n['text'],context_nodes=[],
                caption_node=n.get('caption_node'),image=n['image_path'],image_hash=n['image_hash'],
                version=active['version'],pdf=v['pdf'],source_pdf_page=n['source_page'],package_pdf_page=n['package_page'],
                source_printed_page=n['source_printed_page'],source_type=n['source_type'],bbox=n['bbox'],media_origin_source_page=n['media_origin_source_page']),**source_fields(n,v)))
        latest={r[0] for r in self.db.execute('SELECT node_id FROM revokes')}
        found=[e for e in found if e['node_id'] not in latest and e.get('caption_node') not in latest]
        found=sorted(found,key=lambda e:(-e['score'],e['node_id']))[:top_k]
        if self.state()!=active:raise RuntimeError('Version changed during image retrieval; retry')
        query=dict(image=str(Path(image).resolve()),sha256=digest(Path(image).read_bytes())) if image is not None else dict(text=text)
        return dict(query=query,**active,status='EVIDENCE_FOUND' if found else 'INSUFFICIENT_EVIDENCE',
            retrieval_mode='image_to_image' if image is not None else 'text_to_image',embedding_model=VISUAL_CONFIG['model'],evidence=found,
            interpretation='Cosine similarity is a ranking score, not a defect probability or a no-match decision')
