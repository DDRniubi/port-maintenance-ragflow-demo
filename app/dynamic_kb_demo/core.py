from __future__ import annotations
import hashlib,json,math,re,sqlite3,time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from PIL import Image
import pdfplumber
import pypdfium2 as pdfium

CONFIG={'parser':'pdf-char-layout-v1','tokens':'bilingual-lexical-v1',
        'image_feature':'rgb-12x12-v1','summary':'extractive-first-140-v1'}
def digest(x):
    if not isinstance(x,bytes):x=json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(x).hexdigest()
def norm(s):return re.sub(r'\s+',' ',s).strip()
def now():return datetime.now(timezone.utc).isoformat()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')

GLOSSARY={'钢丝绳':['wire','rope'],'钢丝':['wire'],'目视':['visual'],'检查':['inspection'],
 '外层':['outside','outer'],'断丝':['broken','wires'],'状态':['condition'],
 '润滑':['lubrication','lubricants'],'作用':['functions'],'费用':['cost'],
 '材料':['material'],'记录':['record','reports'],'说明':['reports'],
 '版本':['version'],'来源':['source'],'图片':['figure','image'],
 '编号':['record_id'],'信息':['data'],'日期':['date'],'签名':['signed'],
 '检查人':['inspector'],'表':['table']}
def tokenize(s,expand=False):
    s=s.lower();tokens=re.findall(r'[a-z]+(?:[_-][a-z0-9]+)*|\d+(?:\.\d+)?',s)
    for a,b in re.findall(r'(?:图|figure\s*)(\d+)\s*[-－]\s*(\d+)',s):tokens+=['figure_'+a+'_'+b]
    if expand:
        for phrase,terms in GLOSSARY.items():
            if phrase in s:tokens+=terms
    return tokens

def source_fields(node,version):
    """Supplemental/edit revisions cite their own immutable source, not the old PDF."""
    if not node.get('source_file'):
        return {}
    return dict(pdf=node['source_file'],source_file=node['source_file'],
        source_document_id=node.get('document_id',version['doc_id']),
        document_revision=node.get('document_revision'),source_anchor=node.get('source_anchor',''),
        feedback_scope=node.get('feedback_scope'),source_references=node.get('source_references',[]),
        related_source_page=node.get('related_source_page'),source_type=node['source_type'])

def source_valid(node,nodes):
    return all(r['node_id'] in nodes and nodes[r['node_id']]['content_hash']==r['content_hash'] for r in node.get('source_references',[]))

def _lines(chars):
    # Some edited PDFs retain invisible space-only text runs beneath replacement
    # text. Discard only blanks whose centers lie inside a real glyph at the
    # same baseline; otherwise they corrupt identifiers such as record_id.
    glyphs={}
    for ch in chars:
        if ch['text'].strip():glyphs.setdefault(round(ch['top']/3),[]).append(ch)
    cleaned=[]
    for ch in chars:
        if not ch['text'].strip():
            center=(ch['x0']+ch['x1'])/2;k=round(ch['top']/3)
            if any(abs(g['top']-ch['top'])<3 and g['x0']<center<g['x1'] for key in (k-1,k,k+1) for g in glyphs.get(key,[])):continue
        cleaned.append(ch)
    chars=cleaned
    groups=[]
    for ch in sorted(chars,key=lambda x:(x['top'],x['x0'])):
        if not groups or abs(ch['top']-groups[-1][0]['top'])>3:
            groups.append([ch])
        else:groups[-1].append(ch)
    result=[]
    for group in groups:
        text=norm(''.join(c['text'] for c in sorted(group,key=lambda c:c['x0'])))
        if text:result.append(dict(text=text,x0=min(c['x0'] for c in group),x1=max(c['x1'] for c in group),
            top=min(c['top'] for c in group),bottom=max(c['bottom'] for c in group)))
    return result

