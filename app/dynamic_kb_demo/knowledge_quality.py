"""Local, persistent, source-bound retrieval judgements (demo identities, no cloud)."""
import json
import re
import secrets
from .core import digest, now

REASONS = {'irrelevant':'与问题不相关', 'incorrect':'内容有误或过时',
           'unclear':'解释不清楚', 'source':'引用位置有误', 'other':'其他'}


def ensure(store):
    store.db.executescript('''
    CREATE TABLE IF NOT EXISTS workspace_quality_meta(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL);
    INSERT OR IGNORE INTO workspace_quality_meta VALUES(1,0);
    CREATE TABLE IF NOT EXISTS workspace_quality_votes(
      id TEXT PRIMARY KEY,actor TEXT NOT NULL,source_id TEXT NOT NULL,document_id TEXT NOT NULL,
      content_hash TEXT NOT NULL,location_hash TEXT NOT NULL,question TEXT NOT NULL,scope TEXT NOT NULL,
      value INTEGER NOT NULL CHECK(value IN (-1,0,1)),reason_code TEXT NOT NULL,reason TEXT NOT NULL,
      label TEXT NOT NULL,created TEXT NOT NULL,updated TEXT NOT NULL,seq INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS quality_source ON workspace_quality_votes(source_id,content_hash,value);
    CREATE INDEX IF NOT EXISTS quality_actor ON workspace_quality_votes(actor,scope);
    CREATE TABLE IF NOT EXISTS workspace_quality_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT,vote_id TEXT,actor TEXT,value INTEGER,reason_code TEXT,reason TEXT,time TEXT);
    CREATE TABLE IF NOT EXISTS workspace_quality_receipts(
      id TEXT PRIMARY KEY,actor TEXT NOT NULL,role TEXT NOT NULL,fingerprint TEXT NOT NULL,
      question TEXT NOT NULL,scope TEXT NOT NULL,evidence TEXT NOT NULL,created TEXT NOT NULL);
    ''')


def revision(store):
    return store.db.execute('SELECT revision FROM workspace_quality_meta WHERE id=1').fetchone()[0]


def actor(fields):
    value=fields.get('quality_actor','local-demo')
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',value):
        raise ValueError('评价身份无效，请刷新页面')
    return value


def scope(fields,options):
    # Engine and selected documents do not change the meaning of a judgement.
    image=fields.get('_query_image_path')
    return json.dumps(dict(**{k:options.get(k,'all') for k in ('device','category','jurisdiction','edition')},
        image=image.rsplit('\\',1)[-1].rsplit('/',1)[-1] if image else ''),sort_keys=True)


def normalized(question):
    q=question.casefold().replace('保留','保存').replace('多长时间','多久')
    return re.sub(r'[^\w\u4e00-\u9fff]','',q)


def similar(a,b):
    if normalized(a)==normalized(b):return True
    # Conservative lexical matching. Preserve numbers and equipment identifiers.
    identifiers=lambda q:set(re.findall(r'\d+(?:\.\d+)?|[a-z]+[-_][a-z0-9_-]+',q.casefold()))
    if identifiers(a)!=identifiers(b):return False
    from .hierarchical import terms
    x,y=set(terms(normalized(a))),set(terms(normalized(b)))
    return len(x&y)>=3 and len(x&y)/max(1,len(x|y))>=.72


def binding(node,lookup,documents):
    source_id=node.get('source_object_id',node['id']);source=lookup.get(source_id)
    if not source:return None
    doc=documents.get(source['document_id'])
    if not doc:return None
    related=[lookup[k] for k in source.get('related_ids',[]) if k in lookup]
    content=digest([source.get('source_hash') or source.get('text'),
        [(x['id'],x.get('source_hash') or x.get('text')) for x in related],
        {k:doc.get(k) for k in ('device','category','jurisdiction')}])
    location=digest([source.get(k) for k in ('source_url','page','bbox','section','location')])
    return dict(source_id=source_id,document_id=source['document_id'],content_hash=content,
        location_hash=location,label=doc.get('title',source['document_id']),
        source_url=source.get('source_url',''),location=source.get('location') or '第 '+str(source.get('page','?'))+' 页')


def current(v,b):
    return bool(b and v['content_hash']==b['content_hash'] and
        (v['reason_code']!='source' or v['location_hash']==b['location_hash']))


def apply(store,records,nodes,docs,fields,options):
    """Apply once, after threshold gates and graph fusion, before the evidence budget."""
    identity=actor(fields);query=fields['question'];query_scope=scope(fields,options)
    lookup={n['id']:n for n in nodes};documents={d['id']:d for d in docs}
    # Read the revision and votes in one SQLite snapshot.
    store.db.commit();store.db.execute('BEGIN')
    rev=revision(store)
    votes=[dict(r) for r in store.db.execute('SELECT * FROM workspace_quality_votes WHERE value!=0 AND scope=? ORDER BY seq DESC',(query_scope,))]
    store.db.commit()
    votes=[v for v in votes if similar(v['question'],query)]
    by_source={};mine=[]
    for v in votes:
        if v['document_id'] not in documents:continue
        b=binding(dict(id=v['source_id']),lookup,documents)
        valid=current(v,b)
        if v['actor']==identity:
            mine.append(dict(id=v['id'],label=v['label'],value=v['value'],reason=REASONS.get(v['reason_code'],'')+('：'+v['reason'] if v['reason'] else ''),
                stale=not valid,source_url=b['source_url'] if b else '',location=b['location'] if b else '原对象已移除'))
        if valid:by_source.setdefault(v['source_id'],{}).setdefault(v['actor'],v)
    output=[]
    for rank,n in enumerate(records,1):
        b=binding(n,lookup,documents);items=list(by_source.get(b['source_id'],{}).values()) if b else []
        ups=sum(v['value']==1 for v in items);downs=sum(v['value']==-1 for v in items)
        factor=max(.4,(1+.25*ups)/(1+.25*ups+.6*downs))
        own=next((v for v in items if v['actor']==identity),None)
        score=n.get('hybrid_rank_score',n['final_score'])
        output.append(dict(n,ranking_score_before_quality=score,ranking_score_after_quality=score*factor,
            quality=dict(up=ups,down=downs,factor=factor,my_vote=own['value'] if own else 0,
                my_vote_id=own['id'] if own else '',my_reason=own['reason'] if own else '',rank_before=rank)))
    output.sort(key=lambda n:(-n['ranking_score_after_quality'],n['quality']['rank_before']))
    for i,n in enumerate(output,1):n['quality']['rank_after']=i
    return output,dict(revision=rev,my_votes=mine,affected=sum(n['quality']['factor']<1 for n in output),
        notice='评价只适用于本问题或词面高度相似的问题及相同范围；在相关性筛选和图谱融合后降权，不删除资料。浏览器身份仅供演示。')


