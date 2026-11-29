"""Actual dense embeddings integrated with version-bound artifact membership."""
from __future__ import annotations
import json,math,os,re,sys,time,urllib.request,urllib.error
from collections import Counter
from pathlib import Path
import numpy as np
from .core import Store,digest,read,write,now,tokenize,source_fields,source_valid

EMBED_CONFIG=dict(model='text-embedding-v4',dimension=1024,text_type='document',context='same-page-numbered-list-v1')
ENDPOINT='https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding'

class Embedder:
    def __init__(self,folder,allow=False):
        self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True);self.allow=allow
    def embed(self,texts,role):
        if role not in ['document','query']:raise ValueError(role)
        unique=list(dict.fromkeys(texts));values={};missing=[]
        for text in unique:
            key=digest(dict(model=EMBED_CONFIG['model'],dimension=EMBED_CONFIG['dimension'],role=role,text=text))
            file=self.folder/(key+'.json')
            if file.exists():values[text]=read(file)['embedding']
            else:missing.append((text,key,file))
        for start in range(0,len(missing),10):
            group=missing[start:start+10]
            if not self.allow:raise PermissionError('Embedding requires --allow-api-call or complete response cache')
            secret=os.environ.get('DASHSCOPE_API_KEY','').strip()
            if not secret:raise RuntimeError('DASHSCOPE_API_KEY missing')
            if any(len(x[0])>14000 for x in group):raise ValueError('Embedding input budget exceeded; no silent truncation')
            payload=dict(model=EMBED_CONFIG['model'],input=dict(texts=[x[0] for x in group]),
                parameters=dict(text_type=role,dimension=EMBED_CONFIG['dimension'],output_type='dense'))
            key=digest(payload);write(self.folder/(key+'_request.json'),payload)
            request=urllib.request.Request(ENDPOINT,data=json.dumps(payload,ensure_ascii=False).encode(),
                headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'},method='POST')
            try:
                with urllib.request.urlopen(request,timeout=65) as response:raw=json.loads(response.read().decode('utf-8'))
            except urllib.error.HTTPError as e:
                write(self.folder/(key+'_error.json'),dict(status=e.code,body=e.read().decode('utf-8','replace').replace(secret,'[REDACTED]')))
                raise RuntimeError(f'Embedding HTTP {e.code}; see sanitized error') from None
            except (urllib.error.URLError,TimeoutError) as e:
                write(self.folder/(key+'_error.json'),dict(error=str(e).replace(secret,'[REDACTED]')))
                raise RuntimeError('Embedding connection failed; see error file') from None
            write(self.folder/(key+'_raw_response.json'),raw)
            output=raw.get('output',{}).get('embeddings',[])
            if len(output)!=len(group):raise ValueError('Embedding response row count mismatch')
            for item in output:
                index=item.get('text_index',item.get('index'));text,entry_key,file=group[index]
                vector=item['embedding']
                if len(vector)!=EMBED_CONFIG['dimension'] or not all(math.isfinite(v) for v in vector):raise ValueError('Invalid dense vector')
                values[text]=vector
                write(file,dict(model=EMBED_CONFIG['model'],dimension=EMBED_CONFIG['dimension'],role=role,
                    text_hash=digest(text),embedding=vector,request_id=raw.get('request_id'),batch_request=key,created_at=now()))
            print(f'EMBED {role}: received {len(group)} actual vectors',file=sys.stderr,flush=True)
        return [values[t] for t in texts]

def expanded(n,nodes):
    text=n['text'];children=[]
    if n['kind']=='text' and text.rstrip().endswith(':'):
        following=sorted((x for x in nodes if x['source_page']==n['source_page'] and x['bbox'][1]>n['bbox'][1] and x['kind']=='text'),key=lambda x:x['bbox'][1])
        for child in following:
            if not re.match(r'^\(\d+\)',child['text']):break
            text+='\n'+child['text'];children.append(child['node_id'])
    return text,children

class SemanticStore(Store):
    def __init__(self,path,embedder):super().__init__(path);self.embedder=embedder
    def stage(self,pdf,manifest,assets,base=None):
        v=super().stage(pdf,manifest,assets,base)
        return self.start_semantic(v['id'])
    def stage_nodes(self,nodes,manifest,pdf,base=None,parse_seconds=0):
        v=super().stage_nodes(nodes,manifest,pdf,base,parse_seconds)
        return self.start_semantic(v['id'])
    def start_semantic(self,version):
        v=self.version(version)
        self.db.execute("UPDATE versions SET state='PROCESSING_SEMANTIC' WHERE id=?",(v['id'],));self.db.commit()
        return self.finish_semantic(v['id'])
    def finish_semantic(self,version):
        v=self.version(version)
        if v['state']!='PROCESSING_SEMANTIC':raise ValueError('Not awaiting semantic indexing')
        specs=[];stats=v['stats'];stats['embedding_created']=[];stats['embedding_reused']=[]
        for n in v['nodes']:
            if n['kind']=='image' or not n['text']:continue
            text,context_nodes=expanded(n,v['nodes'])
            inputs=[]
            for node_id in [n['node_id']]+context_nodes:
                row=self.db.execute('''SELECT a.id FROM artifacts a JOIN members m ON a.id=m.artifact
                  WHERE m.version=? AND a.node_id=? AND a.kind='lexical_index' ''',(version,node_id)).fetchone()
                if not row:raise ValueError('Missing text dependency')
                inputs.append(row['id'])
            request_text=f"Section: {n['chapter']}\n{text}"
            fingerprint=digest(dict(inputs=inputs,request_text=request_text,config=EMBED_CONFIG,doc_id=v['doc_id'],node_id=n['node_id']))
            aid=digest([n['node_id'],'text_embedding',fingerprint]);present=self.db.execute('SELECT value FROM artifacts WHERE id=?',(aid,)).fetchone()
            specs.append(dict(node=n,node_id=n['node_id'],id=aid,input_hash=fingerprint,inputs=inputs,
                request_text=request_text,context_nodes=context_nodes,reuse=bool(present)))
        missing=[s for s in specs if not s['reuse']]
        vectors=self.embedder.embed([s['request_text'] for s in missing],'document') if missing else []
        for spec,vector in zip(missing,vectors):
            value=dict(embedding=vector,config=EMBED_CONFIG,text=spec['request_text'],context_nodes=spec['context_nodes'])
            self.db.execute('INSERT INTO artifacts VALUES(?,?,?,?,?)',(spec['id'],spec['node_id'],'text_embedding',spec['input_hash'],json.dumps(value,ensure_ascii=False)))
            for a in spec['inputs']:self.db.execute('INSERT INTO dependencies VALUES(?,?)',(spec['id'],a))
        for spec in specs:
            self.db.execute('INSERT INTO members VALUES(?,?)',(version,spec['id']))
            stats['embedding_reused' if spec['reuse'] else 'embedding_created'].append({k:spec[k] for k in ['node_id','id','input_hash']})
        stats['embedding_config']=EMBED_CONFIG;stats['text_vectors']=len(specs)
        stats['base_artifact_count']=stats['total_artifacts'];stats['total_artifacts']+=len(specs)
        stats['semantic_total_reused']=len(stats['reused'])+len(stats['embedding_reused'])
        stats['semantic_total_created']=len(stats['created'])+len(stats['embedding_created'])
        binding=digest(dict(base_binding=v['manifest_hash'],embedding_config=EMBED_CONFIG,embedding_members=sorted(s['id'] for s in specs)))
        self.db.execute("UPDATE versions SET state='REVIEW_REQUIRED',manifest_hash=?,stats=? WHERE id=?",(binding,json.dumps(stats,ensure_ascii=False),version))
        self.db.commit();return self.version(version)
    def approve(self,v,binding,reviewer):
        version=self.version(v);stats=version['stats']
        if stats.get('embedding_config')!=EMBED_CONFIG:raise ValueError('Semantic configuration mismatch')
        rows=self.db.execute('''SELECT a.* FROM artifacts a JOIN members m ON m.artifact=a.id WHERE m.version=? AND a.kind='text_embedding' ''',(v,)).fetchall()
        if len(rows)!=stats.get('text_vectors'):raise ValueError('Semantic members incomplete')
        for row in rows:
            value=json.loads(row['value'])
            if len(value['embedding'])!=EMBED_CONFIG['dimension']:raise ValueError('Embedding dimension mismatch')
        return super().approve(v,binding,reviewer)
    def query(self,question,top_k=5,mode='hybrid'):
        if mode not in ['lexical','semantic','hybrid']:raise ValueError(mode)
        # Superclass performs effective-version/revocation checks and explicit
        # missing-identifier protection. This remains identical for all modes.
        lexical=super().query(question,max(20,top_k))
        if lexical['status']=='INSUFFICIENT_EVIDENCE' and lexical.get('missing_terms'):
            lexical['evidence']=lexical['evidence'][:top_k];lexical['retrieval_mode']=mode;return lexical
        active=self.state();version=self.version(active['version']);nodes={n['node_id']:n for n in version['nodes']}
        blocked={r[0] for r in self.db.execute('SELECT node_id FROM revokes')}
        entries=[]
        rows=self.db.execute('''SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version=? AND a.kind='text_embedding' ''',(active['version'],)).fetchall()
        for row in rows:
            n=nodes[row['node_id']];value=json.loads(row['value'])
            if n['node_id'] in blocked or set(value['context_nodes']) & blocked:continue
            if not source_valid(n,nodes):continue
            entries.append((n,value))
        if not entries:raise ValueError('No effective semantic index; do not silently degrade')
        # All three methods rank the identical effective text/caption/table
        # objects with identical numbered-list context. Raster image duplicates
        # are excluded equally, not just from the dense channel.
        tokens={n['node_id']:tokenize(v['text']) for n,v in entries};df=Counter()
        for ts in tokens.values():df.update(set(ts))
        average=sum(map(len,tokens.values()))/len(tokens);terms=Counter(tokenize(question,True));bm25={}
        for key,ts in tokens.items():
            counts=Counter(ts);s=0
            for term,mult in terms.items():
                f=counts[term]
                if f:s+=mult*math.log(1+(len(tokens)-df[term]+.5)/(df[term]+.5))*f*2.5/(f+1.5*(.25+.75*len(ts)/max(1,average)))
            if {t for t in terms if t.startswith('figure_')} & set(ts):s+=15
            bm25[key]=s
        lexical_ids=sorted((k for k in bm25 if bm25[k]>0),key=lambda k:(-bm25[k],k))
        scores={}
        if mode!='lexical':
            vector=np.asarray(self.embedder.embed([question],'query')[0],dtype=np.float64)
            matrix=np.asarray([v['embedding'] for n,v in entries],dtype=np.float64)
            similarities=(matrix@vector)/(np.linalg.norm(matrix,axis=1)*np.linalg.norm(vector)+1e-12)
            scores={n['node_id']:float(s) for (n,v),s in zip(entries,similarities)}
        semantic_ids=sorted(scores,key=lambda k:(-scores[k],k))
        if mode=='lexical':ranked=lexical_ids
        elif mode=='semantic':ranked=semantic_ids
        else:
            rrf={}
            for channel in [lexical_ids[:20],semantic_ids[:20]]:
                for rank,key in enumerate(channel,1):rrf[key]=rrf.get(key,0)+1/(60+rank)
            ranked=sorted(rrf,key=lambda k:(-rrf[k],k))
        found=[];selected={n['node_id']:v for n,v in entries}
        for key in ranked[:top_k]:
            n=nodes[key];text,context=expanded(n,version['nodes'])
            found.append(dict(dict(node_id=key,kind=n['kind'],score=bm25[key] if mode=='lexical' else scores[key],cosine_similarity=scores.get(key),bm25_score=bm25[key],
                excerpt=text,context_nodes=context,source_type=n['source_type'],source_pdf_page=n['source_page'],
                package_pdf_page=n['package_page'],source_printed_page=n['source_printed_page'],bbox=n['bbox'],version=active['version'],pdf=version['pdf'],
                image=None,media_origin_source_page=None),**source_fields(n,version)))
        latest_blocked={r[0] for r in self.db.execute('SELECT node_id FROM revokes')}
        found=[e for e in found if e['node_id'] not in latest_blocked and not(set(e['context_nodes']) & latest_blocked)]
        return dict(query=question,**active,status='EVIDENCE_FOUND' if found else 'INSUFFICIENT_EVIDENCE',
                    answer_mode='semantic_evidence_excerpt',retrieval_mode=mode,evidence=found,embedding_model=EMBED_CONFIG['model'])
