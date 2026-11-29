"""User edits and feedback share the original multimodal RAG database and pipeline."""
from __future__ import annotations

import base64
from copy import deepcopy
import html
import io
import json
import re
import secrets
from pathlib import Path
from urllib.parse import quote

from PIL import Image
import pypdfium2 as pdfium

from .core import Store, align, digest, norm, now, parse_pdf, read, write, source_valid
from .semantic import Embedder, expanded
from .visual import MultimodalStore, VisualEmbedder
from .qwen_answer import generate

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / 'outputs/dynamic_kb_presentation_20261104'
SCENARIO = ROOT / 'datasets/knowledge_feedback_v1/scenario.json'


def url(path, anchor=''):
    return '/' + quote(Path(path).resolve().relative_to(ROOT).as_posix(), safe='/') + anchor


class UnifiedStore(MultimodalStore):
    def query(self, question, top_k=5, mode='hybrid', feedback_weight=0.2):
        result = super().query(question, max(50, top_k), mode)
        version = self.version(result['version'])
        nodes = {n['node_id']: n for n in version['nodes']}
        revoked_sources={r[0] for r in self.db.execute('SELECT node_id FROM revokes')}
        eligible = []
        for e in result['evidence']:
            n = nodes[e['node_id']]
            if n.get('source_file_hash') and digest(Path(n['source_file']).read_bytes()) != n['source_file_hash']:
                raise ValueError('当前证据来源文件已变化，请重新提交修订。')
            feedback = n.get('source_type') == 'user_feedback'
            applicable=False
            if feedback:
                # Changed source objects invalidate their old dependent feedback.
                if any(r['node_id'] not in nodes or nodes[r['node_id']]['content_hash'] != r['content_hash'] for r in n.get('source_references', [])):
                    continue
                if any(r['node_id'] in revoked_sources for r in n.get('source_references',[])):continue
                if float(e.get('cosine_similarity') or 0) < 0.25 and mode != 'lexical':
                    continue
                from .hierarchical import feedback_gate
                scope_eligible,applicable,reason=feedback_gate(n.get('feedback_scope',{}),question,'wire_rope',True,result['version'])
                if not scope_eligible:continue
                e['feedback_scope_note']=reason
            relevance = max(0, min(1, float(e.get('cosine_similarity') or 0)))
            e['feedback_applied'] = applicable
            e['ranking_score'] = relevance * (1 + feedback_weight if applicable else 1)
            eligible.append(e)
        if mode != 'lexical':
            eligible.sort(key=lambda e: (-e['ranking_score'], e['node_id']))
        result['evidence'] = eligible[:top_k]
        result['status'] = 'EVIDENCE_FOUND' if result['evidence'] else 'INSUFFICIENT_EVIDENCE'
        result['feedback_weight'] = feedback_weight
        return result