def receipt(store,result,nodes,docs,fields):
    lookup={n['id']:n for n in nodes};documents={d['id']:d for d in docs}
    entries={e['evidence_id']:binding(e,lookup,documents) for e in result['evidence']}
    identifier='QR-'+secrets.token_hex(16)
    store.db.execute('INSERT INTO workspace_quality_receipts VALUES(?,?,?,?,?,?,?,?)',
        (identifier,actor(fields),result['options']['role'],result['fingerprint'],result['question'],
         scope(fields,result['options']),json.dumps(entries,ensure_ascii=False),now()))
    result['quality_receipt']=identifier


def change(workspace,fields,role,retract=False):
    identity=actor(fields);db=workspace.db()
    try:
        docs,nodes,_,_=workspace.h.collection(db)
        documents={d['id']:d for d in docs if role in d.get('allowed_roles',['reader','editor','reviewer'])}
        lookup={n['id']:n for n in nodes if n['document_id'] in documents}
        db.db.commit();db.db.execute('BEGIN IMMEDIATE')
        if retract:
            row=db.db.execute('SELECT * FROM workspace_quality_votes WHERE id=?',(fields.get('vote_id',''),)).fetchone()
            if not row or row['actor']!=identity:raise PermissionError('只能撤销当前浏览器身份提交的评价')
            if row['document_id'] not in documents:raise PermissionError('当前角色无权访问这份资料')
            vote=dict(row);value=0;code=vote['reason_code'];reason=vote['reason'];matched=[vote]
        else:
            row=db.db.execute('SELECT * FROM workspace_quality_receipts WHERE id=?',(fields.get('receipt_id',''),)).fetchone()
            if not row or row['actor']!=identity or row['role']!=role:raise PermissionError('检索凭据无效或角色已变化，请重新检索')
            entry=json.loads(row['evidence']).get(fields.get('evidence_id',''))
            if not entry:raise ValueError('只能评价本次实际返回的证据')
            b=binding(dict(id=entry['source_id']),lookup,documents)
            if not b or b['content_hash']!=entry['content_hash'] or b['location_hash']!=entry['location_hash']:
                raise ValueError('资料内容、引用位置或访问范围已变化，请重新检索后评价')
            value=fields.get('value');code=fields.get('reason_code','');reason=fields.get('reason','')
            if type(value) is not int or value not in (-1,1):raise ValueError('评价值只能是有帮助或无帮助')
            if not isinstance(reason,str) or len(reason)>300:raise ValueError('评价说明最多 300 字')
            reason=reason.strip()
            if value==-1 and code not in REASONS:raise ValueError('请选择无帮助的原因')
            if value==1:code='';reason=''
            existing=[dict(v) for v in db.db.execute('SELECT * FROM workspace_quality_votes WHERE actor=? AND source_id=? AND scope=? AND value!=0 ORDER BY seq DESC',
                (identity,b['source_id'],row['scope']))]
            matched=[v for v in existing if current(v,b) and similar(v['question'],row['question'])]
            vote=matched[0] if matched else dict(id='QV-'+secrets.token_hex(12),actor=identity,
                **{k:b[k] for k in ('source_id','document_id','content_hash','location_hash','label')},
                question=row['question'],scope=row['scope'],created=now())
        unchanged=len(matched)==1 and matched[0]['value']==value and matched[0]['reason_code']==code and matched[0]['reason']==reason
        if not unchanged:
            for old in matched:db.db.execute('UPDATE workspace_quality_votes SET value=0 WHERE id=?',(old['id'],))
            db.db.execute('INSERT INTO workspace_quality_events(vote_id,actor,value,reason_code,reason,time) VALUES(?,?,?,?,?,?)',
                (vote['id'],identity,value,code,reason,now()))
            seq=db.db.execute('SELECT last_insert_rowid()').fetchone()[0]
            values=[vote[k] for k in ('id','actor','source_id','document_id','content_hash','location_hash','question','scope')]
            values += [value,code,reason,vote['label'],vote['created'],now(),seq]
            db.db.execute('INSERT OR REPLACE INTO workspace_quality_votes VALUES('+','.join('?' for _ in values)+')',values)
            db.db.execute('UPDATE workspace_quality_meta SET revision=revision+1 WHERE id=1')
        rev=revision(db);db.db.commit()
        return dict(vote_id=vote['id'],quality_revision=rev,changed=not unchanged,
            notice='评价已撤销' if retract else '评价已保存；重复评价不会累积惩罚')
    except Exception:
        db.db.rollback();raise
    finally:db.close()
