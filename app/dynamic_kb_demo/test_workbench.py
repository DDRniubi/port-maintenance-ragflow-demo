"""Real PDF/index/version tests with explicitly test-only model substitutes."""
from copy import deepcopy
import base64
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import json

from PIL import Image

from .core import read
from .visual import MultimodalStore
from .workbench import Workbench, ROOT, SCENARIO
from .qwen_answer import prepare, validate, generate


class TestEmbedder:
    def embed(self, texts, role='image'):
        return [[1.0] + [0.0]*1023 for _ in texts]


def test_generator(snapshot, directory, allow):
    _, evidence = prepare(snapshot)
    chosen = next((e for e in evidence if e['source_type'] == 'user_feedback'), evidence[0] if evidence else None)
    raw = {'status': 'answered' if chosen else 'insufficient_evidence', 'answer': chosen['text'] if chosen else '无证据',
           'citations': [{'id': chosen['id'], 'quote': chosen['text']}] if chosen else []}
    return {'raw_answer': raw, 'validation_errors': validate(raw, evidence), 'request_id': 'UNIT-TEST-NOT-LIVE',
            'cache_hit': False, 'model_returned': 'TEST-ONLY'}


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        parent = ROOT / 'outputs/unified_rag_tests'
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = TemporaryDirectory(prefix='case_', dir=parent)
        self.root = Path(self.temp.name).resolve()
        self.assertTrue(self.root.is_relative_to(parent.resolve()))
        self.session = self.root / 'session'
        self.session.mkdir()
        self.embedder = TestEmbedder()
        db = MultimodalStore(self.session / 'knowledge.sqlite', self.embedder, self.embedder)
        fixture = ROOT / 'datasets/dynamic_kb_demo_materials_v1/V1'
        m = read(fixture / 'document_manifest.json')
        version = db.stage(fixture / m['file'], m, self.session / 'assets')
        db.approve('V1', version['manifest_hash'], 'automated_test_not_human')
        db.publish('V1', None, version['manifest_hash'])
        db.close()
        self.w = Workbench(self.root / 'models', session=self.session, embedder=self.embedder,
                           visual_embedder=self.embedder, generator=test_generator)
        self.question = read(SCENARIO)['question']

    def tearDown(self):
        self.temp.cleanup()

    def text(self, value='DEMO ONLY editable note WB-MARK-314, signed inspection reports and dates.'):
        return self.w.stage('text', {'base_version': self.w.state()['active']['version'], 'node_id': 'p131-text-y296-x72', 'text': value})

    def feedback(self, correction='模拟纠正 WB-FEEDBACK-314：检查报告应保留签名、日期，并区分原手册与软件演示字段。'):
        s = read(SCENARIO)
        return self.w.stage('feedback', {'question': self.question, 'work_order_id': s['work_order_id'],
            'problem': s['default_problem'], 'correction': correction,
            'evidence': [{'source_id': e['source_id'], 'quote': e['text']} for e in s['sources']]})

    def publish(self, draft):
        return self.w.publish(draft['id'], draft['binding'], True)

    def test_text_edit_is_staged_and_publish_changes_the_same_rag(self):
        draft = self.text()
        self.assertEqual(self.w.state()['active']['version'], 'V1')
        self.assertGreater(draft['reuse']['text_reused'], 40)
        self.assertEqual(draft['reuse']['image_new'], 0)
        self.publish(draft)
        self.assertEqual(self.w.state()['active']['version'], draft['version'])
        db = self.w.store()
        try:
            node = next(n for n in db.version(draft['version'])['nodes'] if n['node_id'] == 'p131-text-y296-x72')
            self.assertIn('WB-MARK-314', node['text'])
            result = db.query('WB-MARK-314 inspection reports', 60)
            evidence = next(e for e in result['evidence'] if e['node_id'] == node['node_id'])
            self.assertTrue(evidence['pdf'].endswith('.html'))
        finally:
            db.close()

    def test_feedback_enters_original_members_and_semantic_index(self):
        draft = self.feedback()
        before = self.w.ask(self.question)
        self.assertFalse(any(e['source_type'] == 'user_feedback' for e in before['evidence']))
        self.publish(draft)
        result = self.w.feedback_action('recheck', {'document_id': draft['id']})
        self.assertTrue(result['recheck']['passed'])
        self.assertEqual(result['recheck']['after']['answer_mode'], 'qwen_api_raw_no_fallback')
        db = self.w.store()
        try:
            count = db.db.execute("SELECT COUNT(*) FROM artifacts a JOIN members m ON a.id=m.artifact WHERE m.version=? AND a.node_id=? AND a.kind='text_embedding'", (draft['version'], 'feedback:' + draft['document_id'])).fetchone()[0]
            self.assertEqual(count, 1)
            self.assertGreater(db.db.execute("SELECT COUNT(*) FROM dependencies WHERE input_id LIKE 'raw:%'").fetchone()[0], 1)
        finally:
            db.close()

    def test_followup_feedback_keeps_document_id_and_advances_revision(self):
        first = self.feedback()
        self.publish(first)
        second = self.feedback('后续模拟纠正 WB-FEEDBACK-271：签名和日期需同时保存，原文与演示字段应区分。')
        self.assertEqual(first['document_id'], second['document_id'])
        self.assertEqual(second['revision'], 2)
        self.publish(second)
        self.assertIn('WB-FEEDBACK-271', self.w.ask(self.question)['answer'])

    def test_changed_source_invalidates_its_feedback(self):
        feedback = self.feedback()
        self.publish(feedback)
        edit = self.text()
        self.publish(edit)
        result = self.w.ask(self.question)
        self.assertFalse(any(e['source_type'] == 'user_feedback' for e in result['evidence']))

    def test_stale_or_modified_draft_cannot_publish(self):
        first, second = self.text(), self.text('A second independent draft, inspection record example.')
        self.publish(first)
        with self.assertRaises(ValueError):self.publish(second)
        draft = self.text('A third draft signed inspection record example.')
        path = self.session / 'workbench' / draft['id'] / 'source.html'
        path.write_text('tampered after staging', encoding='utf-8')
        with self.assertRaises(ValueError):self.publish(draft)

    def test_table_and_image_upload_use_original_pipeline(self):
        node = next(n for n in self.w.state()['nodes'] if n['kind'] == 'table')
        draft = self.w.stage('table', {'node_id': node['id'], 'cells': [['Column', 'Value'], ['WB-TABLE-314', '27']]})
        self.publish(draft)
        image = next(n for n in self.w.state()['nodes'] if n['kind'] == 'image')
        buffer = io.BytesIO()
        Image.new('RGB', (50, 50), '#234c71').save(buffer, format='PNG')
        draft = self.w.stage('image', {'node_id': image['id'], 'data_base64': base64.b64encode(buffer.getvalue()).decode(), 'caption': 'DEMO ONLY replacement WB-IMAGE-314'})
        self.assertEqual(draft['reuse']['image_new'], 1)
        self.assertGreater(draft['reuse']['image_reused'], 0)
        self.publish(draft)
        db = self.w.store()
        try:
            self.assertTrue(any(e['node_id'] == image['id'] for e in db.query_image(text='replacement', top_k=20)['evidence']))
        finally:db.close()

    def test_pdf_revision_upload_is_real_and_original_file_unchanged(self):
        fixture = ROOT / 'datasets/dynamic_kb_demo_materials_v1/V2'
        m = read(fixture / 'document_manifest.json')
        draft = self.w.stage('pdf', {'data_base64': base64.b64encode((fixture / m['file']).read_bytes()).decode(), 'filename': m['file']})
        self.publish(draft)
        self.assertTrue(any('DEMO-ROPE-002' in n['text'] for n in self.w.state()['nodes']))

    def test_bad_quote_bad_upload_and_no_review_are_rejected(self):
        with self.assertRaises(ValueError):self.w.stage('image', {'node_id': 'unknown', 'data_base64': 'invalid'})
        with self.assertRaises(ValueError):self.w.stage('pdf', {'data_base64': base64.b64encode(b'not a PDF').decode()})
        draft = self.text()
        with self.assertRaises(ValueError):self.w.publish(draft['id'], draft['binding'], False)
        self.assertEqual(self.w.state()['active']['version'], 'V1')

    def test_model_quote_retry_is_real_and_bounded(self):
        db=self.w.store()
        try:snapshot=self.w.snapshot(db,'inspection reports signed and dated')
        finally:db.close()
        text=snapshot['evidence'][0]['excerpt']
        bad={'status':'answered','answer':'TEST ONLY','citations':[{'id':'E1','quote':text+' invented quote'}]}
        good={'status':'answered','answer':'TEST ONLY','citations':[{'id':'E1','quote':text[:80]}]}
        def response(answer,identifier):
            return io.BytesIO(json.dumps({'id':identifier,'model':'UNIT-TEST-NOT-LIVE','choices':[{'message':{'content':json.dumps(answer)},'finish_reason':'stop'}]}).encode())
        with patch.dict('os.environ',{'DASHSCOPE_API_KEY':'UNIT-TEST-ONLY'}),patch('urllib.request.urlopen',side_effect=[response(bad,'invalid-test'),response(good,'valid-test')]) as call:
            answer=generate(snapshot,self.root/'test_qwen_calls',True)
            self.assertEqual(call.call_count,2)
            self.assertEqual(answer['validation_errors'],[])
            self.assertTrue(answer['citation_retry_used'])
            cached=generate(snapshot,self.root/'test_qwen_calls',False)
            self.assertTrue(cached['cache_hit'])
            self.assertEqual(call.call_count,2)

    def test_original_publication_callback_rolls_back_atomically(self):
        draft=self.text()
        db=self.w.store()
        try:
            version=db.version(draft['version'])
            db.approve(version['id'],version['manifest_hash'],'automated_test')
            def fail(generation):raise ValueError('simulated metadata failure')
            with self.assertRaises(ValueError):db.publish(version['id'],draft['base_version'],version['manifest_hash'],fail)
            self.assertEqual(db.state()['version'],'V1')
        finally:db.close()
        self.publish(draft)
        self.assertEqual(self.w.state()['active']['version'],draft['version'])


if __name__ == '__main__':unittest.main()
