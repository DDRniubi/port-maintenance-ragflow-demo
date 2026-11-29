"""Read-only explanations of the current published document graph snapshot."""
import json
from . import graph_updates as gu
from .core import norm


def visible(documents,role):
    return [d for d in documents if d.get('_graph_snapshot') and role in d.get('allowed_roles',['reader','editor','reviewer']) and d.get('references_valid',True)]


def catalog(documents,role):
    result=[]
    for d in visible(documents,role):
        s=d['_graph_snapshot'];diff=s['diff']
        result.append(dict(id=d['id'],title=d['title'],version=d['edition'],created=s['created'],
            added=len(diff['added']),removed=len(diff['removed']),retained=diff['retained']))
    return sorted(result,key=lambda d:(d['created'],d['id']),reverse=True)


def entities(relations):
    return {(r[side+'_type'],norm(r[side]).casefold()) for r in relations for side in ('subject','object')}


def report(workspace,identifier,role):
    documents,nodes,_,fingerprint=workspace.collection()
    d=next((d for d in visible(documents,role) if d['id']==identifier),None)
    if d is None:raise PermissionError('该资料没有当前角色可查看的已发布领域图谱；未发布的建图请在修订与发布中查看。')
    s=d['_graph_snapshot'];diff=s['diff'];previous_id=None;previous_nodes={};previous_version=None
    db=workspace.db()
    try:
        revisions=[json.loads(row[0]) for row in db.db.execute("SELECT payload FROM workspace_revisions WHERE document_id=? AND state='PUBLISHED' ORDER BY rowid DESC",(identifier,))]
        current=next((p for p in revisions if p['metadata'].get('graph_snapshot_id')==d['graph_snapshot_id']),None)
        if current:previous_id=current.get('graph_previous_id')
        old=next((p for p in revisions if previous_id and p['metadata'].get('graph_snapshot_id')==previous_id),None)
        if old and role in old['metadata'].get('allowed_roles',['reader','editor','reviewer']):
            previous_nodes={n['id']:n for n in old['nodes']};previous_version=old['metadata']['edition']
    finally:db.close()
    v=gu.view([d],nodes,role);added_ids={r['id'] for r in diff['added']}
    added=[r for r in v['relations'].values() if r['id'] in added_ids]
    retained=[r for r in v['relations'].values() if r['id'] not in added_ids]
    removed=[]
    for r in diff['removed']:
        supports=[]
        for support in r['supports']:
            n=previous_nodes.get(support['node_id'])
            # Never bind a historical quote to a current file whose content changed.
            valid=bool(n and n['source_hash']==support['source_hash'])
            supports.append(dict(quote=support['quote'],source_url=n.get('source_url') if valid else None,
                page=n['page'] if valid else None,title=d['title'],version=previous_version or '历史图谱',historical=True))
        removed.append(dict(id=r['id'],description=r['subject']+' —'+r['predicate']+'→ '+r['object'],condition=r['condition'],supports=supports))
    old_relations=diff['removed']+[r for r in s['relations'] if r['id'] not in added_ids]
    first=bool(current is not None and not previous_id)
    graph=gu.graph(v,limit=80)
    return dict(document=dict(id=d['id'],title=d['title'],version=d['edition']),snapshot_id=d['graph_snapshot_id'],created=s['created'],fingerprint=fingerprint,
        comparison=dict(first=first,previous_version=previous_version,label='首次纳入领域图谱，和未建图状态比较' if first else '与这份资料上次发布的图谱比较'),
        counts=dict(added=len(added),removed=len(removed),retained=len(retained),entities=len(v['entities']),new_entities=len(entities(s['relations'])-entities(old_relations))),
        added=added,removed=removed,retained=retained,graph=graph,stats=s['stats'],
        notice='这是该资料的关系变化，不是全库净增数量。退出表示该资料不再支持该关系，其他资料仍可能提供支持。查看记录不会重新建图或调用大模型。')
