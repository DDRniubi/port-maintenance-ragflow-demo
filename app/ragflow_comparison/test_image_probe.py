"""Offline adapter contracts only. No cloud calls or real RAGFlow indexing."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import urllib.request
import urllib.error
import json
from unittest.mock import patch
from .image_service import LiveEmbeddings
from .image_probe import ImageEmbeddings,ENDPOINT,ROOT,normalized,adapter


class ImageProbeContracts(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.folder=Path(self.temp.name)
        self.config=dict(model='qwen3-vl-embedding',endpoint=ENDPOINT,dimensions=1024,api_key='TEST-ONLY',max_requests_per_validation=2)
        self.requests=[]
    def tearDown(self):self.temp.cleanup()
    def transport(self,body):
        self.requests.append(body)
        return dict(output=dict(embeddings=[dict(index=0,embedding=[2.0]+[0.0]*1023)]),request_id='TEST-ONLY',usage=dict(input_tokens=1))
    def encoder(self,**kwargs):return ImageEmbeddings(config=self.config,output=self.folder,transport=self.transport,**kwargs)
    def test_live_grant_limits_image_scope_budget_and_expiry(self):
        with patch('ragflow_comparison.image_service.OUTPUT',self.folder):
            encoder=LiveEmbeddings(config=self.config,transport=self.transport)
        first=encoder.add_asset(ROOT/'datasets/full_demo_v1/钢丝绳查询样例.png','TEST ONLY first')
        second=encoder.add_asset(ROOT/'datasets/dynamic_kb_demo_materials_v1/assets/figure_V1_original_p128.png','TEST ONLY second')
        encoder.grant([first],1);encoder.encode(first)
        with self.assertRaises(ValueError):encoder.encode(second)
        encoder.grant([second],0)
        with self.assertRaises(ValueError):encoder.encode(second)
        encoder.grant([second],1);encoder.expires=0
        with self.assertRaises(ValueError):encoder.encode(second)
        self.assertEqual(len(self.requests),1)
        encoder.grant([second],1);encoder.encode(second)
        encoder.expires=0;encoder.encode(first)
        self.assertEqual(len(self.requests),2)
    def test_live_grant_rejects_unregistered_images_and_plain_text(self):
        with patch('ragflow_comparison.image_service.OUTPUT',self.folder):
            encoder=LiveEmbeddings(config=self.config,transport=self.transport)
        for references,budget in [([],13),([],True),(['rfimage_'+'a'*64],1),(['text'],1)]:
            with self.assertRaises(ValueError):encoder.grant(references,budget)
        with self.assertRaises(ValueError):encoder.encode('ordinary text')
        self.assertEqual(self.requests,[])
    def test_permission_and_budget_precede_transport(self):
        with self.assertRaises(ValueError):self.encoder().encode('provider test')
        self.assertEqual(self.requests,[])
        encoder=self.encoder(allow=True);encoder.encode('test 1');encoder.encode('test 2')
        with self.assertRaises(ValueError):encoder.encode('test 3')
        self.assertEqual(len(self.requests),2)
        with self.assertRaises(ValueError):self.encoder(allow=True).encode('test 3')
        self.assertEqual(len(self.requests),2)
    def test_cache_uses_model_identity_and_can_be_read_without_cloud_permission(self):
        first=self.encoder(allow=True).encode('test same text')
        second=self.encoder().encode('test same text')
        self.assertEqual(first,second);self.assertEqual(len(self.requests),1)
        self.assertEqual(first[0],1.0)
    def test_unknown_image_reference_never_becomes_text_fallback(self):
        with self.assertRaises(ValueError):self.encoder(allow=True).encode('rfimage_'+'a'*64)
        self.assertEqual(self.requests,[])
    def test_invalid_provider_vectors_cannot_be_indexed(self):
        for values in ([0.0]*1024,[float('nan')]+[0.0]*1023,[True]+[0.0]*1023,[1.0]*512):
            with self.assertRaises(ValueError):normalized(values,1024)
    def test_changed_image_is_rejected_before_model_call(self):
        encoder=self.encoder(allow=True)
        ref=encoder.add_asset(ROOT/'datasets/full_demo_v1/钢丝绳查询样例.png','TEST ONLY')
        asset=encoder.assets[ref.removeprefix('rfimage_')];(self.folder/asset['path']).write_bytes(b'TEST ONLY changed bytes')
        with self.assertRaises(ValueError):encoder.image(ref)
        self.assertEqual(self.requests,[])
    def test_adapter_requires_authentication_and_hides_provider_secret(self):
        encoder=self.encoder(allow=True);server=adapter(encoder,'TEST-ONLY-LOCAL-TOKEN',port=0)
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            req=urllib.request.Request(base+'/v1/embeddings',data=b'{}',headers={'Content-Type':'application/json'})
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req,timeout=3)
            self.assertEqual(error.exception.code,401);self.assertEqual(self.requests,[])
            req=urllib.request.Request(base+'/v1/embeddings',data=b'{}',headers={'Content-Type':'application/json','Authorization':'Bearer TEST-ONLY-LOCAL-TOKEN'})
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req,timeout=3)
            self.assertEqual(error.exception.code,422)
            self.assertNotIn(self.config['api_key'],error.exception.read().decode())
            self.assertEqual(self.requests,[])
        finally:server.shutdown();server.server_close()
