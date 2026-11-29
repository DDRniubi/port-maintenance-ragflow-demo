"""Isolated lifecycle tests; TEST_ONLY extraction never reaches a live cache."""
import base64
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch
from . import test_workbench as fixtures
from .test_full_workspace import WorkflowModels
from .workspace import Workspace
from . import graph_updates as gu
from .materials import align_nodes, chunks


def TEST_ONLY_extract(text, context, directory, allow=False):
    relations=[]
    for days in ('30','15'):
        quote='模拟岸桥 A 的润滑间隔为 '+days+' 天。'
        if quote in text:
            relations.append(dict(subject='模拟岸桥 A',subject_type='equipment',predicate='润滑间隔',
                object=days+' 天',object_type='parameter',condition='DEMO ONLY',quote=quote))
    return dict(relations=relations,cache_hit=False,request_id='TEST-ONLY-NOT-API',model_returned='TEST-ONLY')


class DynamicGraphTests(TestCase):
    setUp=fixtures.WorkbenchTests.setUp

    def tearDown(self):
        if hasattr(self,'ws'):self.ws.pool.shutdown(wait=True)
        fixtures.WorkbenchTests.tearDown(self)

    def workspace(self):
        if not hasattr(self,'ws'):
            self.ws=Workspace(self.w);self.ws.models=WorkflowModels(self.root/'TEST-ONLY-MODELS')
        return self.ws

    def fields(self,days='30',identifier='TEST-DYNAMIC'):
        text='DEMO ONLY：模拟岸桥 A 的润滑间隔为 '+days+' 天。'
        return dict(document_id=identifier,filename='case.txt',data_base64=base64.b64encode(text.encode()).decode(),
                    device='crane',category='report',jurisdiction='DEMO',update_graph=True)

    def prepared(self,fields=None):
        w=self.workspace();d=w.prepare(fields or self.fields(),'editor')
        with patch.object(gu,'extract',TEST_ONLY_extract):return w.build_graph(d['id'],'editor')

    def publish(self,d):return self.workspace().publish(d['id'],d['binding'],True,True,'reviewer')

    def view(self,role='reader'):
        docs,nodes,_,_=self.workspace().collection();return gu.view(docs,nodes,role)

    def test_pending_graph_cannot_publish_and_does_not_change_active_sources(self):
        w=self.workspace();before=w.collection()[3];d=w.prepare(self.fields(),'editor')
        with self.assertRaises(ValueError):self.publish(d)
        self.assertEqual(before,w.collection()[3]);self.assertFalse(self.view()['relations'])

    def test_real_lifecycle_revision_retracts_old_support_and_preserves_history(self):
        a=self.prepared();self.publish(a);self.assertEqual(len(self.view()['relations']),1)
        b=self.prepared(self.fields('15'));self.assertEqual(len(self.view()['relations']),1)
        self.assertIn('30 天',next(iter(self.view()['relations'].values()))['object'])
        self.assertEqual(len(b['payload']['graph_update']['diff']['removed']),1)
        self.publish(b);self.assertEqual(next(iter(self.view()['relations'].values()))['object'],'15 天')
        db=self.workspace().db()
        try:self.assertEqual(gu.load(db,a['payload']['metadata']['graph_snapshot_id'])['relations'][0]['object'],'30 天')
        finally:db.close()

    def test_tracked_document_cannot_disable_sync_on_next_edit(self):
        a=self.prepared();self.publish(a);n=a['payload']['nodes'][0]
        b=self.workspace().prepare(dict(document_id=a['document_id'],mode='text',node_id=n['id'],text='DEMO ONLY：模拟岸桥 A 的润滑间隔为 15 天。',update_graph=False),'editor')
        self.assertIn('graph_update',b['payload'])
        with self.assertRaises(ValueError):self.publish(b)

    def test_model_failure_preserves_draft_and_old_graph(self):
        a=self.prepared();self.publish(a);w=self.workspace();before=w.collection()[3]
        b=w.prepare(self.fields('15'),'editor')
        with patch.object(gu,'extract',side_effect=RuntimeError('TEST-ONLY quota failure')):
            with self.assertRaises(RuntimeError):w.build_graph(b['id'],'editor')
        self.assertEqual(w.draft(b['id'])['payload']['graph_update']['status'],'FAILED')
        self.assertEqual(before,w.collection()[3])
        with self.assertRaises(ValueError):self.publish(w.draft(b['id']))

    def test_delete_all_semantic_content_removes_relation(self):
        a=self.prepared();self.publish(a);n=a['payload']['nodes'][0]
        b=self.prepared(dict(document_id=a['document_id'],mode='text',node_id=n['id'],text='DEMO ONLY：本条润滑参数已撤回。',update_graph=True))
        self.publish(b);self.assertFalse(self.view()['relations'])

    def test_two_sources_support_one_relation_revoke_one_retains_the_other(self):
        a=self.prepared();self.publish(a);b=self.prepared(self.fields(identifier='TEST-SECOND'));self.publish(b)
        self.assertEqual(len(next(iter(self.view()['relations'].values()))['supports']),2)
        self.workspace().action('revoke',{'document_id':a['document_id']},'reviewer')
        supports=next(iter(self.view()['relations'].values()))['supports']
        self.assertEqual(len(supports),1);self.assertEqual(supports[0]['document_id'],b['document_id'])

    def test_snapshot_tampering_and_stale_baseline_block_publication(self):
        a=self.prepared();db=self.workspace().db()
        try:
            sid=a['payload']['metadata']['graph_snapshot_id'];db.db.execute('UPDATE workspace_graph_snapshots SET payload=? WHERE id=?',('{}',sid));db.db.commit()
        finally:db.close()
        with self.assertRaises(ValueError):self.publish(a)
        b=self.prepared(self.fields(identifier='TEST-OTHER'));self.publish(b)
        with patch.object(gu,'extract',TEST_ONLY_extract):
            with self.assertRaises(ValueError):self.workspace().build_graph(a['id'],'editor')

    def test_private_graph_support_does_not_leak_into_reader_descriptions(self):
        fields=self.fields();fields['allowed_roles']=['reviewer']
        a=self.workspace().prepare(fields,'reviewer')
        with patch.object(gu,'extract',TEST_ONLY_extract):a=self.workspace().build_graph(a['id'],'reviewer')
        self.publish(a);self.assertFalse(self.view('reader')['relations']);self.assertTrue(self.view('reviewer')['relations'])

    def test_missing_quote_is_rejected(self):
        relation=TEST_ONLY_extract('模拟岸桥 A 的润滑间隔为 30 天。',{},None)['relations'][0]
        with self.assertRaises(ValueError):gu.validate_relations({'relations':[relation]},'另一份不相关的原文')

    def test_exact_source_identity_reserved_before_fuzzy_and_long_chunks_bounded(self):
        old=dict(id='old',kind='text',text='钢丝绳润滑检查须记录日期、检查人员及检查结果。',source_hash='same',page=1,section='一',location='一',related_ids=[])
        first=dict(old,id='new1',source_hash='changed',text='钢丝绳润滑检查须记录日期、检查人员及复核结果。')
        second=dict(old,id='new2');aligned,_,_=align_nodes([old],[first,second])
        self.assertEqual(aligned[1]['id'],'old');self.assertNotEqual(aligned[0]['id'],'old')
        long=dict(old,text='测试'*4000);records,_=chunks([long]);self.assertLessEqual(max(len(r['text']) for r in records),1400)

