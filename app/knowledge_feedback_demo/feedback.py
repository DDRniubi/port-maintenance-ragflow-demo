"""Persistent, source-bound feedback documents and an auditable local retrieval loop.

The feedback namespace supplements the existing PDF demo. It never rewrites its
original PDFs or claims that an extractive response is a new language-model call.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .common import ROOT, ASSETS, atomic_write, digest, read, QUESTION

FIXTURES = ROOT / 'datasets/knowledge_feedback_v1'
OUTPUT = ROOT / 'outputs/knowledge_feedback_workflow'


def now():
    return datetime.now(timezone.utc).isoformat()


def normalize(text):
    return re.sub(r'\s+', ' ', text).strip()


def tokens(text):
    result = re.findall(r'[a-z0-9]+(?:[_-][a-z0-9]+)*', text.lower())
    for run in re.findall(r'[\u3400-\u9fff]+', text):
        result.extend('zh' + run[i:i+2] for i in range(len(run)-1))
        if len(run) == 1:
            result.append('zh' + run)
    return list(dict.fromkeys(result))[:250]


def file_url(path):
    return '/' + quote(Path(path).resolve().relative_to(ROOT.resolve()).as_posix(), safe='/')


def prepare():
    """Extract existing parsed PDF nodes, not manually authored answer fixtures."""
    archive = ROOT / 'outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite'
    connection = sqlite3.connect(f'{archive.resolve().as_uri()}?mode=ro', uri=True)
    sources = []
    try:
        for version in ('V1', 'V2'):
            row = connection.execute('SELECT nodes FROM versions WHERE id=?', (version,)).fetchone()
            if not row:
                raise ValueError('既有知识库缺少原始解析节点。')
            node = next(n for n in json.loads(row[0]) if n['node_id'] == 'p131-text-y296-x72')
            manifest = read(ROOT / f'datasets/dynamic_kb_demo_materials_v1/{version}/document_manifest.json')
            pdf = ROOT / f'datasets/dynamic_kb_demo_materials_v1/{version}' / manifest['file']
            if hashlib.sha256(pdf.read_bytes()).hexdigest() != manifest['sha256']:
                raise ValueError('既有来源 PDF 与清单指纹不一致。')
            sources.append({'source_id': version, 'title': '公开原手册选页' if version == 'V1' else '既有 V2 软件演示修订',
                            'kind': 'official_excerpt' if version == 'V1' else 'demo_revision',
                            'text': node['text'], 'node_id': node['node_id'], 'source_page': node['source_page'],
                            'package_page': node['package_page'], 'pdf_relative': str(pdf.relative_to(ROOT)).replace('\\', '/'),
                            'pdf_sha256': manifest['sha256'], 'source_database': str(archive.relative_to(ROOT)).replace('\\', '/')})
    finally:
        connection.close()
    question = QUESTION
    scenario = {
        'question': question, 'work_order_id': 'WO-DEMO-01', 'title': '检查记录要求的来源范围纠正',
        'baseline_source_id': 'V2', 'scope': '只纠正原手册要求与软件演示字段的适用范围，不更改技术阈值。',
        'default_problem': '原问题指向原手册物理第 131 页。当前演示版本检索到的是 V2 软件测试字段，需要补充纠正依据，避免将演示字段理解为原手册新增要求。',
        'default_correction': '原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。',
        'sources': sources,
        'provenance': '来源正文取自工程既有 SQLite 中的 PDF 解析节点，同时核对本地 PDF 的 SHA-256；没有重新制作或冒充官方修订。'
    }
    atomic_write(FIXTURES / 'scenario.json', json.dumps(scenario, ensure_ascii=False, indent=2) + '\n')


class FeedbackStore:
    def __init__(self, folder, scenario=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.scenario = read(FIXTURES / 'scenario.json') if scenario is None else scenario
        self.sources = {s['source_id']: s for s in self.scenario['sources']}
        self.db = sqlite3.connect(self.folder / 'knowledge.sqlite')
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), generation INTEGER, source_hash TEXT);
        CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, status TEXT, base_generation INTEGER, published_generation INTEGER,
            binding TEXT, input_hash TEXT UNIQUE, payload TEXT, md_hash TEXT, html_hash TEXT, created_at TEXT, published_at TEXT);
        CREATE TABLE IF NOT EXISTS chunks(id TEXT PRIMARY KEY, document_id TEXT, question_key TEXT, body TEXT, generation INTEGER);
        CREATE VIRTUAL TABLE IF NOT EXISTS chunk_index USING fts5(chunk_id UNINDEXED, terms);
        CREATE TABLE IF NOT EXISTS events(sequence INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, action TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS rechecks(id INTEGER PRIMARY KEY AUTOINCREMENT, result TEXT);
        ''')
        fingerprint = digest(self.scenario)
        state = self.db.execute('SELECT * FROM state').fetchone()
        if state and state['source_hash'] != fingerprint:
            self.db.close()
            raise ValueError('场景来源已变化，请开始新一轮反馈；旧记录保持原样。')
        if not state:
            source = self.sources[self.scenario['baseline_source_id']]
            key = digest(normalize(self.scenario['question']))
            self.db.execute('INSERT INTO state VALUES(1,0,?)', (fingerprint,))
            self.db.execute('INSERT INTO chunks VALUES(?,?,?,?,0)', ('BASE-V2', 'BASE-V2', key, source['text']))
            self.db.execute('INSERT INTO chunk_index VALUES(?,?)', ('BASE-V2', ' '.join(tokens(self.scenario['question'] + ' ' + source['text']))))
            self.log('initialize', {'source_id': source['source_id'], 'source_sha256': source['pdf_sha256']})
            self.db.commit()

    def close(self):
        self.db.close()

    def generation(self):
        return self.db.execute('SELECT generation FROM state').fetchone()[0]

    def log(self, action, detail):
        self.db.execute('INSERT INTO events(time,action,detail) VALUES(?,?,?)', (now(), action, json.dumps(detail, ensure_ascii=False)))

    def source_check(self, entries):
        if not isinstance(entries, list) or not 1 <= len(entries) <= 5:
            raise ValueError('至少提交一项可核验的引用依据，最多五项。')
        result = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError('引用依据格式无效。')
            source = self.sources.get(entry.get('source_id'))
            text = entry.get('quote')
            if not source or not isinstance(text, str) or not 20 <= len(text.strip()) <= 8000:
                raise ValueError('请选择登记的来源，并填写足够长的逐字引文。')
            if normalize(text) not in normalize(source['text']):
                raise ValueError('引文不在所选来源正文中，请逐字摘录，不要将译文填作原文。')
            pdf = ROOT / source['pdf_relative']
            if not pdf.exists() or hashlib.sha256(pdf.read_bytes()).hexdigest() != source['pdf_sha256']:
                raise ValueError('引用来源文件已变化或缺失，不能确认入库。')
            result.append({'source_id': source['source_id'], 'quote': text.strip()})
        if len({e['source_id'] for e in result}) != len(result):
            raise ValueError('同一来源请合并为一项引文。')
        return result

    def document(self, document_id):
        row = self.db.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
        if not row:
            raise ValueError('反馈文档不存在。')
        value = dict(row)
        value['payload'] = json.loads(value['payload'])
        value['urls'] = {ext: file_url(self.folder / 'documents' / (document_id + '.' + ext)) for ext in ('md', 'html')}
        return value

    def submit(self, fields):
        if not isinstance(fields, dict):
            raise ValueError('反馈内容格式无效。')
        if fields.get('question') != self.scenario['question']:
            raise ValueError('本流程必须保留原问题原文，不能替换成容易命中的新问题。')
        if fields.get('work_order_id') != self.scenario['work_order_id']:
            raise ValueError('反馈必须关联当前检查工单。')
        for key in ('problem', 'correction'):
            if not isinstance(fields.get(key), str) or not 10 <= len(fields[key].strip()) <= 6000:
                raise ValueError('问题说明和纠正内容须为 10–6000 字。')
        payload = {'question': fields['question'], 'work_order_id': fields['work_order_id'],
                   'problem': fields['problem'].strip(), 'correction': fields['correction'].strip(),
                   'scope': self.scenario['scope'], 'evidence': self.source_check(fields.get('evidence'))}
        base = self.generation()
        input_hash = digest({'payload': payload, 'base': base})
        existing = self.db.execute('SELECT id FROM documents WHERE input_hash=?', (input_hash,)).fetchone()
        if existing:
            return self.document(existing['id'])
        before = self.query(payload['question'])
        payload['before'] = before
        document_id = 'FB-' + datetime.now().strftime('%Y%m%d') + '-' + secrets.token_hex(4).upper()
        created = now()
        sections = [('原问题', payload['question']), ('关联工单', payload['work_order_id']),
                    ('问题说明', payload['problem']), ('纠正后的说明', payload['correction']), ('适用范围', payload['scope']),
                    ('提交时检索结果', before['answer'])]
        md = f'# 知识纠正反馈 · {document_id}\n\n生成时间：{created}\n\n提交基线：KB-FB-{base:04d}\n\n'
        md += '生成时为待确认文档；入库状态以系统发布记录为准。确认按钮用于模拟内容审核，不代表现场专家已审核。\n\n'
        body = f'<h1>知识纠正反馈</h1><p>{document_id} · {html.escape(created)}</p><p>提交基线 KB-FB-{base:04d}；当前入库状态以系统记录为准。本文件为模拟反馈，未修改原手册。</p>'
        for title, text in sections:
            md += f'## {title}\n\n{text}\n\n'
            body += f'<h2>{html.escape(title)}</h2><p>{html.escape(text)}</p>'
        for number, entry in enumerate(payload['evidence'], 1):
            source = self.sources[entry['source_id']]
            href = file_url(ROOT / source['pdf_relative']) + '#page=' + str(source['package_page'])
            label = f"依据 {number}：{source['title']} · 原文物理页 {source['source_page']} / 摘录 PDF 第 {source['package_page']} 页"
            md += f"## {label}\n\n{entry['quote']}\n\n来源 SHA-256：{source['pdf_sha256']}\n\n"
            body += f'<h2>{html.escape(label)}</h2><blockquote>{html.escape(entry["quote"])}</blockquote><p><a href="{href}">打开对应来源 PDF</a></p><p class="hash">SHA-256：{source["pdf_sha256"]}</p>'
        rendered = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + document_id + '</title><style>body{font:15px/1.9 "Microsoft YaHei",sans-serif;max-width:850px;margin:35px auto;padding:0 25px;color:#193b49}h1{font-size:25px}h2{font-size:17px;margin-top:30px}p,blockquote{white-space:pre-wrap;overflow-wrap:anywhere}blockquote{margin:12px 0;padding:15px 20px;background:#f1f6f5;border-left:3px solid #087c80}.hash{font-size:12px;color:#627985}a{color:#087c80}</style>' + body + '</html>'
        folder = self.folder / 'documents'
        atomic_write(folder / (document_id + '.md'), md)
        atomic_write(folder / (document_id + '.html'), rendered)
        md_hash = hashlib.sha256((folder / (document_id + '.md')).read_bytes()).hexdigest()
        html_hash = hashlib.sha256((folder / (document_id + '.html')).read_bytes()).hexdigest()
        binding = digest({'payload': payload, 'base_generation': base, 'md_hash': md_hash, 'html_hash': html_hash})
        with self.db:
            self.db.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                            (document_id, 'DRAFT', base, None, binding, input_hash, json.dumps(payload, ensure_ascii=False), md_hash, html_hash, created, None))
            self.log('submit', {'id': document_id, 'binding': binding, 'base_generation': base})
        return self.document(document_id)

    def verify_files(self, document):
        expected = digest({'payload': document['payload'], 'base_generation': document['base_generation'],
                           'md_hash': document['md_hash'], 'html_hash': document['html_hash']})
        if expected != document['binding']:
            raise ValueError('反馈内容与确认指纹不一致。')
        for ext in ('md', 'html'):
            path = self.folder / 'documents' / (document['id'] + '.' + ext)
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != document[ext + '_hash']:
                raise ValueError('反馈文档文件与提交指纹不一致，请重新提交，不能发布被改动的文档。')

    def publish(self, document_id, binding, reviewed=False):
        if reviewed is not True:
            raise ValueError('请先核对纠正内容和引用依据，再进行模拟确认入库。')
        try:
            self.db.execute('BEGIN IMMEDIATE')
            doc = self.document(document_id)
            if binding != doc['binding']:
                raise ValueError('确认指纹已失效，请重新读取反馈文档。')
            self.verify_files(doc)
            self.source_check(doc['payload']['evidence'])
            if doc['status'] == 'PUBLISHED':
                self.db.rollback()
                return doc
            if doc['status'] != 'DRAFT' or self.generation() != doc['base_generation']:
                raise ValueError('知识版本已变化，请基于当前知识重新提交纠正，避免覆盖较新的反馈。')
            generation = self.generation() + 1
            payload = doc['payload']
            # A newer confirmed correction supersedes earlier feedback for this question.
            self.db.execute("UPDATE documents SET status='SUPERSEDED' WHERE status='PUBLISHED'")
            self.db.execute("UPDATE documents SET status='PUBLISHED',published_generation=?,published_at=? WHERE id=?", (generation, now(), document_id))
            chunk_id = document_id + '-C1'
            self.db.execute('INSERT INTO chunks VALUES(?,?,?,?,?)', (chunk_id, document_id, digest(normalize(payload['question'])), payload['correction'], generation))
            self.db.execute('INSERT INTO chunk_index VALUES(?,?)', (chunk_id, ' '.join(tokens(payload['question'] + ' ' + payload['correction']))))
            self.db.execute('UPDATE state SET generation=?', (generation,))
            self.log('publish', {'id': document_id, 'generation': generation, 'reviewer': 'demo_operator_confirmation', 'binding': binding})
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.document(document_id)

    def query(self, question):
        generation = self.generation()
        terms = tokens(question)
        rows = []
        if terms:
            expression = ' OR '.join('"' + t.replace('"', '""') + '"' for t in terms)
            rows = self.db.execute('''SELECT c.*, bm25(chunk_index) AS rank FROM chunk_index
                JOIN chunks c ON c.id=chunk_index.chunk_id LEFT JOIN documents d ON d.id=c.document_id
                WHERE chunk_index MATCH ? AND c.question_key=?
                AND (c.document_id='BASE-V2' OR d.status='PUBLISHED')
                ORDER BY c.generation DESC, rank LIMIT 5''', (expression, digest(normalize(question)))).fetchall()
        evidence = []
        for row in rows:
            if row['document_id'] == 'BASE-V2':
                source = self.sources[self.scenario['baseline_source_id']]
                self.source_check([{'source_id': source['source_id'], 'quote': source['text']}])
                evidence.append({'id': 'B1', 'document_id': 'BASE-V2', 'chunk_id': row['id'], 'text': row['body'],
                                 'kind': 'demo_revision', 'title': source['title'],
                                 'url': file_url(ROOT / source['pdf_relative']) + '#page=' + str(source['package_page'])})
            else:
                doc = self.document(row['document_id'])
                self.verify_files(doc)
                self.source_check(doc['payload']['evidence'])
                evidence.append({'id': 'F1', 'document_id': row['document_id'], 'chunk_id': row['id'], 'text': row['body'],
                                 'kind': 'confirmed_demo_feedback', 'title': '已模拟确认的知识反馈', 'url': doc['urls']['html'], 'binding': doc['binding']})
        chosen = evidence[0] if evidence else None
        citations = []
        supporting = []
        if chosen:
            citations.append({'id': chosen['id'], 'quote': chosen['text'], 'url': chosen['url']})
            answer = ('反馈文档中的纠正说明（已模拟确认）：\n' if chosen['id'] == 'F1' else '当前演示版本检索到的证据原文：\n') + chosen['text']
            if chosen['id'] == 'F1':
                doc = self.document(chosen['document_id'])
                for i, entry in enumerate(doc['payload']['evidence'], 1):
                    source = self.sources[entry['source_id']]
                    supporting.append({'id': f'S{i}', 'title': source['title'], 'text': entry['quote'], 'kind': source['kind'],
                                       'url': file_url(ROOT / source['pdf_relative']) + '#page=' + str(source['package_page']), 'sha256': source['pdf_sha256']})
        else:
            answer = '当前反馈命名空间没有找到该问题的有效依据。'
        return {'question': question, 'question_sha256': digest(question), 'generation': generation,
                'version': f'KB-FB-{generation:04d}', 'status': 'answered' if chosen else 'insufficient_evidence',
                'answer_mode': 'local_fts5_evidence_excerpt', 'answer': answer, 'evidence': evidence,
                'citations': citations, 'supporting_sources': supporting, 'retrieval': 'SQLite FTS5 词法检索 + 原问题范围过滤 + 最新已确认反馈优先', 'queried_at': now()}

    def recheck(self, document_id):
        doc = self.document(document_id)
        if doc['status'] != 'PUBLISHED':
            raise ValueError('反馈尚未入库或已被替代，不能作为当前纠正结果复查。')
        self.verify_files(doc)
        after = self.query(doc['payload']['question'])
        before = doc['payload']['before']
        cited = {c['id']: c['text'] for c in after['evidence']}
        checks = [
            {'name': '使用完全相同的原问题', 'passed': before['question'] == after['question'] == self.scenario['question']},
            {'name': '知识入库版本已推进', 'passed': after['generation'] > before['generation']},
            {'name': '实际检索命中本次反馈文档', 'passed': any(e['document_id'] == document_id for e in after['evidence'])},
            {'name': '回答引文能逐字回溯到检索证据', 'passed': bool(after['citations']) and all(c['id'] in cited and normalize(c['quote']) in normalize(cited[c['id']]) for c in after['citations'])},
            {'name': '复查结果使用了更新后的说明', 'passed': bool(after['evidence']) and after['answer'] != before['answer'] and after['evidence'][0]['document_id'] == document_id}
        ]
        result = {'document_id': document_id, 'before': before, 'after': after, 'checks': checks,
                  'passed': all(c['passed'] for c in checks), 'time': now(),
                  'limit': '检查验证问题一致、索引生效与引用链路；不自动判定纠正内容在现场是否正确。'}
        with self.db:
            self.db.execute('INSERT INTO rechecks(result) VALUES(?)', (json.dumps(result, ensure_ascii=False),))
            self.log('recheck', {'id': document_id, 'passed': result['passed'], 'generation': after['generation']})
        return result

    def state(self):
        latest = self.db.execute('SELECT id FROM documents ORDER BY rowid DESC LIMIT 1').fetchone()
        check = self.db.execute('SELECT result FROM rechecks ORDER BY id DESC LIMIT 1').fetchone()
        source_views = []
        for source in self.scenario['sources']:
            source_views.append(dict(source, url=file_url(ROOT / source['pdf_relative']) + '#page=' + str(source['package_page'])))
        return {'session_id': self.folder.name, 'scenario': dict(self.scenario, sources=source_views),
                'generation': self.generation(), 'version': f'KB-FB-{self.generation():04d}',
                'current_document': self.document(latest['id']) if latest else None,
                'recheck': json.loads(check['result']) if check else None,
                'current_query': self.query(self.scenario['question']),
                'counts': {'documents': self.db.execute('SELECT COUNT(*) FROM documents').fetchone()[0],
                           'published': self.db.execute("SELECT COUNT(*) FROM documents WHERE status='PUBLISHED'").fetchone()[0],
                           'indexed_chunks': self.db.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]},
                'events': [dict(row, detail=json.loads(row['detail'])) for row in self.db.execute('SELECT * FROM events ORDER BY sequence')]}


class FeedbackService:
    def __init__(self, output=OUTPUT):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        pointer = self.output / 'current_session.json'
        self.session = read(pointer)['session'] if pointer.exists() else None
        if not self.session or not re.fullmatch(r'session_[a-f0-9]{16}', self.session) or not (self.output / 'sessions' / self.session / 'knowledge.sqlite').exists():
            self.new_session()

    def new_session(self):
        self.session = 'session_' + secrets.token_hex(8)
        store = self.store()
        store.close()
        atomic_write(self.output / 'current_session.json', json.dumps({'session': self.session}))

    def store(self):
        return FeedbackStore(self.output / 'sessions' / self.session)

    def handle(self, action='state', payload=None):
        payload = payload or {}
        if action == 'new_session':
            self.new_session()
        store = self.store()
        try:
            if action == 'submit':
                store.submit(payload.get('fields'))
            elif action == 'publish':
                store.publish(payload.get('document_id'), payload.get('binding'), payload.get('reviewed'))
            elif action == 'recheck':
                store.recheck(payload.get('document_id'))
            elif action not in ('state', 'new_session'):
                raise ValueError('未知知识反馈操作。')
            return store.state()
        finally:
            store.close()


def export_example():
    # A separate, additive example database never advances the user's live session.
    folder = ROOT / 'outputs/knowledge_feedback_examples' / ('example_' + secrets.token_hex(6))
    store = FeedbackStore(folder)
    try:
        s = store.scenario
        before = store.state()
        fields = {'question': s['question'], 'work_order_id': s['work_order_id'], 'problem': s['default_problem'],
                  'correction': s['default_correction'], 'evidence': [{'source_id': e['source_id'], 'quote': e['text']} for e in s['sources']]}
        doc = store.submit(fields)
        draft = store.state()
        store.publish(doc['id'], doc['binding'], True)
        published = store.state()
        store.recheck(doc['id'])
        complete = store.state()
        packet = {'generated_at': now(), 'mode': 'saved_actual_feedback_workflow',
                  'stages': [before, draft, published, complete]}
        text = json.dumps(packet, ensure_ascii=False, indent=2)
        atomic_write(folder / 'example.json', text + '\n')
        atomic_write(ASSETS / 'feedback-example.js', '// Actual persisted submission, publication and original-question recheck.\n' +
                     'globalThis.KNOWLEDGE_FEEDBACK_EXAMPLE = ' + text + ';\n')
        return packet
    finally:
        store.close()


def main():
    raise SystemExit('此模块保留旧版独立反馈的历史兼容代码。当前统一 RAG 请启动“启动知识库展示.cmd”，或运行 python -m knowledge_feedback_demo.server --allow-api-call --open。')


if __name__ == '__main__':
    main()
