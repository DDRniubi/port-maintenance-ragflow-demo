"""Isolated image-index contracts; fake transport never contacts a model/service."""
import hashlib
from unittest import TestCase
from unittest.mock import patch
from dynamic_kb_demo.workbench import ROOT,url
from . import test_integration as fixtures
from .remote_images import RemoteImages
from . import removal


class TEST_ONLY_Encoder:
    missing=False
    def __init__(self,*args,**kwargs):pass
    def add_asset(self,path,*args,**kwargs):return 'rfimage_'+hashlib.sha256(path.read_bytes()).hexdigest()
    def image(self,reference):
        if self.missing:raise ValueError('Cloud embedding call not enabled for this run')
        return [1.0]


class RemoteImageContracts(TestCase):
    setUpFixture=fixtures.Workflows.setUpFixture
    baseSetUp=fixtures.Workflows.setUp
    tearDown=fixtures.Workflows.tearDown
    draft=fixtures.Workflows.draft
    publish=fixtures.Workflows.publish
    def setUp(self):
        self.baseSetUp();self.publish(self.draft());self.doc=self.ws.document(self.docid)['document']
        self.images=RemoteImages(self.ws.h.remote)
        self.images.runtime=lambda:dict(model_id='TEST-ONLY-IMAGE',base_url='https://test.invalid')
        self.bridge_calls=[]
        def bridge(path,body=None):
            self.bridge_calls.append((path,body));return dict(calls=[])
        self.images.bridge=bridge
        self.path=ROOT/'datasets/full_demo_v1/钢丝绳查询样例.png'
        self.node=dict(id='TEST-IMAGE-NODE',document_id=self.docid,image_url=url(self.path),kind='image',text='',source_hash='TEST-ONLY-HASH',page=1,location='TEST ONLY')
        self.encoder_patch=patch('ragflow_comparison.remote_images.ImageEmbeddings',TEST_ONLY_Encoder);self.encoder_patch.start();self.addCleanup(self.encoder_patch.stop)
        self.fields=dict(_query_image_path=str(self.path),allow_image_api=False)
        TEST_ONLY_Encoder.missing=False
    def test_picture_search_uses_only_registered_remote_image_documents(self):
        result=self.images.search([self.doc],[self.node],self.fields,{})
        self.assertEqual(len(result['hits']),1)
        self.assertEqual(result['hits'][0]['node']['id'],self.node['id'])
        calls=[d for m,p,d in self.remote.calls if p=='/retrieval']
        self.assertEqual(calls[-1]['document_ids'],[result['hits'][0]['remote_document']])
        self.assertEqual(calls[-1]['keywords_similarity_weight'],0)
        self.assertEqual(self.bridge_calls[0][1]['max_requests'],0)
    def test_new_cloud_encoding_requires_explicit_consent_before_upload(self):
        TEST_ONLY_Encoder.missing=True;count=len(self.remote.calls)
        with self.assertRaises(PermissionError):self.images.search([self.doc],[self.node],self.fields,{})
        self.assertEqual(len(self.remote.calls),count)
        self.images.search([self.doc],[self.node],dict(self.fields,allow_image_api=True),{})
        self.assertEqual(self.bridge_calls[0][1]['max_requests'],1)
    def test_changed_picture_excludes_old_remote_item_on_next_query(self):
        old=self.images.search([self.doc],[self.node],self.fields,{})['hits'][0]['remote_document']
        changed=dict(self.node,image_url=url(ROOT/'datasets/dynamic_kb_demo_materials_v1/assets/figure_V1_original_p128.png'))
        result=self.images.search([dict(self.doc,edition='W2')],[changed],self.fields,{})
        self.assertNotEqual(old,result['hits'][0]['remote_document'])
        last=next(d for m,p,d in reversed(self.remote.calls) if p=='/retrieval')
        self.assertNotIn(old,last['document_ids'])
    def test_remove_covers_image_index_and_suppresses_picture_query(self):
        self.images.search([self.doc],[self.node],self.fields,{})
        plan=removal.plan(self.ws.h.remote,self.doc)
        image_group=next(g for g in removal.public_plan(plan)['groups'] if g['kind']=='image')
        self.assertEqual(image_group['delete'],1)
        removal.execute(self.ws.h.remote,self.doc,plan['binding'])
        before=len(self.remote.calls)
        result=self.images.search([self.doc],[self.node],self.fields,{})
        self.assertEqual(result['hits'],[]);self.assertEqual(len(self.remote.calls),before)
        status=self.images.state([self.doc],[self.node])[self.docid]
        self.assertTrue(status['removed']);self.assertEqual(status['ready'],0)
    def test_no_image_sources_sends_no_remote_or_cloud_request(self):
        before=len(self.remote.calls)
        self.assertEqual(self.images.search([self.doc],[],self.fields,{})['hits'],[])
        self.assertEqual(len(self.remote.calls),before);self.assertEqual(self.bridge_calls,[])
