"""Source-scoped remote cleanup; retain local files and journal partial failures."""
import json
from dynamic_kb_demo.core import digest, now
from .client import RagflowError


def draft_metadata(workspace,identifier,role):
    """Full source cleanup is safe only for a document that has NEVER published."""
    draft=workspace.action('draft',dict(id=identifier),role)
    if draft['state'] not in ('DRAFT','DISCARDED'):raise ValueError('请选择未发布或已删除的草稿')
    metadata=draft['payload']['metadata'];document_id=metadata['id'];db=workspace.db()
    try:
        published=db.db.execute("SELECT 1 FROM workspace_revisions WHERE document_id=? AND state='PUBLISHED' UNION SELECT 1 FROM hierarchy_documents WHERE id=? LIMIT 1",(document_id,document_id)).fetchone()
    finally:db.close()
    if published or any(d['id']==document_id for d in workspace.collection()[0]):raise ValueError('这份资料已有发布版本，不能按草稿清理整份资料；请使用资料清单的移除入口')
    return metadata


def backfill(db, scope):
    # Old releases predate explicit ownership. Recover references for ALL versions
    # and ALL documents, including revoked/hidden ones, before considering sharing.
    for row in db.db.execute('SELECT document_id,payload FROM ragflow_manifests WHERE scope=?',(scope,)).fetchall():
        manifest=json.loads(row['payload']);datasets=manifest['datasets']
        bindings=[('overview',datasets['overview_id'],manifest['overview']['remote_document']),
                  ('archive',datasets['archive_id'],manifest['archive_document'])]
        bindings += [('content',datasets['content_id'],r['remote_document']) for r in manifest['records']]
        for kind,dataset,remote in bindings:
            db.db.execute('INSERT OR IGNORE INTO ragflow_item_owners SELECT scope,kind,signature,? FROM ragflow_items WHERE scope=? AND kind=? AND dataset_id=? AND remote_document=?',
                          (row['document_id'],scope,kind,dataset,remote))
    db.db.commit()


def plan(index, metadata):
    client=index.client_factory();db=index.db();identifier=metadata['id']
    try:
        backfill(db,client.scope)
        row=db.db.execute('SELECT state,payload FROM ragflow_removals WHERE scope=? AND document_id=?',(client.scope,identifier)).fetchone()
        if row and row['state']!='REMOVED':
            value=json.loads(row['payload'])
        else:
            items=[]
            for item in db.db.execute('SELECT i.* FROM ragflow_items i JOIN ragflow_item_owners o ON i.scope=o.scope AND i.kind=o.kind AND i.signature=o.signature WHERE o.scope=? AND o.document_id=? ORDER BY i.kind,i.signature',(client.scope,identifier)).fetchall():
                owners=[r[0] for r in db.db.execute('SELECT document_id FROM ragflow_item_owners WHERE scope=? AND kind=? AND signature=? ORDER BY document_id',(client.scope,item['kind'],item['signature']))]
                items.append(dict(kind=item['kind'],signature=item['signature'],dataset_id=item['dataset_id'],remote_document=item['remote_document'],shared=any(o!=identifier for o in owners),owners=owners))
            versions=[r[0] for r in db.db.execute('SELECT signature FROM ragflow_manifests WHERE scope=? AND document_id=? ORDER BY signature',(client.scope,identifier))]
            value=dict(document_id=identifier,title=metadata['title'],version=metadata.get('edition'),scope=client.scope,items=items,versions=versions)
            value['binding']=digest(value)
            value.update(completed=[],started=None)
        return value
    finally:db.close()


def public_plan(value):
    labels={'overview':'文档级索引','content':'内容级索引','archive':'原文件留存','image':'图片向量索引'}
    groups=[dict(kind=k,label=label,delete=sum(i['kind']==k and not i['shared'] for i in value['items']),keep_shared=sum(i['kind']==k and i['shared'] for i in value['items'])) for k,label in labels.items()]
    return dict(document_id=value['document_id'],title=value['title'],version=value['version'],binding=value['binding'],groups=groups,
                versions=len(value['versions']),delete_count=sum(g['delete'] for g in groups),shared_count=sum(g['keep_shared'] for g in groups),
                remaining=sum(not i['shared'] and i['remote_document'] not in value['completed'] for i in value['items']))


def execute(index,metadata,binding,progress=None):
    with index.lock:
        value=plan(index,metadata)
        if value['binding']!=binding:raise ValueError('资料同步记录已变化，请重新查看移除范围后确认')
        if not value['items'] and not value['versions']:raise ValueError('这份资料没有可移除的同步记录')
        client=index.client_factory();db=index.db();identifier=metadata['id']
        def save(state):
            db.db.execute('INSERT OR REPLACE INTO ragflow_removals VALUES(?,?,?,?,?)',(client.scope,identifier,state,json.dumps(value,ensure_ascii=False),now()));db.db.commit()
        try:
            value['started']=value['started'] or now();save('REMOVING')
            # Invalidate every release BEFORE the first remote mutation. A partial
            # failure cannot leave a stale "synced" label or retrieval whitelist.
            db.db.execute('DELETE FROM ragflow_manifests WHERE scope=? AND document_id=?',(client.scope,identifier));db.db.commit()
            targets=[i for i in value['items'] if not i['shared']]
            for pos,item in enumerate(targets):
                if item['remote_document'] not in value['completed']:
                    client.delete_documents(item['dataset_id'],[item['remote_document']])
                    value['completed'].append(item['remote_document']);save('REMOVING')
                db.db.execute('DELETE FROM ragflow_items WHERE scope=? AND kind=? AND signature=?',(client.scope,item['kind'],item['signature']));db.db.commit()
                if progress:progress(int(5+90*(pos+1)/max(1,len(targets))),f'正在移除远程条目 {pos+1}/{len(targets)}')
            db.db.execute('DELETE FROM ragflow_item_owners WHERE scope=? AND document_id=?',(client.scope,identifier));db.db.commit()
            save('REMOVED');return public_plan(value)
        except Exception:
            save('FAILED');raise
        finally:db.close()