def parse_pdf(pdf,manifest,assets):
    """Parse actual PDF bytes. Never reads fixture changes or expected answers."""
    pdf=Path(pdf);assets=Path(assets);assets.mkdir(parents=True,exist_ok=True)
    if digest(pdf.read_bytes())!=manifest['sha256']:raise ValueError('PDF hash differs from manifest')
    nodes=[];render=pdfium.PdfDocument(pdf)
    try:
        with pdfplumber.open(pdf) as document:
            for mapping in manifest['source']['page_mapping']:
                physical=mapping['package_pdf_page'];source=mapping['source_pdf_page'];page=document.pages[physical-1]
                chapter='chapter-'+mapping['source_printed_page'].split('-')[0]
                tables=page.find_tables();boxes=[t.bbox for t in tables]
                def inside(c,box):return box[0]-1<=c['x0'] and c['x1']<=box[2]+1 and box[1]-1<=c['top'] and c['bottom']<=box[3]+1
                chars=[c for c in page.chars if c['top']>=70 and c['bottom']<735 and not any(inside(c,b) for b in boxes)]
                lines=_lines(chars);blocks=[]
                for line in lines:
                    if not blocks or line['top']-blocks[-1][-1]['bottom']>7:
                        blocks.append([line])
                    else:blocks[-1].append(line)
                def add(kind,text,box,**extra):
                    # A location key is only a proposal. Cross-version alignment below
                    # independently checks content or a unique nearby source anchor.
                    key=f"p{source}-{kind}-y{round(box[1]/8)*8}-x{round(box[0]/8)*8}"
                    figure=re.search(r'Figure\s+(\d+)[-–](\d+)',text,re.I)
                    if kind=='caption' and figure:
                        key=f"p{source}-caption-figure-{figure.group(1)}-{figure.group(2)}"
                    node=dict(node_id=key,kind=kind,text=norm(text),source_page=source,package_page=physical,
                        source_printed_page=mapping['source_printed_page'],chapter=chapter,bbox=[round(v,2) for v in box],
                        source_type='demo_revision' if 'DEMO' in text else 'official_excerpt',**extra)
                    node['content_hash']=digest(dict(kind=kind,text=node['text'],image_hash=extra.get('image_hash')))
                    nodes.append(node);return node
                for block in blocks:
                    text=' '.join(x['text'] for x in block)
                    if not text:continue
                    kind='caption' if re.match(r'(Figure\s+\d|DEMO replacement)',text) else 'text'
                    add(kind,text,[min(x['x0'] for x in block),block[0]['top'],max(x['x1'] for x in block),block[-1]['bottom']])
                for t in tables:
                    rows=t.extract();add('table','\n'.join(' | '.join(norm(v or '') for v in row) for row in rows),t.bbox,cells=rows)
                page_image=None
                for image in page.images:
                    box=(image['x0'],image['top'],image['x1'],image['bottom'])
                    if box[2]-box[0]<25 or box[3]-box[1]<25:continue
                    if page_image is None:page_image=render[physical-1].render(scale=1.5).to_pil().convert('RGB')
                    crop=page_image.crop(tuple(round(v*1.5) for v in box))
                    image_hash=digest(crop.tobytes()+str(crop.size).encode());path=assets/(image_hash+'.png')
                    if not path.exists():crop.save(path)
                    captions=[n for n in nodes if n['source_page']==source and n['kind']=='caption' and 0<=n['bbox'][1]-box[3]<60]
                    caption=min(captions,key=lambda n:n['bbox'][1]) if captions else None
                    node=add('image',caption['text'] if caption else '',box,image_hash=image_hash,image_path=str(path.resolve()),
                             caption_node=caption['node_id'] if caption else None)
                    match=re.search(r'(?:physical\s+PDF|PDF)\s+p(\d+)',node['text'],re.I)
                    node['media_origin_source_page']=int(match.group(1)) if match else source
    finally:
        render.close()
    ids=[n['node_id'] for n in nodes]
    if len(ids)!=len(set(ids)):raise ValueError('Ambiguous source anchors; manual alignment required')
    return sorted(nodes,key=lambda n:(n['source_page'],n['bbox'][1],n['kind']))

