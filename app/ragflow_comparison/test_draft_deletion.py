"""Recoverable draft deletion; isolated source, model and remote fixtures."""
import json
from unittest import TestCase
from . import test_integration as fixtures


class DraftDeletionContracts(TestCase):
    setUpFixture=fixtures.Workflows.setUpFixture
    setUp=fixtures.Workflows.setUp
    tearDown=fixtures.Workflows.tearDown
    draft=fixtures.Workflows.draft
    publish=fixtures.Workflows.publish
    def remove(self,d,**extra):return self.ws.action('discard_draft',dict(id=d['id'],binding=d['binding'],**extra),'reviewer')
    def test_discard_hides_draft_and_task_links_without_changing_collection(self):
        d=self.draft();before=self.ws.collection()[3];db=self.ws.db()
        try:
            db.db.execute('INSERT INTO workspace_tasks VALUES(?,?,?,?,?,?)',('TEST-DELETE-TASK','DONE',100,'test',json.dumps(dict(draft_id=d['id'])),'TEST'));db.db.commit()
        finally:db.close()
        self.remove(d);state=self.ws.state('reviewer')
        self.assertNotIn(d['id'],[r['id'] for r in state['drafts']]);self.assertIn(d['id'],[r['id'] for r in state['deleted_drafts']])
        self.assertNotIn('TEST-DELETE-TASK',[t['id'] for t in state['tasks']]);self.assertEqual(before,self.ws.collection()[3])
        self.assertTrue(all(__import__('pathlib').Path(p).is_file() for p in d['payload']['files']))
    def test_discarded_draft_cannot_publish_or_build_graph(self):
        d=self.draft();self.remove(d);count=len(self.remote.calls)
        with self.assertRaises(ValueError):self.ws.publish(d['id'],d['binding'],True,True,'reviewer')
        with self.assertRaises(ValueError):self.ws.build_graph(d['id'],'reviewer')
        self.assertEqual(count,len(self.remote.calls))
    def test_restore_preserves_draft_payload_and_does_not_publish(self):
        d=self.draft();self.remove(d)
        self.ws.action('restore_draft',dict(id=d['id'],binding=d['binding']),'reviewer')
        restored=self.ws.draft(d['id']);self.assertEqual(restored['state'],'DRAFT');self.assertEqual(restored['payload'],d['payload'])
        self.assertFalse(any(x['id']==d['document_id'] for x in self.ws.collection()[0]))
    def test_published_version_cannot_be_discarded(self):
        d=self.draft();self.publish(d);before=self.ws.collection()[3]
        with self.assertRaises(ValueError):self.remove(d)
        self.assertEqual(self.ws.draft(d['id'])['state'],'PUBLISHED');self.assertEqual(self.ws.collection()[3],before)
    def test_binding_permission_and_running_task_guards(self):
        d=self.draft()
        with self.assertRaises(ValueError):self.ws.action('discard_draft',dict(id=d['id'],binding='TEST-STALE'),'reviewer')
        with self.assertRaises(PermissionError):self.ws.action('discard_draft',dict(id=d['id'],binding=d['binding']),'reader')
        db=self.ws.db()
        try:db.db.execute('INSERT INTO workspace_tasks VALUES(?,?,?,?,?,?)',('TEST-BUSY','RUNNING',5,'test',None,'TEST'));db.db.commit()
        finally:db.close()
        with self.assertRaises(ValueError):self.remove(d)
        self.assertEqual(self.ws.draft(d['id'])['state'],'DRAFT')
    def test_discard_is_idempotent_and_private_drafts_stay_private(self):
        d=self.draft();self.remove(d);self.remove(d)
        self.assertEqual(len([a for a in self.ws.state('reviewer')['audit'] if a['action']=='discard_draft']),1)
        db=self.ws.db()
        try:
            p=d['payload'];p['metadata']['allowed_roles']=['reviewer'];db.db.execute('UPDATE workspace_revisions SET payload=? WHERE id=?',(json.dumps(p),d['id']));db.db.commit()
        finally:db.close()
        self.assertNotIn(d['id'],[r['id'] for r in self.ws.state('reader')['deleted_drafts']])
        with self.assertRaises(PermissionError):self.ws.action('restore_draft',dict(id=d['id'],binding=d['binding']),'editor')
