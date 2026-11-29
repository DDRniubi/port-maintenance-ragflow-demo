"""Exercise actual files, FTS publication, unchanged questions and stale reviews."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .common import ROOT
from .feedback import FeedbackStore, FeedbackService


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        parent = ROOT / 'outputs/knowledge_feedback_tests'
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = TemporaryDirectory(prefix='case_', dir=parent)
        self.folder = Path(self.temp.name).resolve()
        self.assertTrue(self.folder.is_relative_to(parent.resolve()))
        self.store = FeedbackStore(self.folder)
        s = self.store.scenario
        self.fields = {'question': s['question'], 'work_order_id': s['work_order_id'],
                       'problem': s['default_problem'], 'correction': s['default_correction'],
                       'evidence': [{'source_id': e['source_id'], 'quote': e['text']} for e in s['sources']]}

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_actual_document_publication_and_original_question(self):
        before = self.store.query(self.fields['question'])
        doc = self.store.submit(self.fields)
        self.assertEqual(doc['status'], 'DRAFT')
        self.assertEqual(before, {**self.store.query(self.fields['question']), 'queried_at': before['queried_at']})
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM chunk_index').fetchone()[0], 1)
        for suffix in ('md', 'html'):
            text = (self.folder / 'documents' / (doc['id'] + '.' + suffix)).read_text(encoding='utf-8')
            self.assertIn(self.fields['correction'], text)
            self.assertIn(self.fields['question'], text)
        self.store.publish(doc['id'], doc['binding'], True)
        result = self.store.recheck(doc['id'])
        self.assertTrue(result['passed'])
        self.assertEqual(len(result['checks']), 5)
        self.assertEqual(result['before']['question'], result['after']['question'])
        self.assertIn(self.fields['correction'], result['after']['answer'])
        self.assertEqual(result['after']['evidence'][0]['document_id'], doc['id'])
        self.assertEqual(result['after']['answer_mode'], 'local_fts5_evidence_excerpt')

    def test_unpublished_feedback_does_not_leak_and_no_early_recheck(self):
        doc = self.store.submit(self.fields)
        self.assertEqual(self.store.query(self.fields['question'])['evidence'][0]['id'], 'B1')
        with self.assertRaisesRegex(ValueError, '尚未入库'):
            self.store.recheck(doc['id'])
        with self.assertRaises(ValueError):
            self.store.publish(doc['id'], doc['binding'], False)
        self.assertEqual(self.store.generation(), 0)

    def test_fake_quote_and_changed_question_are_rejected(self):
        fake = deepcopy(self.fields)
        fake['evidence'][0]['quote'] = 'This invented statement does not exist in the registered original PDF.'
        with self.assertRaisesRegex(ValueError, '引文不在'):
            self.store.submit(fake)
        fake = deepcopy(self.fields)
        fake['question'] = '换一个更容易命中的新问题？'
        with self.assertRaisesRegex(ValueError, '保留原问题'):
            self.store.submit(fake)

    def test_tampered_document_or_stale_binding_cannot_publish(self):
        doc = self.store.submit(self.fields)
        with self.assertRaises(ValueError):
            self.store.publish(doc['id'], 'stale-binding', True)
        path = self.folder / 'documents' / (doc['id'] + '.md')
        path.write_text('changed after confirmation', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '文件与提交指纹'):
            self.store.publish(doc['id'], doc['binding'], True)
        self.assertEqual(self.store.generation(), 0)

    def test_stale_baseline_cannot_override_newer_feedback(self):
        first = self.store.submit(self.fields)
        other = deepcopy(self.fields)
        other['correction'] = '另一份待确认反馈：应依据登记来源区分公开手册和模拟测试内容。'
        second = self.store.submit(other)
        self.store.publish(first['id'], first['binding'], True)
        with self.assertRaisesRegex(ValueError, '知识版本已变化'):
            self.store.publish(second['id'], second['binding'], True)
        self.assertEqual(self.store.generation(), 1)

    def test_real_custom_text_is_indexed_and_older_feedback_is_superseded(self):
        first = self.store.submit(self.fields)
        self.store.publish(first['id'], first['binding'], True)
        self.fields['correction'] = '自定义模拟纠正编号 CUSTOM-FB-314：检查报告需要签名、日期，并明确区分软件演示字段。'
        second = self.store.submit(self.fields)
        self.store.publish(second['id'], second['binding'], True)
        answer = self.store.query(self.fields['question'])
        self.assertIn('CUSTOM-FB-314', answer['answer'])
        self.assertEqual(answer['generation'], 2)
        self.assertNotIn(first['id'], [e['document_id'] for e in answer['evidence']])
        self.assertEqual(self.store.document(first['id'])['status'], 'SUPERSEDED')
        self.assertEqual(self.store.query('完全不相关的船舶燃油价格是多少？')['status'], 'insufficient_evidence')

    def test_duplicates_and_restarts_preserve_records(self):
        first = self.store.submit(self.fields)
        self.assertEqual(first['id'], self.store.submit(self.fields)['id'])
        self.store.publish(first['id'], first['binding'], True)
        self.store.publish(first['id'], first['binding'], True)
        self.assertEqual(self.store.generation(), 1)
        reopened = FeedbackStore(self.folder)
        try:
            self.assertEqual(reopened.generation(), 1)
            self.assertIn(self.fields['correction'], reopened.query(self.fields['question'])['answer'])
        finally:
            reopened.close()

    def test_generated_html_escapes_user_text(self):
        self.fields['correction'] = '<script>alert("unsafe")</script> 这段模拟纠正用于检查反馈文档的 HTML 转义。'
        doc = self.store.submit(self.fields)
        text = (self.folder / 'documents' / (doc['id'] + '.html')).read_text(encoding='utf-8')
        self.assertNotIn('<script>', text)
        self.assertIn('&lt;script&gt;', text)

    def test_new_session_retains_previous_files(self):
        service = FeedbackService(self.folder / 'service')
        before = service.handle()
        state = service.handle('submit', {'fields': self.fields})
        old_session = service.session
        next_state = service.handle('new_session')
        self.assertNotEqual(next_state['session_id'], before['session_id'])
        self.assertEqual(next_state['generation'], 0)
        self.assertTrue((self.folder / 'service/sessions' / old_session / 'documents' / (state['current_document']['id'] + '.md')).exists())


if __name__ == '__main__':
    unittest.main()