def align(old,new):
    """One-to-one matching confined to the same page and object type."""
    used=set();output=[]
    for node in new:
        possible=[o for o in old if o['node_id'] not in used and o['kind']==node['kind'] and o['source_page']==node['source_page']]
        same=[o for o in possible if o['content_hash']==node['content_hash']]
        candidate=same[0] if len(same)==1 else None
        if candidate is None:
            anchors=[o for o in possible if abs(o['bbox'][1]-node['bbox'][1])<5 and abs(o['bbox'][0]-node['bbox'][0])<(150 if node['kind']=='caption' else 12)]
            if len(anchors)>1:raise ValueError('Ambiguous same-position match; manual review required')
            candidate=anchors[0] if anchors else None
        node=dict(node)
        if candidate:node['node_id']=candidate['node_id'];used.add(candidate['node_id'])
        output.append(node)
    # Caption links are resolved from geometry after alignment, never from truth labels.
    for n in output:
        if n['kind']=='image':
            captions=[c for c in output if c['source_page']==n['source_page'] and c['kind']=='caption' and 0<=c['bbox'][1]-n['bbox'][3]<60]
            n['caption_node']=min(captions,key=lambda c:c['bbox'][1])['node_id'] if captions else None
    return output

class Store:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path);self.db.row_factory=sqlite3.Row
        self.db.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY,doc_id TEXT,base TEXT,state TEXT,manifest_hash TEXT,nodes TEXT,stats TEXT,pdf TEXT);
        CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY,node_id TEXT,kind TEXT,input_hash TEXT,value TEXT);
        CREATE TABLE IF NOT EXISTS members(version TEXT,artifact TEXT,PRIMARY KEY(version,artifact));
        CREATE TABLE IF NOT EXISTS dependencies(artifact TEXT,input_id TEXT,PRIMARY KEY(artifact,input_id));
        CREATE TABLE IF NOT EXISTS reviews(version TEXT PRIMARY KEY,manifest_hash TEXT,reviewer TEXT,time TEXT);
        CREATE TABLE IF NOT EXISTS release_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),version TEXT,generation INTEGER);
        CREATE TABLE IF NOT EXISTS releases(generation INTEGER PRIMARY KEY,version TEXT,previous TEXT,time TEXT);
        CREATE TABLE IF NOT EXISTS revokes(node_id TEXT PRIMARY KEY,reason TEXT,time TEXT);
        ''');self.db.commit()
    def close(self):self.db.close()
    def state(self):
        row=self.db.execute('SELECT * FROM release_state').fetchone()
        return dict(row) if row else dict(version=None,generation=0)
    def version(self,v):
        row=self.db.execute('SELECT * FROM versions WHERE id=?',(v,)).fetchone()
        if not row:raise ValueError('Unknown version: '+v)
        row=dict(row);row['nodes']=json.loads(row['nodes']);row['stats']=json.loads(row['stats']);return row
    def stage(self,pdf,manifest,assets,base=None):
        started=time.perf_counter();nodes=parse_pdf(pdf,manifest,assets)
        if base:nodes=align(self.version(base)['nodes'],nodes)
        return Store.stage_nodes(self,nodes,manifest,pdf,base,time.perf_counter()-started)
    def stage_nodes(self,nodes,manifest,pdf,base=None,parse_seconds=0):
        """Use the same dependency/version machinery for parsed PDFs, edits and feedback."""
        v=manifest['version_id'];doc=manifest['doc_id']
        if self.db.execute('SELECT 1 FROM versions WHERE id=?',(v,)).fetchone():raise ValueError('Version already exists; immutable staged revision')
        if len({n['node_id'] for n in nodes})!=len(nodes):raise ValueError('Duplicate source object identifier')
        if digest(Path(pdf).read_bytes())!=manifest['sha256']:raise ValueError('Source PDF hash differs from manifest')
        old=self.version(base)['nodes'] if base else []
        if base and self.version(base)['doc_id']!=doc:raise ValueError('Base belongs to another document')
        before={n['node_id']:n for n in old};after={n['node_id']:n for n in nodes}
        changes=[]
        for k in sorted(set(before)|set(after)):
            a=before.get(k);b=after.get(k)
            change='added' if a is None else 'deleted' if b is None else 'modified' if a['content_hash']!=b['content_hash'] or any(a.get(k)!=b.get(k) for k in ('document_revision','feedback_scope','source_references','source_file_hash')) else 'moved' if a['bbox']!=b['bbox'] or a['package_page']!=b['package_page'] else 'unchanged'
            changes.append(dict(node_id=k,kind=(b or a)['kind'],source_page=(b or a)['source_page'],change=change))
        stats=dict(version=v,base=base,source_nodes=len(nodes),changes=changes,created=[],reused=[],parse_seconds=parse_seconds)
        outputs=[];by_node={}
        started_artifact=time.perf_counter()
        def artifact(node_id,kind,inputs,context,value_fn):
            fingerprint=digest(dict(inputs=inputs,context=context,config=CONFIG,kind=kind,node_id=node_id,doc_id=doc))
            aid=digest([node_id,kind,fingerprint]);found=self.db.execute('SELECT * FROM artifacts WHERE id=?',(aid,)).fetchone()
            if found:value=json.loads(found['value']);stats['reused'].append(dict(id=aid,node_id=node_id,kind=kind))
            else:
                value=value_fn();self.db.execute('INSERT INTO artifacts VALUES(?,?,?,?,?)',(aid,node_id,kind,fingerprint,json.dumps(value,ensure_ascii=False)))
                stats['created'].append(dict(id=aid,node_id=node_id,kind=kind))
                for dependency in inputs:self.db.execute('INSERT OR IGNORE INTO dependencies VALUES(?,?)',(aid,dependency))
            self.db.execute('INSERT INTO members VALUES(?,?)',(v,aid));outputs.append(aid)
            return aid,value
        for n in nodes:
            raw='raw:'+digest([n['node_id'],n['content_hash']])
            deps=[raw];context=dict(chapter=n['chapter'],source_type=n['source_type'])
            if n.get('source_references'):
                deps+=['raw:'+digest([r['node_id'],r['content_hash']]) for r in n['source_references']]
            for key in ('document_id','document_revision','feedback_scope','source_references'):
                if key in n:context[key]=n[key]
            if n['kind']=='image' and n.get('caption_node'):
                cap=after[n['caption_node']];deps+=['raw:'+digest([cap['node_id'],cap['content_hash']])]
            kind='image_descriptor' if n['kind']=='image' else 'lexical_index'
            def compute(n=n):
                if n['kind']=='image':
                    with Image.open(n['image_path']) as im:feature=list(im.convert('RGB').resize((12,12)).getdata())
                    return dict(text=n['text'],tokens=tokenize(n['text']),image_hash=n['image_hash'],rgb_12x12=feature)
                return dict(text=n['text'],tokens=tokenize(n['text']))
            aid,value=artifact(n['node_id'],kind,deps,context,compute);by_node[n['node_id']]=aid
        chapter_artifacts=[]
        for chapter in sorted({n['chapter'] for n in nodes}):
            children=[n for n in nodes if n['chapter']==chapter];inputs=[by_node[n['node_id']] for n in children]
            aid,value=artifact(chapter,'chapter_card',inputs,dict(title=chapter),lambda children=children:dict(
                text=' '.join(n['text'][:140] for n in children if n['text']),children=[n['node_id'] for n in children]))
            chapter_artifacts.append(aid)
        artifact('document','document_card',chapter_artifacts,dict(title=manifest['source']['title']),
            lambda:dict(title=manifest['source']['title'],chapters=sorted({n['chapter'] for n in nodes})))
        stats['artifact_seconds']=time.perf_counter()-started_artifact
        stats['total_artifacts']=len(outputs);stats['reuse_rate']=len(stats['reused'])/len(outputs)
        stats['reuse_by_type']={kind:dict(reused=sum(a['kind']==kind for a in stats['reused']),created=sum(a['kind']==kind for a in stats['created'])) for kind in sorted({a['kind'] for a in stats['created']+stats['reused']})}
        binding=digest(dict(doc_id=doc,version=v,base=base,nodes=[{k:n[k] for k in ['node_id','content_hash','source_page','package_page','bbox','source_file','document_id','document_revision','feedback_scope','source_references','source_file_hash'] if k in n} for n in nodes],artifacts=sorted(outputs),config=CONFIG,pdf_sha256=manifest['sha256']))
        self.db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?)',(v,doc,base,'REVIEW_REQUIRED',binding,json.dumps(nodes,ensure_ascii=False),json.dumps(stats,ensure_ascii=False),str(Path(pdf).resolve())))
        self.db.commit();return self.version(v)
    def approve(self,v,binding,reviewer):
        version=self.version(v)
        if version['manifest_hash']!=binding:raise ValueError('Review refers to stale manifest')
        if version['state']!='REVIEW_REQUIRED':raise ValueError('Not awaiting review')
        count=self.db.execute('SELECT count(*) FROM members WHERE version=?',(v,)).fetchone()[0]
        if count!=version['stats']['total_artifacts']:raise ValueError('Incomplete artifact membership')
        dangling=self.db.execute('''SELECT count(*) FROM dependencies d JOIN members m ON m.artifact=d.artifact
          WHERE m.version=? AND d.input_id NOT LIKE 'raw:%' AND NOT EXISTS
          (SELECT 1 FROM members a WHERE a.version=m.version AND a.artifact=d.input_id)''',(v,)).fetchone()[0]
        if dangling:raise ValueError('Dependency closure incomplete')
        for n in version['nodes']:
            if n['kind']=='image' and not Path(n['image_path']).exists():raise ValueError('Missing image')
            if n.get('source_file_hash') and (not Path(n['source_file']).exists() or digest(Path(n['source_file']).read_bytes())!=n['source_file_hash']):raise ValueError('Source revision file changed after indexing')
        self.db.execute('INSERT INTO reviews VALUES(?,?,?,?)',(v,binding,reviewer,now()))
        self.db.execute("UPDATE versions SET state='READY' WHERE id=?",(v,));self.db.commit()
    def publish(self,v,expected_base,binding,on_publish=None):
        try:
            self.db.execute('BEGIN IMMEDIATE');version=self.version(v);active=self.state()
            if active['version']!=expected_base or version['base']!=expected_base:raise ValueError('Publication baseline conflict')
            approval=self.db.execute('SELECT * FROM reviews WHERE version=?',(v,)).fetchone()
            if version['state']!='READY' or not approval:raise ValueError('Valid review required before publication')
            if binding!=version['manifest_hash'] or approval['manifest_hash']!=binding:raise ValueError('Manifest mismatch')
            g=active['generation']+1
            self.db.execute('INSERT OR REPLACE INTO release_state VALUES(1,?,?)',(v,g))
            self.db.execute('INSERT INTO releases VALUES(?,?,?,?)',(g,v,expected_base,now()))
            if on_publish:on_publish(g)
            self.db.execute("UPDATE versions SET state='PUBLISHED' WHERE id=?",(v,));self.db.commit();return self.state()
        except Exception:self.db.rollback();raise
    def revoke(self,node_id,reason):
        self.db.execute('INSERT OR REPLACE INTO revokes VALUES(?,?,?)',(node_id,reason,now()));self.db.commit()
    def query(self,question,top_k=5):
        active=self.state()
        if not active['version']:raise ValueError('No published version')
        v=self.version(active['version']);revoked={r[0] for r in self.db.execute('SELECT node_id FROM revokes')}
        # This prototype retrieves leaf evidence only. Cards are not used to answer
        # and cannot bypass a revoked leaf. No generated-answer cache exists.
        rows=[];current_nodes={n['node_id']:n for n in v['nodes']}
        for n in v['nodes']:
            if n['node_id'] in revoked or (n.get('caption_node') in revoked):continue
            if not source_valid(n,current_nodes):continue
            kind='image_descriptor' if n['kind']=='image' else 'lexical_index'
            a=self.db.execute('''SELECT a.* FROM artifacts a JOIN members m ON a.id=m.artifact
              WHERE m.version=? AND a.node_id=? AND a.kind=?''',(v['id'],n['node_id'],kind)).fetchone()
            if a:rows.append((n,json.loads(a['value'])))
        query=tokenize(question,True);terms=Counter(query)
        required={x for x in query if x in {'record_id','document_version'} or x.startswith('demo-rope-')}
        available={token for n,a in rows for token in a['tokens']}
        if required and not required.issubset(available):
            return dict(query=question,**active,status='INSUFFICIENT_EVIDENCE',answer_mode='local_evidence_excerpt',evidence=[],missing_terms=sorted(required-available))
        df=Counter();length=sum(len(a['tokens']) for n,a in rows)/max(1,len(rows))
        for n,a in rows:df.update(set(a['tokens']))
        scored=[]
        for n,a in rows:
            counts=Counter(a['tokens']);score=0
            for term,mult in terms.items():
                tf=counts[term]
                if tf:score+=mult*math.log(1+(len(rows)-df[term]+.5)/(df[term]+.5))*tf*2.5/(tf+1.5*(.25+.75*len(a['tokens'])/max(1,length)))
            # Explicit figure identifiers are exact lexical keys, not truth labels.
            figure_terms={x for x in query if x.startswith('figure_')}
            if figure_terms & set(a['tokens']):score+=15
            if score>0:scored.append((score,n))
        scored.sort(key=lambda x:(-x[0],x[1]['node_id']))
        result=[]
        for score,n in scored[:top_k]:
            text=n['text'];context_nodes=[];bbox=list(n['bbox'])
            # A lead-in ending with ':' must travel with its numbered list.
            # Expand from actual adjacent nodes, not evaluation answers.
            if n['kind']=='text' and text.rstrip().endswith(':'):
                following=sorted((x for x in v['nodes'] if x['source_page']==n['source_page'] and x['bbox'][1]>n['bbox'][1] and x['kind']=='text'),key=lambda x:x['bbox'][1])
                for child in following:
                    if not re.match(r'^\(\d+\)',child['text']):break
                    if child['node_id'] in revoked:break
                    context_nodes.append(child['node_id']);text+='\n'+child['text']
                    bbox=[min(bbox[0],child['bbox'][0]),min(bbox[1],child['bbox'][1]),max(bbox[2],child['bbox'][2]),max(bbox[3],child['bbox'][3])]
            result.append(dict(dict(node_id=n['node_id'],kind=n['kind'],score=score,excerpt=text,context_nodes=context_nodes,
                source_type=n['source_type'],source_pdf_page=n['source_page'],package_pdf_page=n['package_page'],
                source_printed_page=n['source_printed_page'],bbox=bbox,version=v['id'],pdf=v['pdf'],
                image=n.get('image_path'),media_origin_source_page=n.get('media_origin_source_page')),**source_fields(n,v)))
        # Last check uses current revocations, even if a publication occurs later.
        blocked={r[0] for r in self.db.execute('SELECT node_id FROM revokes')}
        result=[n for n in result if n['node_id'] not in blocked and not (set(n.get('context_nodes',[])) & blocked)]
        return dict(query=question,**active,status='EVIDENCE_FOUND' if result else 'INSUFFICIENT_EVIDENCE',
                    answer_mode='local_evidence_excerpt',evidence=result)
