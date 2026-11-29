"""Judgement invariants use isolated SQLite fixtures, never the presentation DB."""
from copy import deepcopy
import json
import sqlite3
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch
from . import knowledge_quality as q
from . import test_full_workspace as workflow_fixtures


class QualityTests(TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(':memory:');self.conn.row_factory=sqlite3.Row
        self.store=SimpleNamespace(db=self.conn,close=lambda:None)
        q.ensure(self.store);self.conn.commit()
        self.docs=[dict(id='D',title='TEST ONLY',device='crane',category='report',jurisdiction='DEMO')]
        self.nodes=[dict(id='A',document_id='D',text='inspection records',source_hash='hash-a',source_url='/a',page=1),
                    dict(id='B',document_id='D',text='other records',source_hash='hash-b',source_url='/b',page=2)]
        self.options=dict(role='reader',device='crane',category='all',jurisdiction='all',edition='all')
        self.fields=dict(question='检查记录需要保存多久？',quality_actor='test-browser')
        self.workspace=SimpleNamespace(db=lambda:self.store,h=SimpleNamespace(collection=lambda db:(self.docs,self.nodes,{},'FP')))

    def tearDown(self):self.conn.close()

    def query(self,fields=None,graph=False):
        fields=fields or self.fields
        records=[dict(n,final_score=s,**({'hybrid_rank_score':s/50} if graph else {})) for n,s in zip(self.nodes,(.91,.89))]
        ranked,summary=q.apply(self.store,records,self.nodes,self.docs,fields,self.options)
        evidence=[dict(n,evidence_id='E'+str(i)) for i,n in enumerate(ranked,1)]
        r=dict(evidence=evidence,question=fields['question'],fingerprint='FP',options=self.options,quality_feedback=summary)
        q.receipt(self.store,r,self.nodes,self.docs,fields);self.conn.commit();return r

    def vote(self,result,value=-1,**fields):
        f=dict(quality_actor=self.fields['quality_actor'],receipt_id=result['quality_receipt'],evidence_id=result['evidence'][0]['evidence_id'],
            value=value,reason_code='irrelevant',reason='TEST ONLY')
        f.update(fields);return q.change(self.workspace,f,'reader')

    def test_downvote_reorders_and_retraction_restores(self):
        first=self.query();vote=self.vote(first);second=self.query()
        self.assertEqual(second['evidence'][0]['id'],'B')
        a=next(e for e in second['evidence'] if e['id']=='A')
        self.assertEqual(a['relevance'] if 'relevance' in a else a['final_score'],.91)
        self.assertAlmostEqual(a['quality']['factor'],.625)
        q.change(self.workspace,dict(quality_actor='test-browser',vote_id=vote['vote_id']),'reader',True)
        self.assertEqual(self.query()['evidence'][0]['id'],'A')
        self.assertEqual(len(self.nodes),2)

    def test_duplicate_click_idempotent_and_upvote_replaces(self):
        r=self.query();a=self.vote(r);b=self.vote(r)
        self.assertEqual(a['quality_revision'],b['quality_revision']);self.assertFalse(b['changed'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM workspace_quality_events').fetchone()[0],1)
        self.vote(r,1)
        self.assertEqual(self.query()['evidence'][0]['quality']['down'],0)
        self.assertEqual(self.query()['evidence'][0]['quality']['up'],1)

    def test_graph_and_chunk_records_share_source_and_apply_after_fusion(self):
        self.vote(self.query())
        r=self.query(graph=True);a=next(e for e in r['evidence'] if e['id']=='A')
        self.assertAlmostEqual(a['ranking_score_after_quality'],a['hybrid_rank_score']*.625)
        n=dict(self.nodes[0],id='chunk-A',source_object_id='A',final_score=.9)
        ranked,_=q.apply(self.store,[n],self.nodes,self.docs,self.fields,self.options)
        self.assertEqual(ranked[0]['quality']['down'],1)

    def test_unrelated_question_scope_image_and_numbers_do_not_transfer(self):
        self.vote(self.query())
        for f in [dict(self.fields,question='钢丝绳润滑如何进行？'),dict(self.fields,_query_image_path='different.png')]:
            self.assertTrue(all(e['quality']['factor']==1 for e in self.query(f)['evidence']))
        self.options['device']='wire_rope'
        self.assertTrue(all(e['quality']['factor']==1 for e in self.query()['evidence']))
        self.assertFalse(q.similar('QC-01 检查记录多久？','QC-02 检查记录多久？'))
        self.assertTrue(q.similar('检查记录需要保存多久？','检查记录需要保留多久?'))

    def test_unchanged_content_carries_but_changed_content_does_not(self):
        self.vote(self.query());self.docs[0]['edition']='R2'
        self.assertEqual(next(e for e in self.query()['evidence'] if e['id']=='A')['quality']['down'],1)
        self.nodes[0]['source_hash']='changed'
        r=self.query();self.assertTrue(all(e['quality']['factor']==1 for e in r['evidence']))
        self.assertTrue(r['quality_feedback']['my_votes'][0]['stale'])

    def test_fixed_reference_invalidates_wrong_source_vote(self):
        self.vote(self.query(),reason_code='source');self.nodes[0]['source_url']='/fixed'
        self.assertTrue(all(e['quality']['factor']==1 for e in self.query()['evidence']))

    def test_other_actor_counts_once_and_cannot_retract_another(self):
        r=self.query();a=self.vote(r)
        with self.assertRaises(PermissionError):q.change(self.workspace,dict(quality_actor='another',vote_id=a['vote_id']),'reader',True)
        other=self.query(dict(self.fields,quality_actor='another'))
        target=next(e for e in other['evidence'] if e['id']=='A')
        self.vote(other,quality_actor='another',evidence_id=target['evidence_id'])
        self.assertEqual(next(e for e in self.query()['evidence'] if e['id']=='A')['quality']['down'],2)

    def test_receipt_forgery_permission_and_stale_content_rejected(self):
        r=self.query()
        for overrides in [dict(receipt_id='fake'),dict(quality_actor='another'),dict(evidence_id='E999')]:
            with self.assertRaises((PermissionError,ValueError)):self.vote(r,**overrides)
        with self.assertRaises(PermissionError):q.change(self.workspace,dict(quality_actor='test-browser',receipt_id=r['quality_receipt']),'editor')
        self.docs[0]['allowed_roles']=['reviewer']
        with self.assertRaises(ValueError):self.vote(r)
        del self.docs[0]['allowed_roles'];self.nodes[0]['source_hash']='changed'
        with self.assertRaises(ValueError):self.vote(r)

    def test_withdrawal_available_even_if_item_no_longer_returned(self):
        vote=self.vote(self.query());self.nodes=self.nodes[1:]
        history=self.query()['quality_feedback']['my_votes']
        self.assertEqual(history[0]['id'],vote['vote_id']);self.assertTrue(history[0]['stale'])
        q.change(self.workspace,dict(quality_actor='test-browser',vote_id=vote['vote_id']),'reader',True)
        self.assertEqual(self.query()['quality_feedback']['my_votes'],[])

    def test_multiple_actors_have_bounded_effect(self):
        first=self.query()
        for i in range(10):
            f=dict(self.fields,quality_actor='actor'+str(i));r=self.query(f)
            a=next(e for e in r['evidence'] if e['id']=='A')
            self.vote(r,quality_actor=f['quality_actor'],evidence_id=a['evidence_id'])
        a=next(e for e in self.query()['evidence'] if e['id']=='A')
        self.assertEqual(a['quality']['factor'],.4)


class QualityWorkspaceTests(TestCase):
    setUp=workflow_fixtures.FullWorkspaceTests.setUp
    tearDown=workflow_fixtures.FullWorkspaceTests.tearDown
    ws=workflow_fixtures.FullWorkspaceTests.ws
    def test_real_rule_retrieval_receipts_persist_and_affect_next_query(self):
        ws=self.ws();f=dict(question='检查记录需要保存多久？',engine='rules',quality_actor='integration-test')
        before=ws.action('query',f,'reader');self.assertTrue(before['evidence'])
        first=before['evidence'][0]
        voted=ws.action('quality_vote',dict(quality_actor=f['quality_actor'],receipt_id=before['quality_receipt'],evidence_id=first['evidence_id'],value=-1,reason_code='unclear'),'reader')
        after=ws.action('query',f,'reader')
        changed=next((e for e in after['evidence'] if e['id']==first['id']),None)
        self.assertEqual(before['fingerprint'],after['fingerprint'])
        self.assertGreater(after['quality_revision'],before['quality_revision'])
        if changed:self.assertLess(changed['ranking_score_after_quality'],changed['ranking_score_before_quality'])
        db=ws.db()
        try:self.assertEqual(q.revision(db),voted['quality_revision'])
        finally:db.close()
        self.assertTrue(after['quality_feedback']['my_votes'])
        with self.assertRaisesRegex(ValueError,'评价已变化'):
            ws.answer(dict(f,allow_api_call=True,expected_quality_revision=before['quality_revision']))

    def test_rating_change_during_model_generation_rejects_stale_answer(self):
        ws=self.ws();f=dict(question='检查记录需要保存多久？',engine='rules',quality_actor='integration-test')
        def generated(snapshot,*args,**kw):
            r=ws.action('query',f,'reader')
            ws.action('quality_vote',dict(quality_actor=f['quality_actor'],receipt_id=r['quality_receipt'],evidence_id=r['evidence'][0]['evidence_id'],value=-1,reason_code='unclear'),'reader')
            return dict(validation_errors=[])
        with patch('dynamic_kb_demo.qwen_answer.generate',side_effect=generated):
            with self.assertRaisesRegex(ValueError,'评价已变化'):ws.answer(dict(f,allow_api_call=True))


if __name__=='__main__':main()
