"""Rebase an independent snapshot after moving to another directory/container."""
from pathlib import Path
import json
import sqlite3
from dynamic_kb_demo.core import digest
ROOT=Path(__file__).resolve().parents[1]
def rebase():
    snapshot=ROOT/'snapshot.json'
    if not snapshot.exists():return
    metadata=json.loads(snapshot.read_text(encoding='utf-8'));previous=metadata['snapshot_root']
    if previous==str(ROOT):return
    variants={previous,previous.replace('\\','/')}
    def change(v):
        if isinstance(v,str):
            for prefix in variants:v=v.replace(prefix,str(ROOT))
            return v
        if isinstance(v,list):return [change(x) for x in v]
        if isinstance(v,dict):return {change(k):change(x) for k,x in v.items()}
        return v
    pointer=ROOT/'outputs/dynamic_kb_presentation_20261104/current_session.json';current=change(json.loads(pointer.read_text(encoding='utf-8')))
    path=Path(current['session'])/'knowledge.sqlite'
    if not path.is_relative_to(ROOT):raise ValueError('Rebased database must remain inside the independent app root')
    db=sqlite3.connect(path)
    try:
        for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            columns=[r[1] for r in db.execute('PRAGMA table_info("'+table+'")')]
            for row in db.execute('SELECT rowid,* FROM "'+table+'"').fetchall():
                updates={}
                for column,value in zip(columns,row[1:]):
                    if not isinstance(value,str):continue
                    try:parsed=json.loads(value);encoded=True
                    except ValueError:parsed=value;encoded=False
                    replacement=change(parsed)
                    if replacement!=parsed:updates[column]=json.dumps(replacement,ensure_ascii=False) if encoded else replacement
                if updates:db.execute('UPDATE "'+table+'" SET '+','.join('"'+c+'"=?' for c in updates)+' WHERE rowid=?',(*updates.values(),row[0]))
        for identifier,base,payload in db.execute('SELECT id,base,payload FROM workspace_revisions').fetchall():db.execute('UPDATE workspace_revisions SET binding=? WHERE id=?',(digest(dict(base=base,payload=json.loads(payload))),identifier))
        for table in ['workspace_dependency_manifests','workspace_graph_snapshots']:
            for identifier,payload in db.execute('SELECT id,payload FROM '+table).fetchall():db.execute('UPDATE '+table+' SET signature=? WHERE id=?',(digest(json.loads(payload)),identifier))
        db.execute('DELETE FROM workspace_quality_receipts');db.commit()
    finally:db.close()
    pointer.write_text(json.dumps(current,ensure_ascii=False),encoding='utf-8');metadata['snapshot_root']=str(ROOT)
    snapshot.write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':
    rebase()
    from .server import main
    main()
