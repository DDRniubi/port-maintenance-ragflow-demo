"""Deterministic DAG correctness tests. Model adapters are TEST ONLY."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from . import test_workbench as fixtures
from .test_full_workspace import WorkflowModels
from .test_graph_updates import TEST_ONLY_extract
from . import dependencies as dep,graph_updates as gu
from .alignment import maximum_assignment
from .core import digest


class DependencyTests(TestCase):
    setUp=fixtures.WorkbenchTests.setUp
    tearDown=fixtures.WorkbenchTests.tearDown

    def models(self):return WorkflowModels(self.root/'TEST-ONLY-MODELS')

    def metadata(self,revision=1):
        return dict(id='TEST-DAG',revision=revision,edition='W'+str(revision),title='DEMO ONLY DAG',device='crane',jurisdiction='DEMO',category='report',source_kind='user_revision')

    def node(self,identifier,text,kind='text',**fields):
        return dict(id=identifier,kind=kind,text=text,source_hash=digest([kind,text,fields.get('image_hash')]),page=1,bbox=[0,0,100,100],section='测试章节',location=identifier,source_url='/TEST-ONLY#'+identifier,related_ids=[],**fields)

    def build(self,nodes,previous=None,revision=1,models=None):
        db=self.w.store();dep.ensure(db);metadata=self.metadata(revision)
        try:
            engine,_=dep.build(db,metadata,nodes,models or self.models(),previous)
            value=engine.manifest();dep.verify(value,metadata,nodes);db.db.commit();return value
        finally:db.close()

    def action(self,value,key):return value['actions'][key]['action']

    def test_one_text_change_leaves_other_body_embedding_reused(self):
        nodes=[self.node('a','模拟岸桥 A 的润滑间隔为 30 天。'),self.node('b','独立检查记录必须填写模拟检查人员。')]
        before=self.build(nodes);nodes[0]['text']='模拟岸桥 A 的润滑间隔为 15 天。';nodes[0]['source_hash']=digest(nodes[0]['text'])
        after=self.build(nodes,before,2)
        self.assertEqual(self.action(after,'embedding:b:0'),'reused');self.assertIn(self.action(after,'embedding:a:0'),('computed','cached'))
        self.assertIn('embedding:a:0',after['affected'])

    def test_image_replacement_does_not_recompute_unrelated_text_vector(self):
        a=self.root/'a.png';b=self.root/'b.png';Image.new('RGB',(40,40),'red').save(a);Image.new('RGB',(40,40),'blue').save(b)
        nodes=[self.node('photo','',kind='image',image_path=str(a),image_hash=digest(a.read_bytes())),self.node('independent','模拟设备检查人员记录与图片无加工依赖。')]
        before=self.build(nodes);nodes[0].update(image_path=str(b),image_hash=digest(b.read_bytes()),source_hash=digest(b.read_bytes()))
        after=self.build(nodes,before,2)
        self.assertEqual(self.action(after,'embedding:independent:0'),'reused');self.assertEqual(self.action(after,'vision:photo'),'computed')
        self.assertNotIn('embedding:independent:0',after['affected'])

    def test_image_ocr_context_change_recomputes_associated_text_not_neighbour(self):
        path=self.root/'p.png';Image.new('RGB',(20,20),'white').save(path)
        photo=self.node('photo','',kind='image',image_path=str(path),image_hash=digest(path.read_bytes()))
        ocr=self.node('ocr','模拟标牌参数30',kind='ocr',derived_from='photo');photo['related_ids']=['ocr'];ocr['related_ids']=['photo']
        caption=self.node('caption','模拟结构图',kind='caption');caption['related_ids']=['ocr']
        nodes=[photo,ocr,caption,self.node('unrelated','其他正文不使用图片或图注。')]
        before=self.build(nodes);ocr['text']='模拟标牌参数15';ocr['source_hash']=digest(ocr['text']);after=self.build(nodes,before,2)
        self.assertEqual(self.action(after,'embedding:unrelated:0'),'reused');self.assertNotEqual(self.action(after,'embedding:caption:0'),'reused')

    def test_move_only_reuses_encoding_and_updates_citation(self):
        nodes=[self.node('a','模拟岸桥 A 的润滑间隔为 30 天。')];before=self.build(nodes)
        nodes[0].update(page=2,location='移动后的位置',bbox=[0,200,100,250],section='第二章',source_url='/TEST-ONLY#new')
        after=self.build(nodes,before,2)
        self.assertEqual(self.action(after,'embedding:a:0'),'reused');self.assertEqual(self.action(after,'anchor:a'),'computed')
        self.assertNotIn('embedding:a:0',after['affected'])

    def test_removed_input_traverses_old_dependencies_and_withdraws_records(self):
        nodes=[self.node('a','删除这个模拟维护步骤。'),self.node('b','保留这个独立模拟步骤。')];before=self.build(nodes)
        after=self.build(nodes[1:],before,2)
        self.assertIn('embedding:a:0',after['removed']);self.assertIn('embedding:a:0',after['affected']);self.assertEqual(self.action(after,'embedding:b:0'),'reused')
        self.assertTrue(all('a' not in r['source_ids'] for r in after['records']))

    def test_wrong_cached_output_is_rebuilt(self):
        nodes=[self.node('a','模拟维护信息必须保留来源。')];before=self.build(nodes);key=before['nodes']['embedding:a:0']['input_hash']
        db=self.w.store()
        try:db.db.execute('UPDATE workspace_processing_artifacts SET payload=? WHERE key=?',('[1]',key));db.db.commit()
        finally:db.close()
        changed=deepcopy(before);changed['nodes']['embedding:a:0']['value']=[1]
        after=self.build(nodes,changed,2);self.assertEqual(len(after['nodes']['embedding:a:0']['value']),384)
        self.assertEqual(self.action(after,'embedding:a:0'),'computed')

    def test_invalid_source_mapping_and_cycle_are_blocked(self):
        nodes=[self.node('a','模拟数据仅用于测试。')];value=self.build(nodes);meta=self.metadata()
        corrupt=deepcopy(value);corrupt['nodes']['text:a']['inputs']=['embedding:a:0']
        with self.assertRaises(ValueError):dep.verify(corrupt,meta,nodes)
        corrupt=deepcopy(value);corrupt['records'][0]['source_ids']=['missing']
        with self.assertRaises(ValueError):dep.verify(corrupt,meta,nodes)

    def test_content_cache_never_reuses_another_documents_source_identity(self):
        nodes=[self.node('a','相同文字也需要不同的资料来源映射。')];first=self.build(nodes)
        other=[self.node('different','相同文字也需要不同的资料来源映射。')];second=self.build(other)
        self.assertEqual(second['records'][0]['source_ids'],['different']);self.assertEqual(second['records'][0]['_embedding'],first['records'][0]['_embedding'])

    def test_graph_unchanged_fragment_reuses_extraction_and_deleted_fact_leaves_summary(self):
        nodes=[self.node('a','模拟岸桥 A 的润滑间隔为 30 天。'),self.node('b','独立记录用于保留模拟维护来源信息。')]
        db=self.w.store();dep.ensure(db);meta=self.metadata()
        try:
            engine,_=dep.build(db,meta,nodes,self.models())
            snap=gu.prepare_snapshot(meta,nodes,None,self.root/'TEST-ONLY-GRAPH',extractor=TEST_ONLY_extract,engine=engine)
            engine.graph_ready=True;before=engine.manifest(True);dep.verify(before,meta,nodes)
            calls=[]
            def spy(*args):calls.append(args[0]);return TEST_ONLY_extract(*args)
            meta=self.metadata(2);nodes[0]['text']='本条模拟润滑参数已撤回，不提供新的维护间隔。';nodes[0]['source_hash']=digest(nodes[0]['text'])
            after,_=dep.build(db,meta,nodes,self.models(),before)
            updated=gu.prepare_snapshot(meta,nodes,snap,self.root/'TEST-ONLY-GRAPH',extractor=spy,engine=after)
            self.assertEqual(len(calls),1);self.assertEqual(updated['relations'],[]);self.assertEqual(updated['communities'],[])
        finally:db.close()

    def test_joint_assignment_is_global_not_greedy(self):
        self.assertEqual(maximum_assignment([[.9,.8],[.85,0]]),{1:0,0:1})

    def test_cross_document_feedback_is_identified_for_invalidation(self):
        old=[self.node('original','模拟维护依据。')];new=deepcopy(old);new[0]['source_hash']='changed'
        documents=[dict(id='FB',title='测试反馈',references=[dict(node_id='original',content_hash=old[0]['source_hash'])])]
        affected=dep.external_impacts(documents,old,new,'SOURCE','reviewer')
        self.assertEqual([x['document_id'] for x in affected],['FB'])

    def test_legacy_description_with_changed_dependency_is_not_reused(self):
        from .graph_bridge import graph_data
        from .workbench import ROOT
        data=dict(source=ROOT/'TEST-ONLY.pdf',units={'u1':{},'u2':{}},page_by_unit={'u1':1,'u2':2},
            entities={'A':dict(id='A',type='equipment',description='OLD UNSUPPORTED DESCRIPTION',degree=1,units=['u1','u2']),
                      'B':dict(id='B',type='concept',description='valid',degree=1,units=['u2'])})
        relation=dict(id='r',source='A',target='B',units=['u2'],description='valid',weight=1)
        graph=graph_data(data,[relation],valid_units={'u2'})
        self.assertNotIn('OLD UNSUPPORTED DESCRIPTION',next(n for n in graph['nodes'] if n['id']=='A')['description'])

