"""Isolated retrieval/scope regression. Test-only model substitutes never enter live data."""
from copy import deepcopy
import math
from unittest import TestCase, main
from unittest.mock import patch

from . import test_workbench as fixtures
from .hierarchical import Hierarchical, feedback_gate, lexical_rank
from .evaluate_hierarchy import feedback_experiment


class HierarchicalTests(TestCase):
    setUp=fixtures.WorkbenchTests.setUp
    tearDown=fixtures.WorkbenchTests.tearDown
    text=fixtures.WorkbenchTests.text
    publish=fixtures.WorkbenchTests.publish
    feedback=fixtures.WorkbenchTests.feedback

    def h(self):return Hierarchical(self.w)

    def test_real_public_sources_and_original_share_one_database(self):
        before=self.w.state()['database'];catalog=self.h().catalog()
        self.assertEqual(len(catalog['documents']),4)
        self.assertTrue(all(d['objects']>0 for d in catalog['documents']))
        self.assertEqual(before,self.w.state()['database'])
        self.assertEqual({d['publisher'] for d in catalog['documents'] if d['id'].startswith('OSHA')},{'美国 OSHA / GovInfo'})

    def test_all_recall_paths_respect_device_document_version_and_jurisdiction(self):
        h=self.h()
        fields=dict(question='inspection records reports',document_ids=['OSHA-1917-45'],device='crane',jurisdiction='US',edition='2025',global_limit=15)
        result=h.retrieve(fields,False)
        self.assertTrue(result['evidence'])
        self.assertEqual({e['document_id'] for e in result['evidence']},{'OSHA-1917-45'})
        for changed in [dict(edition='2017'),dict(device='wire_rope'),dict(jurisdiction='UK')]:
            self.assertEqual(h.retrieve(dict(fields,**changed),False)['evidence'],[])

    def test_unknown_identifier_warns_without_blocking_related_sources_and_empty_topic_stays_empty(self):
        r=self.h().retrieve(dict(question='QC-UNKNOWN-987 inspection records'),False)
        self.assertIn('QC-UNKNOWN-987',r['missing_identifiers'])
        self.assertIn('不证明该编号设备',r['identifier_notice'])
        self.assertTrue(r['evidence'])
        r=self.h().retrieve(dict(question='反应堆中子吸收截面计算'),False)
        self.assertEqual(r['status'],'INSUFFICIENT_EVIDENCE');self.assertEqual(r['evidence'],[])

    def test_numbered_steps_and_images_have_actual_structural_context(self):
        r=self.h().retrieve(dict(question='钢丝绳润滑作用有哪些',device='wire_rope'),False)
        contexts=[x for e in r['evidence'] for x in e['context']]
        self.assertTrue(any('friction' in x['text'] for x in contexts))
        all_ids=[x['id'] for e in r['evidence'] for x in [e]+e['context']]
        self.assertEqual(len(set(all_ids)),len(all_ids))
        r=self.h().retrieve(dict(question='wire rope broken wires',device='wire_rope'),False)
        self.assertTrue(any(x.get('image_url') for e in r['evidence'] for x in [e]+e['context']))

    def test_live_feedback_scope_and_source_updates_are_enforced(self):
        d=self.feedback();self.publish(d)
        r=self.h().retrieve(dict(question=self.question,device='wire_rope'),False)
        check=r['feedback_checks'][0];self.assertTrue(check['eligible']);self.assertTrue(check['boost'])
        r=self.h().retrieve(dict(question=self.question,device='crane'),False)
        self.assertFalse(r['feedback_checks'][0]['eligible'])
        edit=self.text();self.publish(edit)
        r=self.h().retrieve(dict(question=self.question,device='wire_rope'),False)
        self.assertFalse(r['feedback_checks'][0]['eligible'])

    def test_reserved_feedback_is_relevance_gated_and_not_forced(self):
        d=self.feedback();self.publish(d)
        r=self.h().retrieve(dict(question=self.question,device='wire_rope',kd=1,kf=1),False)
        self.assertEqual(sum(d['reserved'] for d in r['document_ranking']),1)
        r=self.h().retrieve(dict(question='motor overload circuit temperature',device='wire_rope',kd=1,kf=3),False)
        self.assertFalse(any(d['reserved'] for d in r['document_ranking']))
        r=self.h().retrieve(dict(question=self.question,device='wire_rope',threshold=1,kf=3,lambda_document=2,lambda_content=2),False)
        self.assertEqual(r['evidence'],[])

    def test_lambda_zero_is_a_real_unweighted_baseline(self):
        d=self.feedback();self.publish(d)
        h=self.h();a=h.retrieve(dict(question=self.question,device='wire_rope',lambda_document=0,lambda_content=0),False)
        b=h.retrieve(dict(question=self.question,device='wire_rope',lambda_document=.2,lambda_content=.2),False)
        for c in a['candidates']:self.assertEqual(c['relevance'],c['final_score'])
        changed=next(c for c in b['candidates'] if c['source_type']=='user_feedback')
        self.assertAlmostEqual(changed['final_score'],changed['relevance']*1.2,places=5)

    def test_global_recall_can_rescue_content_absent_from_document_card(self):
        h=self.h();db=self.w.store()
        try:docs,nodes,active,fingerprint=h.collection(db)
        finally:db.close()
        # Explicit synthetic local fixture for the routing edge case, no model scores.
        doc=deepcopy(docs[0]);first=dict(doc,id='test-1',title='inspection',topics='inspection')
        second=dict(doc,id='test-2',title='catalog',topics='catalog')
        n=deepcopy(nodes[0]);one=dict(n,id='test-node-1',document_id='test-1',text='inspection',related_ids=[])
        two=dict(n,id='test-node-2',document_id='test-2',text='rareparameter inspection',related_ids=[])
        with patch.object(h,'collection',return_value=([first,second],[one,two],active,'TEST-ONLY')):
            r=h.retrieve(dict(question='rareparameter inspection',kd=1,global_limit=5),False)
            self.assertNotIn('test-node-2',r['local_ids']);self.assertIn('test-node-2',r['global_ids'])
            self.assertTrue(any(e['id']=='test-node-2' for e in r['evidence']))

    def test_no_cloud_generation_without_explicit_opt_in(self):
        self.w.allow=True
        with patch('dynamic_kb_demo.qwen_answer.generate',side_effect=PermissionError('test cache miss')) as generate:
            with self.assertRaises(PermissionError):self.h().answer(dict(question='crane inspection',device='crane'))
            self.assertFalse(generate.call_args.args[2])
            generate.reset_mock()
            with self.assertRaises(ValueError):self.h().answer(dict(question='crane inspection',expected_fingerprint='OLD-TEST',allow_api_call=True))
            generate.assert_not_called()

    def test_invalid_scopes_and_nonfinite_weights_are_rejected(self):
        for fields in [dict(device='other'),dict(jurisdiction='UNKNOWN'),dict(lambda_content=float('nan')),dict(threshold=-1),dict(document_ids='text')]:
            with self.assertRaises(ValueError):self.h().retrieve(dict(question='inspection',**fields),False)
        self.assertTrue(feedback_experiment()['passed'])
        eligible,boost,_=feedback_gate(dict(question='inspection records',device='wire_rope',conflict=True),'inspection records','wire_rope')
        self.assertTrue(eligible);self.assertFalse(boost)
        with self.assertRaises(ValueError):feedback_experiment(float('inf'))

    def test_legacy_feedback_cannot_escape_parent_device_scope(self):
        d=self.feedback();self.publish(d);h=self.h();db=self.w.store()
        try:docs,nodes,active,fingerprint=h.collection(db)
        finally:db.close()
        feedback=next(x for x in docs if x['category']=='feedback');feedback['feedback_scope'].pop('device',None)
        with patch.object(h,'collection',return_value=(docs,nodes,active,fingerprint)):
            result=h.retrieve(dict(question=self.question,device='crane'),False)
            self.assertFalse(any(e['document_id']==feedback['id'] for e in result['evidence']))
            self.assertTrue(any(x['id']==feedback['id'] and '关联原文设备' in x['reason'] for x in result['scope']['excluded']))

    def test_revoked_source_invalidates_its_feedback_in_both_retrievers(self):
        d=self.feedback();self.publish(d);db=self.w.store()
        try:
            db.revoke('p131-text-y296-x72','UNIT TEST source revoked')
            self.assertFalse(any(e['source_type']=='user_feedback' for e in db.query(self.question,20)['evidence']))
        finally:db.close()
        result=self.h().retrieve(dict(question=self.question,device='wire_rope'),False)
        self.assertFalse(result['feedback_checks'][0]['eligible'])


if __name__=='__main__':main()
