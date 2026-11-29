"""Evidence alignment regression checks; no network or live model calls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from dynamic_kb_demo import graph_updates as gu


class GraphQuoteContracts(TestCase):
    def relation(self,quote):return dict(subject='模拟记录',subject_type='concept',predicate='不用于',object='设备判定',object_type='concept',condition='DEMO ONLY',quote=quote)
    def test_pdf_cjk_layout_spaces_recover_actual_source_span(self):
        text='前文。本记录不认定照片来自 M7，也 不据此填写断丝数量、绳径损失或缺陷等级。后文。'
        quote='也不据此填写断丝数量、绳径损失或缺陷等级'
        result=gu.validate_relations(dict(relations=[self.relation(quote)]),text)[0]
        self.assertEqual(result['quote'],'也 不据此填写断丝数量、绳径损失或缺陷等级')
        self.assertIn(result['quote'],text)
    def test_exact_existing_quotes_are_not_changed(self):
        quote='A record shall be retained for six months.'
        self.assertEqual(gu.align_source_quote(quote,'prefix '+quote+' suffix'),quote)
    def test_alignment_cannot_rewrite_numbers_negation_punctuation_or_latin_words(self):
        for source,quote in [('本记录不用于设备判定','本记录用于设备判定'),('模拟读数为 1 5 mm','模拟读数为 15 mm'),
            ('This is not able to run.','This is notable to run.'),('本记录保留六个月','本记录保留三个月'),
            ('检查甲项。再检查乙项。','检查甲项再检查乙项'),('检查第一项，然后检查第二项','检查第一项第二项')]:
            with self.subTest(quote=quote),self.assertRaises(ValueError):gu.align_source_quote(quote,source)
    def test_real_response_cache_can_reuse_layout_aligned_quotes_without_new_calls(self):
        text='本记录也 不据此填写断丝数量。';quote='本记录也不据此填写断丝数量'
        raw=dict(id='TEST-ONLY',model='TEST-ONLY',choices=[dict(finish_reason='stop',message=dict(content=json.dumps(dict(relations=[self.relation(quote)]))))])
        with TemporaryDirectory() as tmp,patch.object(gu,'configuration',return_value={'TEST':'ONLY'}),patch('ragflow_comparison.client.load',return_value={'answer_backend':'qwen'}):
            first=gu.save_qwen_response(raw,text,{},tmp)
            second=gu.extract(text,{},tmp,allow=False)
            self.assertEqual(first['relations'],second['relations']);self.assertTrue(second['cache_hit'])
            self.assertIn(second['relations'][0]['quote'],text)
            self.assertEqual(first['output_hash'],gu.digest(first['output']))
    def test_truncated_or_invalid_response_cannot_become_accepted_cache(self):
        for finish,content in [('length','{"relations":[]}'),('stop','invalid JSON')]:
            with TemporaryDirectory() as tmp,patch.object(gu,'configuration',return_value={'TEST':'ONLY'}):
                raw=dict(choices=[dict(finish_reason=finish,message=dict(content=content))])
                with self.assertRaises(ValueError):gu.save_qwen_response(raw,'TEST source',{},tmp)
                self.assertEqual(list(Path(tmp).glob('*.json')),[])
