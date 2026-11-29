"""Demo workflow regression. Workflow substitutes stay inside isolated test sessions."""
import base64
from copy import deepcopy
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import patch
import numpy as np
from PIL import Image
import pdfplumber
from . import test_workbench as fixtures
from .core import read,digest
from .workspace import Workspace
from .workbench import ROOT
from .materials import extract,align_nodes,chunks
from .local_models import LocalModels
from .qwen_answer import prepare,validate


class WorkflowModels:
    def __init__(self,cache):self.cache=cache;cache.mkdir(exist_ok=True)
    def embeddings(self,texts,role='passage'):return np.ones((len(texts),384),dtype=np.float32)
    def images(self,paths):return np.ones((len(paths),512),dtype=np.float32)
    def status(self):return dict(e5=True,reranker=True,clip=True,ocr=True)
    def ocr(self,path):return dict(lines=[])


class FullWorkspaceTests(TestCase):
    setUp=fixtures.WorkbenchTests.setUp
    def tearDown(self):
        if hasattr(self,'workspace'):self.workspace.pool.shutdown(wait=True)
        fixtures.WorkbenchTests.tearDown(self)
    def ws(self):
        if not hasattr(self,'workspace'):
            self.workspace=Workspace(self.w);self.workspace.models=WorkflowModels(self.root/'TEST-ONLY-MODEL-CACHE')
        return self.workspace
    def fields(self,name='word1',docid='TEST-WORD'):
        item=next(x for x in read(ROOT/'datasets/full_demo_v1/examples.json')['samples'] if x['id']==name)
        return dict(item,document_id=docid,filename=item['file'],data_base64=base64.b64encode((ROOT/'datasets/full_demo_v1'/item['file']).read_bytes()).decode())
    def publish(self,d):return self.ws().publish(d['id'],d['binding'],True,True,'reviewer')
    def test_office_positions_headers_units_and_merges_are_real(self):
        for sample in ['word1','excel']:
            d=self.ws().prepare(self.fields(sample,'TEST-'+sample),'editor');nodes=d['payload']['nodes']
            self.assertTrue(nodes);self.assertTrue(all(n['location'] for n in nodes))
            if sample=='word1':self.assertTrue(any('正文段落' in n['location'] for n in nodes));self.assertTrue(any(n['kind']=='table' for n in nodes))
            else:
                t=next(n for n in nodes if n['kind']=='table')
                self.assertIn('mm',' '.join(t['headers']));self.assertIn('A1:F1',t['merged_ranges'])
    def test_unpublished_draft_is_not_in_retrieval_collection(self):
        d=self.ws().prepare(self.fields(),'editor')
        self.assertFalse(any(x['id']==d['document_id'] for x in self.ws().state()['documents']))
        self.publish(d);self.assertTrue(any(x['id']==d['document_id'] for x in self.ws().state()['documents']))
    def test_published_preview_tampering_is_detected_before_query(self):
        d=self.ws().prepare(self.fields(),'editor');self.publish(d)
        preview=next(p for p in d['payload']['files'] if p.endswith('.html'));Path(preview).write_text('tampered after publication',encoding='utf-8')
        with self.assertRaises(ValueError):self.ws().collection()
    def test_changed_files_and_stale_baselines_cannot_publish(self):
        a=self.ws().prepare(self.fields(docid='TEST-A'),'editor');b=self.ws().prepare(self.fields(docid='TEST-B'),'editor')
        self.publish(a)
        with self.assertRaises(ValueError):self.publish(b)
        d=self.ws().prepare(self.fields(docid='TEST-C'),'editor');Path(next(k for k in d['payload']['files'] if k.endswith('.html'))).write_text('tampered',encoding='utf-8')
        with self.assertRaises(ValueError):self.publish(d)
    def test_role_gates_and_document_scope_are_enforced_by_server_logic(self):
        with self.assertRaises(PermissionError):self.ws().action('stage',self.fields(),'reader')
        fields=self.fields();fields['allowed_roles']=['reviewer'];d=self.ws().prepare(fields,'reviewer');self.publish(d)
        with self.assertRaises(PermissionError):self.ws().action('publish',dict(id=d['id'],binding=d['binding'],reviewed=True),'editor')
        self.assertFalse(any(x['id']==d['document_id'] for x in self.ws().state('reader')['documents']))
        with self.assertRaises(PermissionError):self.ws().action('document',dict(document_id=d['document_id']),'reader')
        r=self.ws().h.retrieve(dict(question='inspection record',document_ids=[d['document_id']],role='reader'),False)
        self.assertEqual(r['evidence'],[])
    def test_ambiguous_reimport_is_blocked_until_explicit_resolution(self):
        a=self.ws().prepare(self.fields(),'editor');self.publish(a)
        b=self.ws().prepare(self.fields('word2'),'editor');self.assertTrue(b['payload']['issues'])
        with self.assertRaises(ValueError):self.publish(b)
        selected={};used=set()
        for issue in b['payload']['issues']:
            target=next((x for x in issue['candidates'] if x not in used),'new');selected[issue['new_id']]=target;used.add(target)
        fixed=self.ws().resolve(b['id'],selected,'editor');self.assertFalse(fixed['payload']['issues']);self.publish(fixed)
    def test_direct_object_edit_does_not_guess_between_repeated_paragraphs(self):
        a=self.ws().prepare(self.fields(),'editor');self.publish(a);n=a['payload']['nodes'][1]
        b=self.ws().prepare(dict(document_id=a['document_id'],mode='text',node_id=n['id'],text='DEMO ONLY explicitly edited selected source object.'),'editor')
        self.assertFalse(b['payload']['issues']);self.assertTrue(any(x['id']==n['id'] for x in b['payload']['nodes']));self.publish(b)
    def test_history_restores_edited_content_instead_of_reparsing_the_original(self):
        a=self.ws().prepare(self.fields(),'editor');self.publish(a);n=a['payload']['nodes'][1]
        b=self.ws().prepare(dict(document_id=a['document_id'],mode='text',node_id=n['id'],text='DEMO ONLY earlier independent edit HISTORY-271.'),'editor');self.publish(b)
        c=self.ws().prepare(dict(document_id=a['document_id'],mode='text',node_id=n['id'],text='DEMO ONLY later independent edit HISTORY-314.'),'editor');self.publish(c)
        self.ws().action('rollback',dict(id=b['id']),'reviewer');self.ws().pool.submit(lambda:None).result(timeout=20)
        task=self.ws().state()['tasks'][0];restored=self.ws().draft(task['result']['draft_id'])
        self.assertTrue(any('HISTORY-271' in n['text'] for n in restored['payload']['nodes']));self.assertGreater(restored['revision'],c['revision'])
    def test_formula_without_cached_result_requires_review(self):
        from openpyxl import Workbook
        file=self.root/'formula.xlsx';book=Workbook();book.active.append(['value','formula']);book.active.append([2,'=A2*2']);book.save(file);book.close()
        d=self.ws().prepare(dict(filename='formula.xlsx',data_base64=base64.b64encode(file.read_bytes()).decode(),title='TEST formula',device='crane'),'editor')
        self.assertTrue(d['payload']['quality_review'])
        with self.assertRaises(ValueError):self.ws().publish(d['id'],d['binding'],True,False,'reviewer')
    def test_chunk_mapping_supports_many_to_one_and_one_to_many(self):
        nodes=[dict(id='a',text='A sentence. '*500,kind='text',related_ids=['b'],source_hash='A'),dict(id='b',text='Shared header (mm).',kind='text',related_ids=[],source_hash='B')]
        records,reverse=chunks(nodes);self.assertGreater(len(reverse['a']),1);self.assertTrue(any(len(r['source_ids'])>1 for r in records));self.assertGreater(len(reverse['b']),1)
    def test_page_move_reuses_identity_and_repeated_content_is_not_silently_matched(self):
        old=[dict(id='a',kind='text',text='Unique content',source_hash='same',page=1,location='page 1',related_ids=[])]
        new=[dict(old[0],id='new',page=3,location='page 3')]
        aligned,issues,changes=align_nodes(old,new);self.assertEqual(aligned[0]['id'],'a');self.assertEqual(changes[0]['change'],'moved');self.assertFalse(issues)
        old.append(dict(old[0],id='b'));new.append(dict(new[0],id='other'))
        self.assertTrue(align_nodes(old,new)[1])
    def test_backup_and_isolated_restore_preserve_database_and_sources(self):
        d=self.ws().prepare(self.fields(),'editor');self.publish(d)
        before=self.ws().collection()[3];backup=self.ws().backup('reviewer');check=self.ws().restore_check(backup['id'],'reviewer')
        self.assertTrue(check['passed']);self.assertEqual(self.ws().collection()[3],before)
    def test_revoke_removes_document_without_deleting_original(self):
        d=self.ws().prepare(self.fields(),'editor');self.publish(d);path=ROOT/d['payload']['metadata']['path']
        self.ws().action('revoke',dict(document_id=d['document_id']),'reviewer')
        self.assertFalse(any(x['id']==d['document_id'] for x in self.ws().state()['documents']));self.assertTrue(path.exists())
        self.ws().action('reactivate',dict(document_id=d['document_id']),'reviewer')
        restored=next(x for x in self.ws().state()['documents'] if x['id']==d['document_id']);self.assertGreater(restored['revision'],d['revision'])
    def test_issue_without_evidence_is_saved_but_not_published(self):
        before=self.ws().collection()[3]
        result=self.ws().action('feedback_issue',dict(question='Test question',problem='A sufficiently specific problem without evidence'),'editor')
        self.assertTrue(result['id'].startswith('I-'));self.assertEqual(self.ws().collection()[3],before);self.assertTrue(self.ws().state()['issues'])
    def test_blank_image_does_not_receive_an_arbitrary_generic_answer(self):
        image=Image.new('RGB',(120,120),'white');stream=io.BytesIO();image.save(stream,format='PNG')
        r=self.ws().query(dict(image_base64=base64.b64encode(stream.getvalue()).decode(),engine='learned',role='reader'))
        self.assertFalse(r['evidence']);self.assertTrue(r['image_quality_notice'])
    def test_reimport_source_identifiers_remain_unique_when_positions_are_reused(self):
        a=self.ws().prepare(self.fields(),'editor');self.publish(a);b=self.ws().prepare(self.fields('word2'),'editor')
        ids=[n['id'] for n in b['payload']['nodes']];self.assertEqual(len(ids),len(set(ids)))