class Workbench:
    def __init__(self, output=DEFAULT_OUTPUT, allow=False, session=None, embedder=None, visual_embedder=None, generator=None):
        self.output = Path(output).resolve()
        self.allow = allow
        self.fixed_session = Path(session).resolve() if session else None
        self.embedder = embedder
        self.visual_embedder = visual_embedder
        self.generator = generator or generate
        self.scenario = read(SCENARIO)
        if not self.fixed_session and not (self.output / 'current_session.json').exists():
            from .presentation_server import Demo
            Demo(self.output, allow)

    def session(self):
        path = self.fixed_session or Path(read(self.output / 'current_session.json')['session']).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError('RAG 会话必须位于当前工程目录内。')
        return path

    def store(self):
        cache = self.output / 'model_cache'
        db = UnifiedStore(self.session() / 'knowledge.sqlite', self.embedder or Embedder(cache / 'embedding_calls', self.allow),
                          self.visual_embedder or VisualEmbedder(cache / 'visual_calls', self.allow))
        db.db.executescript('''
        CREATE TABLE IF NOT EXISTS workbench_drafts(id TEXT PRIMARY KEY,kind TEXT,document_id TEXT,revision INTEGER,
          base_version TEXT,base_generation INTEGER,version TEXT,state TEXT,binding TEXT,payload TEXT,created TEXT,error TEXT);
        CREATE TABLE IF NOT EXISTS workbench_feedback(document_id TEXT PRIMARY KEY,question_key TEXT UNIQUE,revision INTEGER);
        CREATE TABLE IF NOT EXISTS workbench_queries(id INTEGER PRIMARY KEY AUTOINCREMENT,question TEXT,version TEXT,result TEXT);
        CREATE TABLE IF NOT EXISTS workbench_events(id INTEGER PRIMARY KEY AUTOINCREMENT,time TEXT,action TEXT,detail TEXT);
        CREATE TABLE IF NOT EXISTS workbench_preferences(key TEXT PRIMARY KEY,value TEXT);
        ''')
        db.db.commit()
        return db

    def event(self, db, action, detail):
        db.db.execute('INSERT INTO workbench_events(time,action,detail) VALUES(?,?,?)', (now(), action, json.dumps(detail, ensure_ascii=False)))
        db.db.commit()

    def selected(self, db):
        row = db.db.execute("SELECT value FROM workbench_preferences WHERE key='feedback_draft'").fetchone()
        return row['value'] if row else None

    def select(self, db, value):
        db.db.execute("INSERT OR REPLACE INTO workbench_preferences VALUES('feedback_draft',?)", (value or '',))
        db.db.commit()

    def draft(self, db, draft_id):
        row = db.db.execute('SELECT * FROM workbench_drafts WHERE id=?', (draft_id,)).fetchone()
        if not row:
            raise ValueError('待确认修订不存在。')
        result = dict(row)
        result['payload'] = json.loads(result['payload'])
        result['urls'] = {ext: url(result['payload']['files'][ext]['path']) for ext in ('md', 'html')}
        return result

    def verify(self, draft):
        immutable = {k: v for k, v in draft['payload'].items() if k != 'recheck'}
        expected = digest({'payload': immutable, 'base': {'singleton': 1, 'version': draft['base_version'], 'generation': draft['base_generation']}})
        if expected != draft['binding']:
            raise ValueError('草稿内容与确认指纹不一致。')
        for file in draft['payload']['files'].values():
            path = Path(file['path'])
            if not path.is_relative_to(ROOT) or not path.exists() or digest(path.read_bytes()) != file['hash']:
                raise ValueError('修订文件与提交指纹不一致，请重新提交。')

    def source_entries(self, db, question):
        sources = deepcopy(self.scenario['sources'])
        for s in sources:
            s['url'] = url(ROOT / s['pdf_relative'], '#page=' + str(s['package_page']))
        row = db.db.execute('SELECT result FROM workbench_queries WHERE question=? AND version=? ORDER BY id DESC LIMIT 1', (question, db.state()['version'])).fetchone()
        if row:
            for e in json.loads(row['result'])['evidence']:
                if e['source_type'] == 'user_feedback':continue
                sources.append({'source_id':'node:'+e['node_id'], 'title':'当前 RAG 命中对象 '+e['node_id'], 'text':e['text'],
                    'source_page':e['source_pdf_page'], 'package_page':e['package_pdf_page'], 'url':e['url'],
                    'pdf_sha256':digest(Path(e.get('source_file') or e['pdf']).read_bytes())})
        return sources

    def validate_evidence(self, entries):
        sources = {s['source_id']: s for s in self.scenario['sources']}
        if not isinstance(entries, list) or not 1 <= len(entries) <= 5:
            raise ValueError('请至少提供一项登记来源的逐字引文。')
        for entry in entries:
            source = sources.get(entry.get('source_id')) if isinstance(entry, dict) else None
            quote_text = entry.get('quote') if isinstance(entry, dict) else None
            if isinstance(entry,dict) and str(entry.get('source_id','')).startswith('node:'):
                db=self.store()
                try:
                    version=db.version(db.state()['version'])
                    node=next((n for n in version['nodes'] if n['node_id']==entry['source_id'][5:] and n['source_type']!='user_feedback'),None)
                    if not node or not isinstance(quote_text,str) or len(quote_text.strip())<20 or norm(quote_text) not in norm(expanded(node,version['nodes'])[0]):
                        raise ValueError('引用不在当前有效 RAG 对象中。')
                finally:db.close()
                continue
            if not source or not isinstance(quote_text, str) or len(quote_text.strip()) < 20 or norm(quote_text) not in norm(source['text']):
                raise ValueError('引用依据不在登记来源正文中。')
            if digest((ROOT / source['pdf_relative']).read_bytes()) != source['pdf_sha256']:
                raise ValueError('登记来源 PDF 已变化，请重新核对。')
        return deepcopy(entries)

    def snapshot(self, db, question):
        if not isinstance(question, str) or not 2 <= len(question.strip()) <= 2000:
            raise ValueError('请输入 2–2000 字的问题。')
        snapshot = db.query(question, 20, 'hybrid')
        page = re.search(r'第\s*(\d+)\s*页', question)
        if page:
            number = int(page[1])
            snapshot['evidence'] = [e for e in snapshot['evidence'] if e['source_pdf_page'] == number or e.get('related_source_page') == number]
            snapshot['source_filter'] = {'source_pdf_page': number}
        snapshot['evidence'] = snapshot['evidence'][:6]
        snapshot['status'] = 'EVIDENCE_FOUND' if snapshot['evidence'] else 'INSUFFICIENT_EVIDENCE'
        return snapshot

    def answer_view(self, packet):
        snapshot, answer = packet['snapshot'], packet['qwen']
        evidence = []
        for i, e in enumerate(snapshot['evidence'], 1):
            path = e.get('source_file') or e['pdf']
            anchor = e.get('source_anchor') or ('#page=' + str(e['package_pdf_page']) if str(path).lower().endswith('.pdf') else '')
            evidence.append(dict(e, id=f'E{i}', text=e['excerpt'], url=url(path, anchor),
                                 document_id=e.get('source_document_id', 'manual'),
                                 image_url=url(e['image']) if e.get('image') else None))
        citations = []
        by_id = {e['id']: e for e in evidence}
        for c in answer['raw_answer']['citations']:
            citations.append(dict(c, url=by_id[c['id']]['url']))
        return {'question': snapshot['query'], 'question_sha256': digest(snapshot['query']), 'generation': snapshot['generation'],
                'version': snapshot['version'], 'status': answer['raw_answer']['status'], 'answer_mode': 'qwen_api_raw_no_fallback',
                'answer': answer['raw_answer']['answer'], 'citations': citations, 'evidence': evidence,
                'request_id': answer['request_id'], 'cache_hit': answer['cache_hit'], 'model': answer['model_returned'],
                'retrieval': '原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权',
                'supporting_sources': [], 'queried_at': now()}

    def ask(self, question):
        db = self.store()
        try:
            snapshot = self.snapshot(db, question)
            answer = self.generator(snapshot, self.output / 'model_cache/qwen_calls', self.allow)
            if answer['validation_errors']:
                raise ValueError('模型回答未通过逐字引用检查，未替换为人工答案。')
            current = self.snapshot(db, question)
            if current['version'] != snapshot['version'] or current['generation'] != snapshot['generation'] or digest(current['evidence']) != digest(snapshot['evidence']):
                raise ValueError('回答生成期间资料版本已更新，请重新查询。')
            result = self.answer_view({'snapshot': snapshot, 'qwen': answer})
            db.db.execute('INSERT INTO workbench_queries(question,version,result) VALUES(?,?,?)', (question, snapshot['version'], json.dumps(result, ensure_ascii=False)))
            self.event(db, 'query', {'question': question, 'version': snapshot['version'], 'request_id': answer['request_id']})
            return result
        finally:
            db.close()

    def manifest(self, db, version_id, pdf=None):
        base = db.version(db.state()['version'])
        pdf = str(pdf or base['pdf'])
        original = read(ROOT / 'datasets/dynamic_kb_demo_materials_v1/V1/document_manifest.json')
        return dict(original, version_id=version_id, doc_id=base['doc_id'], sha256=digest(Path(pdf).read_bytes())), pdf

    def write_sources(self, folder, title, body, metadata, image=None):
        md = '# ' + title + '\n\n' + body + '\n\n## 修订信息\n\n' + json.dumps(metadata, ensure_ascii=False, indent=2)
        rendered = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + html.escape(title) + '</title><style>body{max-width:900px;margin:35px auto;padding:0 24px;font:16px/1.9 "Microsoft YaHei",sans-serif;color:#193b49}pre{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%}h1{font-size:26px}</style><h1>' + html.escape(title) + '</h1><p>用户确认的演示修订或补充反馈；原始 PDF 保留。</p><pre>' + html.escape(body) + '</pre>'
        if image:
            rendered += '<img src="' + url(image) + '" alt="替换后的图片">'
        for entry in metadata.get('source_links',[]):
            rendered+='<p><a href="'+html.escape(entry['url'],quote=True)+'">'+html.escape(entry['title'])+'</a></p>'
        rendered += '<h2>修订信息</h2><pre>' + html.escape(json.dumps(metadata, ensure_ascii=False, indent=2)) + '</pre></html>'
        files = {}
        for ext, content in [('md', md), ('html', rendered)]:
            path = folder / ('source.' + ext)
            path.write_text(content, encoding='utf-8')
            files[ext] = {'path': str(path), 'hash': digest(path.read_bytes())}
        return files

    def stage(self, kind, fields):
        if kind == 'feedback':
            question = fields.get('question')
            if fields.get('device','wire_rope') not in ('wire_rope','crane','lifting','all'):
                raise ValueError('请选择有效的反馈设备范围。')
            target_revision=fields.get('target_revision','')
            if target_revision and (not isinstance(target_revision,str) or len(target_revision)>80):
                raise ValueError('反馈适用版本格式不正确。')
            if not isinstance(fields.get('correction'), str) or not 10 <= len(fields['correction'].strip()) <= 6000:
                raise ValueError('纠正内容须为 10–6000 字。')
            if not isinstance(fields.get('problem'), str) or len(fields['problem'].strip()) < 10:
                raise ValueError('请具体说明发现的问题。')
            self.validate_evidence(fields.get('evidence'))
            before = self.ask(question)
        else:
            before = None
        db = self.store()
        try:
            active = db.state()
            if fields.get('base_version') and fields['base_version'] != active['version']:
                raise ValueError('编辑基线已变化，请刷新后再提交。')
            if before and before['version'] != active['version']:
                raise ValueError('提交前版本已变化，请重试。')
            base = db.version(active['version'])
            nodes = deepcopy(base['nodes'])
            draft_id = 'D-' + secrets.token_hex(8)
            version_id = 'R-' + secrets.token_hex(6)
            folder = self.session() / 'workbench' / draft_id
            folder.mkdir(parents=True)
            document_id = base['doc_id']
            revision = active['generation'] + 1
            payload = dict(fields, before=before, files={}, nodes=nodes)
            pdf = base['pdf']
            if kind == 'feedback':
                known = db.db.execute('SELECT * FROM workbench_feedback WHERE question_key=?', (digest(norm(question)),)).fetchone()
                document_id = known['document_id'] if known else 'FB-' + secrets.token_hex(6).upper()
                revision = known['revision'] + 1 if known else 1
                payload.update(document_id=document_id, document_revision=revision)
                metadata = {'document_id': document_id, 'revision': revision, 'base_version': active['version'], 'before_answer': before['answer'],
                            'question': question, 'problem': fields['problem'], 'evidence': fields['evidence'],
                            'device':fields.get('device','wire_rope'),'target_revision':target_revision}
                registered={s['source_id']:s for s in self.source_entries(db,question)}
                metadata['source_links']=[{'title':registered[e['source_id']]['title'],'url':registered[e['source_id']]['url']} for e in fields['evidence'] if e['source_id'] in registered]
                body = '原问题：' + question + '\n\n提交时原回答：' + before['answer'] + '\n\n问题说明：' + fields['problem'] + '\n\n纠正说明：' + fields['correction']
                for e in fields['evidence']:
                    body += '\n\n依据 ' + e['source_id'] + '：\n' + e['quote']
                files = self.write_sources(folder, '知识反馈 ' + document_id + ' / 修订 ' + str(revision), body, metadata)
                ref_ids={e['source_id'][5:] for e in fields['evidence'] if e['source_id'].startswith('node:')}
                if not ref_ids:ref_ids={'p131-text-y296-x72'}
                refs = [n for n in nodes if n['node_id'] in ref_ids and n['source_type']!='user_feedback']
                related_page = refs[0]['source_page'] if refs else None
                node = dict(node_id='feedback:' + document_id, kind='text', text='原问题：' + question + '\n纠正说明：' + fields['correction'],
                            source_page=1, package_page=1, source_printed_page='反馈文档', chapter='feedback-' + document_id,
                            bbox=[0, 0, 500, 500], source_type='user_feedback', document_id=document_id, document_revision=revision,
                            source_file=files['html']['path'], source_file_hash=files['html']['hash'],
                            feedback_scope={'question': question, 'work_order_id': fields.get('work_order_id'), 'source_version': active['version'],
                                            'device':fields.get('device','wire_rope'),'target_revision':target_revision},
                            source_references=[{'node_id': n['node_id'], 'content_hash': n['content_hash']} for n in refs], related_source_page=related_page)
                node['content_hash'] = digest({'kind': node['kind'], 'text': node['text'], 'image_hash': None})
                nodes = [n for n in nodes if n.get('document_id') != document_id] + [node]
            elif kind in ('text', 'table', 'image'):
                node = next((n for n in nodes if n['node_id'] == fields.get('node_id')), None)
                if not node or node.get('source_type') == 'user_feedback':
                    raise ValueError('请选择当前手册中的可编辑对象。')
                if kind == 'image' and node['kind'] != 'image' or kind == 'table' and node['kind'] != 'table' or kind == 'text' and node['kind'] not in ('text', 'caption'):
                    raise ValueError('编辑方式与对象类型不一致。')
                image_path = None
                if kind == 'image':
                    raw = self.decode(fields.get('data_base64'), 10*1024*1024)
                    with Image.open(io.BytesIO(raw)) as im:
                        if im.format not in ('PNG', 'JPEG', 'WEBP') or im.width*im.height > 24000000:
                            raise ValueError('请选择不超过 2400 万像素的 PNG/JPEG/WEBP。')
                        im = im.convert('RGB')
                        image_path = folder / 'replacement.png'
                        im.save(image_path)
                        node['image_hash'] = digest(im.tobytes() + str(im.size).encode())
                    node.update(image_path=str(image_path), media_origin_source_page=None)
                    if isinstance(fields.get('caption'), str) and fields['caption'].strip():
                        node['text'] = fields['caption'].strip()
                        cap = next((n for n in nodes if n['node_id'] == node.get('caption_node')), None)
                        if cap:
                            cap['text'] = node['text']
                            cap['content_hash'] = digest({'kind': cap['kind'], 'text': cap['text'], 'image_hash': None})
                elif kind == 'table':
                    cells = fields.get('cells')
                    if not isinstance(cells, list) or not 1 <= len(cells) <= 100 or any(not isinstance(row, list) or not 1 <= len(row) <= 30 for row in cells):
                        raise ValueError('表格应为 1–100 行、每行 1–30 列。')
                    node['cells'] = [[str(value)[:2000] for value in row] for row in cells]
                    node['text'] = '\n'.join(' | '.join(row) for row in node['cells'])
                else:
                    text = fields.get('text')
                    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 12000:
                        raise ValueError('正文须为 1–12000 字。')
                    node['text'] = text.strip()
                node['content_hash'] = digest({'kind': node['kind'], 'text': node['text'], 'image_hash': node.get('image_hash')})
                metadata = {'node_id': node['node_id'], 'base_version': active['version'], 'original_source_page': node['source_page'], 'kind': kind}
                files = self.write_sources(folder, '资料编辑修订', node['text'], metadata, image_path)
                node.update(source_file=files['html']['path'], source_file_hash=files['html']['hash'], source_type='user_revision',
                            document_id=document_id, document_revision=revision)
                if image_path:
                    files['image'] = {'path': str(image_path), 'hash': digest(image_path.read_bytes())}
                    cap = next((n for n in nodes if n['node_id'] == node.get('caption_node')), None)
                    if cap:
                        cap.update(source_file=files['html']['path'], source_file_hash=files['html']['hash'], source_type='user_revision', document_revision=revision, document_id=document_id)
            elif kind == 'pdf':
                raw = self.decode(fields.get('data_base64'), 12*1024*1024)
                if not raw.startswith(b'%PDF-'):
                    raise ValueError('上传内容不是 PDF。')
                pdf = folder / 'uploaded_revision.pdf'
                pdf.write_bytes(raw)
                original_manifest = read(ROOT / 'datasets/dynamic_kb_demo_materials_v1/V1/document_manifest.json')
                with pdfium.PdfDocument(pdf) as document:
                    if len(document) != original_manifest['pages']:
                        raise ValueError('当前修订上传要求与示例 PDF 页数一致；页数变化需先补充页码映射。')
                pdf_manifest = dict(original_manifest, version_id=version_id, sha256=digest(raw), doc_id=base['doc_id'])
                parsed = parse_pdf(pdf, pdf_manifest, self.session() / 'assets')
                manual_nodes = [n for n in nodes if n['source_type'] != 'user_feedback']
                nodes = align(manual_nodes, parsed) + [n for n in nodes if n['source_type'] == 'user_feedback']
                for n in nodes:
                    if n['source_type']=='user_feedback':continue
                    n.update(source_type='demo_revision' if 'DEMO' in n['text'] else 'user_revision',
                        source_file=str(pdf),source_file_hash=digest(raw),document_id=document_id,document_revision=revision)
                files = self.write_sources(folder, '上传 PDF 修订', '上传文件：' + str(fields.get('filename', 'revision.pdf')), {'base_version': active['version'], 'pdf_sha256': digest(raw)})
                files['pdf'] = {'path': str(pdf), 'hash': digest(raw)}
            else:
                raise ValueError('未知编辑类型。')
            payload.update(files=files, nodes=nodes, pdf=str(pdf))
            binding = digest({'payload': payload, 'base': active})
            db.db.execute('INSERT INTO workbench_drafts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (draft_id, kind, document_id, revision,
                active['version'], active['generation'], version_id, 'INDEXING', binding, json.dumps(payload, ensure_ascii=False), now(), ''))
            self.event(db, 'submit_' + kind, {'id': draft_id, 'base_version': active['version']})
            if kind == 'feedback':
                self.select(db, draft_id)
            return self.finish(db, draft_id)
        finally:
            db.close()

    @staticmethod
    def decode(value, limit):
        if not isinstance(value, str):
            raise ValueError('请先选择待上传文件。')
        try:
            raw = base64.b64decode(value, validate=True)
        except Exception:
            raise ValueError('上传文件编码无效。') from None
        if not raw or len(raw) > limit:
            raise ValueError('文件为空或超过上传大小限制。')
        return raw

    def finish(self, db, draft_id):
        draft = self.draft(db, draft_id)
        self.verify(draft)
        if db.state()['version'] != draft['base_version']:
            raise ValueError('有效版本已改变，请重新提交修订。')
        try:
            exists = db.db.execute('SELECT 1 FROM versions WHERE id=?', (draft['version'],)).fetchone()
            if not exists:
                manifest, pdf = self.manifest(db, draft['version'], draft['payload']['pdf'])
                db.stage_nodes(draft['payload']['nodes'], manifest, pdf, draft['base_version'])
            else:
                version = db.version(draft['version'])
                if version['state'] == 'PROCESSING_SEMANTIC':
                    db.finish_semantic(version['id'])
                version = db.version(draft['version'])
                if version['state'] == 'REVIEW_REQUIRED' and not version['stats'].get('visual_config'):
                    db.start_visual(version['id'])
                elif version['state'] == 'PROCESSING_VISUAL':
                    db.finish_visual(version['id'])
            version = db.version(draft['version'])
            if version['state'] != 'REVIEW_REQUIRED':
                raise ValueError('修订索引尚未准备完成。')
            db.db.execute("UPDATE workbench_drafts SET state='DRAFT',error='' WHERE id=?", (draft_id,))
            db.db.commit()
        except Exception as error:
            db.db.rollback()
            db.db.execute("UPDATE workbench_drafts SET state='FAILED',error=? WHERE id=?", (str(error), draft_id))
            db.db.commit()
            raise
        return self.draft_view(db, draft_id)

    def draft_view(self, db, draft_id):
        d = self.draft(db, draft_id)
        version = db.version(d['version']) if db.db.execute('SELECT 1 FROM versions WHERE id=?', (d['version'],)).fetchone() else None
        stats = version['stats'] if version else {}
        previous = {n['node_id']: n for n in db.version(d['base_version'])['nodes']}
        current = {n['node_id']: n for n in d['payload']['nodes']}
        diffs = []
        for c in stats.get('changes', []):
            if c['change'] == 'unchanged':continue
            old, new = previous.get(c['node_id']), current.get(c['node_id'])
            diffs.append(dict(c, before=old['text'] if old else '', after=new['text'] if new else '',
                before_image=url(old['image_path']) if old and old.get('image_path') else None,
                after_image=url(new['image_path']) if new and new.get('image_path') else None))
        return {'id': d['id'], 'kind': d['kind'], 'state': d['state'], 'binding': d['binding'], 'version': d['version'],
                'base_version': d['base_version'], 'document_id': d['document_id'], 'revision': d['revision'], 'urls': d['urls'],
                'created_at': d['created'], 'error': d['error'],
                'changes': [c for c in stats.get('changes', []) if c['change'] != 'unchanged'], 'diffs':diffs,
                'reuse': {'text_new': len(stats.get('embedding_created', [])), 'text_reused': len(stats.get('embedding_reused', [])),
                         'image_new': len(stats.get('image_embedding_created', [])), 'image_reused': len(stats.get('image_embedding_reused', []))}}

    def publish(self, draft_id, binding, reviewed):
        if reviewed is not True:
            raise ValueError('请先核对差异与来源，再确认发布。')
        db = self.store()
        try:
            d = self.draft(db, draft_id)
            if binding != d['binding']:
                raise ValueError('确认指纹不匹配。')
            self.verify(d)
            if d['state'] == 'PUBLISHED':
                return self.draft_view(db, draft_id)
            active = db.state()
            if active['version'] != d['base_version'] or active['generation'] != d['base_generation']:
                raise ValueError('该草稿的基线已过期，请基于新版本重新提交。')
            v = db.version(d['version'])
            if v['state'] == 'REVIEW_REQUIRED':
                db.approve(v['id'], v['manifest_hash'], 'workbench_user_confirmation')
            # Keep the original publication transaction as the sole active-version switch.
            def confirmed(generation):
                db.db.execute("UPDATE workbench_drafts SET state='PUBLISHED' WHERE id=?", (draft_id,))
                if d['kind'] == 'feedback':
                    db.db.execute('INSERT OR REPLACE INTO workbench_feedback VALUES(?,?,?)', (d['document_id'], digest(norm(d['payload']['question'])), d['revision']))
                db.db.execute('INSERT INTO workbench_events(time,action,detail) VALUES(?,?,?)', (now(), 'publish_' + d['kind'], json.dumps({'id': draft_id, 'version': v['id'], 'generation': generation}, ensure_ascii=False)))
            db.publish(v['id'], d['base_version'], v['manifest_hash'], confirmed)
            return self.draft_view(db, draft_id)
        finally:
            db.close()

    def state(self):
        db = self.store()
        try:
            active = db.state()
            version = db.version(active['version'])
            nodes = []
            for n in version['nodes']:
                if n['source_type'] == 'user_feedback':
                    continue
                path = n.get('source_file') or version['pdf']
                nodes.append({'id': n['node_id'], 'kind': n['kind'], 'page': n['source_page'], 'text': n['text'], 'cells': n.get('cells'),
                              'source_type': n['source_type'], 'source_url': url(path, '#page=' + str(n['package_page']) if str(path).endswith('.pdf') else ''),
                              'image_url': url(n['image_path']) if n.get('image_path') else None})
            drafts = [self.draft_view(db, row['id']) for row in db.db.execute('SELECT id FROM workbench_drafts ORDER BY rowid DESC LIMIT 20')]
            query = db.db.execute('SELECT result FROM workbench_queries ORDER BY id DESC LIMIT 1').fetchone()
            return {'active': active, 'database': str((self.session() / 'knowledge.sqlite').relative_to(ROOT)),
                    'nodes': nodes, 'drafts': drafts, 'last_query': json.loads(query['result']) if query else None,
                    'feedback_documents': [dict(r) for r in db.db.execute('SELECT * FROM workbench_feedback')],
                    'text_vectors': version['stats'].get('text_vectors'), 'image_vectors': version['stats'].get('image_vectors'),
                    'api_allowed': self.allow, 'default_question': self.scenario['question']}
        finally:
            db.close()

    def feedback_state(self,question_override=None):
        db = self.store()
        try:
            selected = self.selected(db)
            d = self.draft(db, selected) if selected else None
            if question_override and (not d or d['payload']['question']!=question_override):d=None
            question = question_override or (d['payload']['question'] if d else self.scenario['question'])
            recheck = d['payload'].get('recheck') if d else None
            active_nodes=db.version(db.state()['version'])['nodes']
            by_node={n['node_id']:n for n in active_nodes}
            valid_feedback={n['document_id'] for n in active_nodes if n['source_type']=='user_feedback' and source_valid(n,by_node)}
            current = None
            if d:
                current = {'id': d['id'], 'status': d['state'], 'binding': d['binding'], 'created_at': d['created'],
                           'published_generation': db.state()['generation'] if d['state'] == 'PUBLISHED' else None,
                           'document_id': d['document_id'], 'revision': d['revision'], 'version': d['version'], 'urls': d['urls'],
                           'error': d['error'],
                           'applicable': d['document_id'] in valid_feedback,
                           'payload': {k: v for k, v in d['payload'].items() if k not in ('nodes', 'files')},
                           'reuse': self.draft_view(db, d['id'])['reuse']}
            return {'session_id': self.session().name, 'unified': True,
                    'scenario': dict(self.scenario, question=question, sources=self.source_entries(db, question),
                        default_problem=self.scenario['default_problem'] if question==self.scenario['question'] else '',
                        default_correction=self.scenario['default_correction'] if question==self.scenario['question'] else ''),
                    'generation': db.state()['generation'], 'version': db.state()['version'], 'current_document': current,
                    'recheck': recheck, 'current_query': None,
                    'counts': {'published': len(valid_feedback), 'indexed_chunks': len(active_nodes)},
                    'events': [dict(r, detail=json.loads(r['detail'])) for r in db.db.execute('SELECT * FROM workbench_events ORDER BY id')]}
        finally:
            db.close()

    def feedback_action(self, action, payload):
        if action == 'submit':
            self.stage('feedback', payload.get('fields', {}))
        elif action == 'publish':
            self.publish(payload.get('document_id'), payload.get('binding'), payload.get('reviewed'))
        elif action == 'retry':
            db = self.store()
            try:
                self.finish(db, payload.get('document_id'))
            finally:
                db.close()
        elif action == 'recheck':
            db = self.store()
            try:
                d = self.draft(db, payload.get('document_id'))
                if d['state'] != 'PUBLISHED':
                    raise ValueError('请先将反馈确认发布到统一 RAG。')
            finally:
                db.close()
            after = self.ask(d['payload']['question'])
            before = d['payload']['before']
            supporting=[]
            for number,entry in enumerate(d['payload']['evidence'],1):
                if entry['source_id'].startswith('node:'):
                    n=next(n for n in d['payload']['nodes'] if n['node_id']==entry['source_id'][5:])
                    path=n.get('source_file') or d['payload']['pdf']
                    href=url(path,'#page='+str(n['package_page']) if str(path).endswith('.pdf') else '')
                    title='提交时的原 RAG 对象 '+n['node_id'];kind=n['source_type']
                else:
                    s=next(s for s in self.scenario['sources'] if s['source_id']==entry['source_id'])
                    path=str(ROOT/s['pdf_relative']);href=url(path,'#page='+str(s['package_page']));title=s['title'];kind=s['kind']
                supporting.append({'id':'S'+str(number),'title':title,'kind':kind,'text':entry['quote'],'url':href,'sha256':digest(Path(path).read_bytes())})
            after['supporting_sources']=supporting
            feedback_evidence = [e for e in after['evidence'] if e.get('source_document_id') == d['document_id']]
            feedback_ids = {e['id'] for e in feedback_evidence}
            checks = [{'name': '使用完全相同的原问题', 'passed': before['question'] == after['question']},
                      {'name': '原 RAG 有效版本已推进', 'passed': after['generation'] > before['generation']},
                      {'name': '同一索引实际命中反馈文档', 'passed': bool(feedback_evidence)},
                      {'name': '千问回答通过逐字引用校验', 'passed': True},
                      {'name': '千问实际引用了本次反馈', 'passed': bool(feedback_ids & {c['id'] for c in after['citations']})}]
            result = {'document_id': d['id'], 'before': before, 'after': after, 'checks': checks,
                      'passed': all(c['passed'] for c in checks), 'time': now()}
            db = self.store()
            try:
                fresh = self.draft(db, d['id'])
                # Recheck results are audit data, not a mutation of the approved input.
                payload_data = fresh['payload']
                payload_data['recheck'] = result
                db.db.execute('UPDATE workbench_drafts SET payload=? WHERE id=?', (json.dumps(payload_data, ensure_ascii=False), d['id']))
                self.event(db, 'recheck', {'id': d['id'], 'passed': result['passed'], 'request_id': after['request_id']})
            finally:
                db.close()
        elif action == 'new_session':
            db = self.store()
            try:
                self.select(db, '')
            finally:
                db.close()
        elif action != 'state':
            raise ValueError('未知反馈操作。')
        return self.feedback_state()
