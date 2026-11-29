"""Published graph changes, with isolated TEST ONLY model/remote transports."""
import base64
from unittest import TestCase
from unittest.mock import patch
from . import test_integration as fixtures
from dynamic_kb_demo import graph_changes,graph_updates
from dynamic_kb_demo.test_graph_updates import TEST_ONLY_extract


class GraphChangesContracts(TestCase):
    setUpFixture=fixtures.Workflows.setUpFixture
    setUp=fixtures.Workflows.setUp
    tearDown=fixtures.Workflows.tearDown
    def build(self,days='30',roles=None):
        fields=dict(document_id=getattr(self,'docid',None),filename='TEST-ONLY.txt',title='TEST ONLY graph changes',device='crane',category='report',jurisdiction='DEMO',update_graph=True,
            data_base64=base64.b64encode(('DEMO ONLY：模拟岸桥 A 的润滑间隔为 '+days+' 天。').encode()).decode())
        if roles:fields['allowed_roles']=roles
        d=self.ws.prepare(fields,'reviewer')
        with patch.object(graph_updates,'extract',TEST_ONLY_extract):return self.ws.build_graph(d['id'],'reviewer')
    def publish(self,d):
        self.ws.publish(d['id'],d['binding'],True,True,'reviewer');self.docid=d['document_id']
    def test_first_build_explains_added_relations_and_actual_support(self):
        self.publish(self.build());r=graph_changes.report(self.ws,self.docid,'reviewer')
        self.assertTrue(r['comparison']['first']);self.assertEqual(r['counts'],dict(added=1,removed=0,retained=0,entities=2,new_entities=2))
        self.assertEqual(r['added'][0]['object'],'30 天');self.assertTrue(r['added'][0]['supports'][0]['source_url'])
    def test_revision_reports_new_retired_and_historical_source(self):
        self.publish(self.build());self.publish(self.build('15'))
        r=graph_changes.report(self.ws,self.docid,'reviewer')
        self.assertFalse(r['comparison']['first']);self.assertEqual(r['counts']['added'],1);self.assertEqual(r['counts']['removed'],1)
        self.assertEqual(r['counts']['new_entities'],1);self.assertEqual(r['comparison']['previous_version'],'W1')
        self.assertIn('15 天',r['added'][0]['description']);self.assertIn('30 天',r['removed'][0]['description'])
        self.assertTrue(r['removed'][0]['supports'][0]['historical']);self.assertEqual(r['removed'][0]['supports'][0]['version'],'W1')
    def test_pending_build_does_not_replace_published_change_report(self):
        self.publish(self.build());pending=self.build('15')
        r=graph_changes.report(self.ws,self.docid,'reviewer')
        self.assertEqual(r['document']['version'],'W1');self.assertEqual(r['added'][0]['object'],'30 天')
        self.assertNotEqual(r['snapshot_id'],pending['payload']['metadata']['graph_snapshot_id'])
    def test_private_graph_changes_are_hidden_from_reader(self):
        self.publish(self.build(roles=['reviewer']))
        with self.assertRaises(PermissionError):graph_changes.report(self.ws,self.docid,'reader')
        docs=self.ws.collection()[0];self.assertEqual(graph_changes.catalog(docs,'reader'),[])
        self.assertEqual(len(graph_changes.catalog(docs,'reviewer')),1)