class RealLocalModelTests(TestCase):
    def test_actual_dense_and_learned_rerank_separate_relevant_text(self):
        m=LocalModels();vectors=m.embeddings(['检查记录应签名并保存','Inspection records should be signed and retained.','Bananas are yellow.'])
        self.assertEqual(vectors.shape,(3,384));self.assertGreater(float(vectors[0]@vectors[1]),float(vectors[0]@vectors[2]))
        scores=m.rerank('检查记录如何保存？',['Inspection records should be retained.','Bananas are yellow.']);self.assertGreater(scores[0],scores[1])
    def test_scanned_pdf_has_no_text_layer_and_ocr_reads_real_pixels(self):
        path=ROOT/'datasets/full_demo_v1/公开指南扫描件.pdf'
        with pdfplumber.open(path) as pdf:self.assertFalse((pdf.pages[0].extract_text() or '').strip())
        with TemporaryDirectory(dir=ROOT/'outputs') as folder:
            nodes=extract(path,folder,LocalModels());ocr=[n for n in nodes if n['kind']=='ocr'];self.assertGreater(len(ocr),10)
            self.assertTrue(any('equipment' in n['text'].lower() for n in ocr));self.assertTrue(all(n['derived_from'] for n in ocr))
    def test_actual_clip_encodes_picture_and_text_in_same_dimension(self):
        m=LocalModels();p=ROOT/'datasets/full_demo_v1/钢丝绳查询样例.png';a=m.images([p])[0];self.assertEqual(a.shape,(512,));self.assertAlmostEqual(float(a@a),1,places=4);self.assertEqual(m.image_text('wire rope').shape,(512,))
    def test_visual_generation_payload_attaches_real_image_and_validates_image_identity(self):
        p=ROOT/'datasets/full_demo_v1/钢丝绳查询样例.png'
        snapshot=dict(query='Describe this image using the source.',version='TEST',generation=1,status='EVIDENCE_FOUND',evidence=[dict(node_id='image1',kind='image',excerpt='',source_type='imported_source',version='TEST',source_pdf_page=1,package_pdf_page=1,image_attached=True)],vision_images=[dict(id='E1',path=str(p))])
        payload,evidence=prepare(snapshot,'qwen3-vl-plus');parts=payload['messages'][1]['content'];self.assertTrue(any(x['type']=='image_url' for x in parts))
        answer=dict(status='answered',answer='TEST image observation',citations=[dict(id='E1',type='image',observation='TEST ONLY observation')]);self.assertEqual(validate(answer,evidence),[])
        evidence[0]['image_attached']=False;self.assertIn('invalid_image_citation',validate(answer,evidence))


if __name__=='__main__':main()
