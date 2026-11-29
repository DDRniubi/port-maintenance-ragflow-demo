"""Real index/source and version-boundary tests; no cloud calls."""
from copy import deepcopy
from unittest import TestCase,main
from . import test_workbench as fixtures
from .test_full_workspace import WorkflowModels
from .workspace import Workspace
from .graph_bridge import SOURCE_ID,index,active_view,overview,retrieve,feedback_links
from .hierarchical import Hierarchical
from .local_models import LocalModels


class GraphBridgeTests(TestCase):
    setUp=fixtures.WorkbenchTests.setUp
    def tearDown(self):
        if hasattr(self,'workspace'):self.workspace.pool.shutdown(wait=True)
        fixtures.WorkbenchTests.tearDown(self)
    def ws(self):
        if not hasattr(self,'workspace'):self.workspace=Workspace(self.w,connect_graph=True)
        return self.workspace
    def test_original_parquet_tables_and_exact_source_units_are_registered(self):
        w=self.ws();docs,nodes,_,_=w.collection();g=overview(docs,nodes)
        self.assertEqual(g['stats']['entities'],1796);self.assertEqual(g['stats']['relationships'],2741)
        self.assertEqual(g['stats']['communities'],349);self.assertEqual(g['active_units'],321)
        self.assertEqual(g['active_relationships'],2741)
        original=index();unit=next(iter(original['units']))
        current=next(n for n in nodes if n['id']==SOURCE_ID+':'+unit)
        self.assertEqual(current['page'],original['units'][unit]['page'])
        self.assertIn('#page=',current['source_url'])
    def test_graph_scope_cannot_escape_document_device_jurisdiction_or_role(self):
        docs,nodes,_,_=self.ws().collection()
        for fields in [dict(document_ids=['HSE-INDG474']),dict(device='crane'),dict(jurisdiction='UK'),dict(category='feedback')]:
            options=Hierarchical.options(dict(fields,engine='graph_only'))
            self.assertFalse(active_view(docs,nodes,options)[-1])
        restricted=deepcopy(docs);next(d for d in restricted if d['id']==SOURCE_ID)['allowed_roles']=['reviewer']
        self.assertFalse(active_view(restricted,nodes,Hierarchical.options({'role':'reader'}))[-1])
    def test_source_change_invalidates_every_relation_depending_on_that_unit(self):
        w=self.ws();docs,nodes,_,_=w.collection();data=index()
        uid=next(u for r in data['relations'].values() for u in r['units'])
        changed=deepcopy(nodes);node=next(n for n in changed if n['id']==SOURCE_ID+':'+uid);node['text']='TEST ONLY changed source'
        _,_,valid,relations,_=active_view(docs,changed)
        self.assertNotIn(uid,valid)
        for rid,r in data['relations'].items():
            if uid in r['units']:self.assertNotIn(rid,relations)
    def test_revoke_excludes_graph_and_reactivate_restores_without_overwriting(self):
        w=self.ws();w.action('revoke',{'document_id':SOURCE_ID},'reviewer')
        self.assertFalse(w.action('graph_catalog',{},'reader')['available'])
        w.action('reactivate',{'document_id':SOURCE_ID},'reviewer')
        self.assertEqual(w.action('graph_catalog',{},'reader')['active_relationships'],2741)
    def test_published_local_edit_invalidates_old_semantic_edges_but_keeps_history(self):
        w=self.ws();w.models=WorkflowModels(self.root/'TEST-ONLY-CACHE')
        uid=next(u for r in index()['relations'].values() for u in r['units'])
        draft=w.prepare(dict(document_id=SOURCE_ID,mode='text',node_id=SOURCE_ID+':'+uid,text='TEST ONLY changed original paragraph, pending graph re-extraction.'),'editor')
        self.assertEqual(w.action('graph_catalog',{},'reader')['active_relationships'],2741)
        w.publish(draft['id'],draft['binding'],True,True,'reviewer')
        self.assertGreater(w.action('graph_catalog',{},'reader')['invalidated_relationships'],0)
    def test_real_relation_paths_and_community_recall_return_original_text(self):
        docs,nodes,_,_=self.ws().collection()
        result=retrieve('钢丝绳断丝和弯曲疲劳有什么关系？',Hierarchical.options({'engine':'graph_only','device':'wire_rope'}),docs,nodes,LocalModels())
        self.assertTrue(result['paths']);self.assertTrue(result['candidates']);self.assertTrue(result['communities'])
        lookup={n['id']:n for n in nodes};rels=index()['relations']
        for path in result['paths']:
            self.assertTrue(all(r in rels for r in path['relation_ids']))
            if len(path['relation_ids'])==2:
                a,b=[rels[r] for r in path['relation_ids']]
                self.assertTrue({a['source'],a['target']}&{b['source'],b['target']})
        for n in result['candidates']:
            self.assertEqual(n['text'],lookup[n['source_object_id']]['text'])
            self.assertIn(n['graph_unit_id'],index()['units'])
    def test_feedback_reference_links_become_invalid_when_source_changes(self):
        docs,nodes,_,_=self.ws().collection();node=next(n for n in nodes if n['document_id']==SOURCE_ID)
        feedback=dict(id='TEST-FB',category='feedback',references_valid=True,feedback_scope={'question':'TEST ONLY'},references=[dict(node_id=node['id'],content_hash=node['source_hash'],document_id=SOURCE_ID)])
        self.assertTrue(feedback_links(docs+[feedback],nodes)[0]['valid'])
        changed=deepcopy(nodes);next(n for n in changed if n['id']==node['id'])['source_hash']='CHANGED'
        self.assertFalse(feedback_links(docs+[feedback],changed)[0]['valid'])
    def test_backup_keeps_graph_indexes_even_when_source_is_revoked(self):
        from .core import read
        from .workbench import ROOT
        w=self.ws();w.action('revoke',{'document_id':SOURCE_ID},'reviewer')
        saved=w.backup('reviewer');manifest=read(ROOT/'outputs/workspace_backups'/saved['id']/'manifest.json')
        self.assertIn('graphrag_manual_demo/output/relationships.parquet',manifest['files'])
        self.assertIn('graphrag_manual_demo/source/EM_1110-2-3200.pdf',manifest['files'])


if __name__=='__main__':main()
