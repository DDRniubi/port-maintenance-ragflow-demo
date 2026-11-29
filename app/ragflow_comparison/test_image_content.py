"""Blank image content and unpublished-source cleanup regression contracts."""
from unittest import TestCase
from . import test_integration as fixtures
from . import removal
from .index import RemoteIndex
from dynamic_kb_demo.workbench import ROOT


class ImageContentContracts(TestCase):
    setUpFixture=fixtures.Workflows.setUpFixture
    setUp=fixtures.Workflows.setUp
    tearDown=fixtures.Workflows.tearDown
    draft=fixtures.Workflows.draft
    publish=fixtures.Workflows.publish
    def records(self,text='',retrieval=' \n '):
        node=dict(id='TEST-IMAGE',kind='image',text=text,location='PDF 物理第 2 页 / 图片 1',image_path=str(ROOT/'datasets/full_demo_v1/钢丝绳查询样例.png'))
        record=dict(id='TEST-RECORD',source_ids=[node['id']],text=text,retrieval_text=retrieval)
        metadata=dict(id='TEST-DOC',title='TEST ONLY 钢丝绳图片',_maintenance=dict(records=[record]))
        return RemoteIndex.records(metadata,[node])
    def test_whitespace_image_text_gets_actual_source_description(self):
        record=self.records()[0]
        self.assertTrue(record['content'].strip());self.assertIn('图片对象',record['content']);self.assertIn('第 2 页',record['content'])
        self.assertIn('TEST ONLY 钢丝绳图片',record['content'])
    def test_real_caption_is_preserved_instead_of_placeholder(self):
        self.assertEqual(self.records(text='实际图注文本')[0]['content'],'实际图注文本')
    def test_empty_content_is_rejected_before_upload_or_chunk_request(self):
        remote=self.ws.h.remote;before=len(self.remote.calls);db=remote.db();client=remote.client_factory()
        try:
            with self.assertRaises(ValueError):remote.item(db,client,'TEST-DS','content','TEST-SIGNATURE',' \n ',owner='TEST-OWNER')
            with self.assertRaises(ValueError):client.add('TEST-DS','TEST-DOC',' \n ')
        finally:db.close()
        self.assertEqual(len(self.remote.calls),before)
    def test_partial_discarded_source_cleanup_preserves_shared_published_archive(self):
        pending=self.draft();p=pending['payload'];self.ws.h.remote.sync_document(p['metadata'],p['nodes'])
        other=self.draft();self.publish(other);before=self.ws.collection()[3]
        self.ws.action('discard_draft',dict(id=pending['id'],binding=pending['binding']),'reviewer')
        metadata=removal.draft_metadata(self.ws,pending['id'],'reviewer');plan=removal.plan(self.ws.h.remote,metadata)
        self.assertTrue(any(i['shared'] for i in plan['items'] if i['kind']=='archive'))
        removal.execute(self.ws.h.remote,metadata,plan['binding'])
        self.assertEqual(self.ws.collection()[3],before);self.assertEqual(self.ws.draft(pending['id'])['state'],'DISCARDED')
        self.assertTrue(fixtures.Workflows.query(self)['evidence'])
        state=self.ws.state('reviewer');deleted=next(d for d in state['deleted_drafts'] if d['id']==pending['id'])
        self.assertFalse(deleted['remote_cleanup_available'])
    def test_draft_cleanup_cannot_remove_a_document_with_published_history(self):
        self.publish(self.draft());pending=self.draft(9)
        with self.assertRaises(ValueError):removal.draft_metadata(self.ws,pending['id'],'reviewer')
