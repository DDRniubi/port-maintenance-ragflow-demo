"""Readable status for published versions and drafts; never activates a revision."""


def catalog_rows(remote, documents, drafts, role, previous_ids=(), syncing_ids=(), failed_ids=(), paused_ids=(), stopping_ids=()):
    by_id = {d['id']: d for d in documents}
    published = set(by_id)
    latest = {}
    for draft in sorted(drafts, key=lambda d: (d['revision'], d.get('created', '')), reverse=True):
        if draft['state'] != 'DRAFT':
            continue
        metadata = draft['payload']['metadata']
        if role not in metadata.get('allowed_roles', ['reader', 'editor', 'reviewer']):
            continue
        identifier = draft['document_id']
        if identifier in published and draft['revision'] <= by_id[identifier].get('revision', 0):
            continue  # An abandoned old draft is not a pending successor of the active version.
        if identifier not in by_id and identifier in previous_ids:
            continue  # A hidden/revoked published document must not reappear via a draft.
        latest.setdefault(identifier, draft)
        by_id.setdefault(identifier, metadata)
    previous_ids = set(previous_ids)
    syncing_ids = set(syncing_ids)
    failed_ids = set(failed_ids)
    paused_ids = set(paused_ids);stopping_ids = set(stopping_ids)
    rows = []
    for identifier, d in by_id.items():
        active = identifier in published
        snapshot = d.get('_graph_snapshot') or {}
        if not active:
            graph = dict(code='none', label='发布后生效')
        elif d.get('graph_index_signature'):
            graph = dict(code='legacy', label='既有 GraphRAG')
        elif d.get('graph_snapshot_id'):
            count = len(snapshot.get('relations', []))
            graph = dict(code='ready' if count else 'empty', label=f'{count} 条关系' if count else '已处理 · 0 条关系')
        else:
            graph = dict(code='none', label='未建图')
        item = dict(remote.get(identifier, {}))
        synced = bool(active and item.get('synced'))
        sync_code = ('draft' if not active else 'ready' if synced
                     else {'REMOVED':'removed','FAILED':'removal_failed','REMOVING':'removing'}.get(item.get('removal_state')) if item.get('removal_state')
                     else 'paused' if identifier in paused_ids else 'stopping' if identifier in stopping_ids
                     else 'syncing' if identifier in syncing_ids else 'failed' if identifier in failed_ids
                     else 'outdated' if identifier in previous_ids else 'pending')
        draft = latest.get(identifier)
        draft_info = None
        if draft:
            payload = draft['payload']
            draft_info = dict(id=draft['id'], version=payload['metadata'].get('edition', 'W'+str(draft['revision'])),
                              graph_state=payload.get('graph_update', {}).get('status'),
                              issues=len(payload.get('issues', [])), created=draft.get('created', ''))
        item.update(id=identifier, title=d['title'], category=d.get('category'), published=active,
                    version=d.get('edition') if active else None, synced=synced, sync_state=sync_code,
                    graph=graph, draft=draft_info)
        rows.append(item)
    return sorted(rows, key=lambda d: (not d['published'], d['title'], d['id']))


def add_catalog(workspace, value, documents, role):
    from .client import Client
    import json
    db = workspace.db()
    try:
        drafts = []
        for row in db.db.execute("SELECT id,document_id,revision,state,created,payload FROM workspace_revisions WHERE state='DRAFT'"):
            draft = dict(row)
            draft['payload'] = json.loads(draft['payload'])
            drafts.append(draft)
        # Include all registered IDs for the hidden/revoked-draft guard. Keep them private.
        registered = {r[0] for r in db.db.execute('SELECT id FROM hierarchy_documents')}
        synced_before = {r[0] for r in db.db.execute('SELECT DISTINCT document_id FROM ragflow_manifests WHERE scope=?', (Client().scope,))}
        syncing = set();failed = set();paused = set();stopping = set();seen = set()
        for task in value['tasks']:
            if not task['id'].startswith('RF-'):
                continue
            result=task.get('result') or {}
            ids=set(result.get('document_ids', [])) or {r['document_id'] for r in result.get('reports', [])}
            ids-=seen;seen.update(ids)
            if task['state'] in ('QUEUED', 'RUNNING'):
                syncing.update(ids)
            elif task['state'] in ('PAUSED', 'PAUSING'):
                paused.update(ids)
            elif task['state'] == 'CANCELLING':
                stopping.update(ids)
            elif task['state'] in ('FAILED', 'INTERRUPTED'):
                failed.update(ids)
        # The guard IDs and prior-sync IDs have different meanings: apply the guard
        # before passing only actual historical sync IDs to the display builder.
        visible = {d['id'] for d in documents}
        drafts = [d for d in drafts if d['document_id'] in visible or d['document_id'] not in registered]
        remote = {d['id']: d for d in value['documents']}
        value['documents'] = catalog_rows(remote, documents, drafts, role, synced_before, syncing, failed, paused, stopping)
        value['summary'] = dict(published=len(documents), synced=sum(d['synced'] for d in value['documents']),
                                pending=sum(d['published'] and not d['synced'] for d in value['documents']),
                                drafts=sum(bool(d['draft']) for d in value['documents']))
        return value
    finally:
        db.close()
