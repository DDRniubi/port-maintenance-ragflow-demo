"""Parse downloaded public PDFs into auditable local retrieval objects. No model calls."""
from pathlib import Path
import re
import pdfplumber
from .core import digest, now, write

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'datasets/hierarchical_retrieval_v1'
SOURCES = [
    dict(id='OSHA-1917-45', file='osha_1917_45_2025.pdf', title='OSHA 1917.45 — 港口起重机与吊杆',
         publisher='美国 OSHA / GovInfo', edition='2025', device='crane', category='regulation', jurisdiction='US', section='1917.45',
         topics='起重机 吊杆 钢丝绳 检查 月检 记录 载荷 crane derrick wire rope inspection monthly records rated load',
         url='https://www.govinfo.gov/content/pkg/CFR-2025-title29-vol7/pdf/CFR-2025-title29-vol7-sec1917-45.pdf'),
    dict(id='OSHA-1917-50', file='osha_1917_50_2025.pdf', title='OSHA 1917.50 — 港口装卸设备检验认证',
         publisher='美国 OSHA / GovInfo', edition='2025', device='crane', category='regulation', jurisdiction='US', section='1917.50',
         topics='港口 装卸 检验 认证 证书 年检 四年 吊具 crane certification certificate annual quadrennial test spreader',
         url='https://www.govinfo.gov/content/pkg/CFR-2025-title29-vol7/pdf/CFR-2025-title29-vol7-sec1917-50.pdf'),
    dict(id='HSE-INDG474', file='hse_indg474.pdf', title='HSE INDG474 — 工作场所起重设备指南',
         publisher='英国 HSE', edition='2017', device='lifting', category='guide', jurisdiction='UK', section=None,
         topics='起重设备 维护 检查 记录 检验 maintenance lifting equipment thorough examination inspection records',
         url='https://www.hse.gov.uk/pubns/indg474.pdf'),
]


def lines(crop):
    groups = {}
    for word in crop.extract_words():
        key = round(word['top'] / 3) * 3
        groups.setdefault(key, []).append(word)
    result = []
    for _, words in sorted(groups.items()):
        words.sort(key=lambda w: w['x0'])
        result.append((' '.join(w['text'] for w in words), [min(w['x0'] for w in words), min(w['top'] for w in words),
                       max(w['x1'] for w in words), max(w['bottom'] for w in words)]))
    return result


def parse(source):
    path = DATA / 'sources' / source['file']
    nodes = []
    active = not source['section']
    section, stopped = source['title'], False
    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            w, h = page.width, page.height
            columns = [(35, 65, w/2, h-50), (w/2, 65, w-25, h-50)] if source['section'] else [(30, 72, w-25, h-40)]
            for column, bounds in enumerate(columns):
                block = []
                def flush():
                    if not block:
                        return
                    text = re.sub(r'([a-z])-\s+([a-z])', r'\1\2', ' '.join(t for t, _ in block))
                    bbox = [min(b[0] for _, b in block), min(b[1] for _, b in block), max(b[2] for _, b in block), max(b[3] for _, b in block)]
                    if len(text) >= 25:
                        nodes.append(dict(id=source['id']+':'+digest([page_no,column,bbox,text])[:14], text=text, page=page_no,
                                          bbox=bbox, section=section, kind='text', source_hash=digest(text)))
                    block.clear()
                for text, bbox in lines(page.crop(bounds)):
                    heading = re.match(r'^§\s*(1917\.\d+)\s+\S', text)
                    if heading and source['section']:
                        if heading[1] == source['section']:
                            active = True
                        elif active:
                            flush(); stopped = True; active = False
                    if stopped or not active:
                        continue
                    if re.match(r'^\([a-z0-9]+\)', text) or (not source['section'] and text.endswith('?')):
                        flush()
                        section = text if len(text)<180 else section
                    block.append((text,bbox))
                flush()
    if not nodes:
        raise ValueError('No source text parsed: '+source['id'])
    return dict(source, path=path.relative_to(ROOT).as_posix(), sha256=digest(path.read_bytes()),
                revision=1, status='ACTIVE', nodes=nodes, extracted_at=now(),
                scope_note='公开资料用于检索方法演示；保持原发布机构、地域和版本，未经现场确认不转换为本地运维要求。')


def main():
    docs = [parse(source) for source in SOURCES]
    write(DATA/'corpus.json', dict(schema='public-multidocument-v1', built_at=now(), documents=docs))
    for d in docs:
        print(d['id'], len(d['nodes']), d['sha256'])


if __name__ == '__main__':main()
