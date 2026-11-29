"""Real PDF/DOCX/XLSX/image extraction, source coordinates and conservative alignment."""
from collections import Counter
from copy import deepcopy
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile
import pdfplumber
import pypdfium2 as pdfium
from PIL import Image
from .core import digest, norm


def verify_zip(path):
    with ZipFile(path) as archive:
        entries=archive.infolist()
        if len(entries)>3000 or sum(e.file_size for e in entries)>80*1024*1024:raise ValueError('Office 文件展开后超过演示限制')
        if any(e.flag_bits&1 for e in entries):raise ValueError('请使用未加密的 Office 文件')


def extract(path,folder,models):
    path=Path(path);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    nodes=[];heading='正文';suffix=path.suffix.lower()
    def add(kind,text,location,page=1,bbox=None,**extra):
        n=dict(id='u-'+digest([kind,location,len(nodes)])[:16],kind=kind,text=norm(text) if kind!='table' else text,
               location=location,page=page,bbox=bbox or [0,len(nodes)*20,500,len(nodes)*20+16],section=heading,related_ids=[],order=len(nodes),**extra)
        n['source_hash']=digest([kind,n['text'],n.get('image_hash'),n.get('cells')]);nodes.append(n);return n
    def image(raw,location,page=1,bbox=None,ocr=False):
        with Image.open(BytesIO(raw)) as im:
            if im.width*im.height>24000000:raise ValueError('图片超过 2400 万像素')
            im=im.convert('RGB');size=im.size;p=folder/(digest(im.tobytes())+'.png');im.save(p)
        n=add('image','',location,page,bbox,image_path=str(p),image_hash=digest(p.read_bytes()),image_dimensions=list(size))
        if ocr:
            recognized=models.ocr(p)
            n['ocr_configuration']=recognized.get('configuration')
            for i,line in enumerate(recognized['lines']):
                box=line['box'];b=[min(x[0] for x in box),min(x[1] for x in box),max(x[0] for x in box),max(x[1] for x in box)]
                source_box=[bbox[0]+b[0]/size[0]*(bbox[2]-bbox[0]),bbox[1]+b[1]/size[1]*(bbox[3]-bbox[1]),bbox[0]+b[2]/size[0]*(bbox[2]-bbox[0]),bbox[1]+b[3]/size[1]*(bbox[3]-bbox[1])] if bbox else b
                child=add('ocr',line['text'],location+f' / OCR 行 {i+1}',page,source_box,ocr_image_box=b,confidence=line['confidence'],derived_from=n['id'],ocr_configuration=recognized.get('configuration'))
                n['related_ids'].append(child['id']);child['related_ids'].append(n['id'])
        return n
    if suffix=='.docx':
        verify_zip(path)
        from docx import Document
        from docx.text.paragraph import Paragraph
        from docx.table import Table
        document=Document(path);paragraph=0;table=0
        for element in document.element.body.iterchildren():
            if element.tag.endswith('}p'):
                p=Paragraph(element,document);paragraph+=1
                if p.style and p.style.name.startswith('Heading') and p.text.strip():heading=p.text.strip()
                if p.text.strip():add('text',p.text,f'正文段落 {paragraph}',style=p.style.name if p.style else '')
                for blip in element.xpath('.//a:blip'):
                    rel=blip.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                    if rel in document.part.related_parts:image(document.part.related_parts[rel].blob,f'正文段落 {paragraph} 内嵌图片',ocr=True)
            elif element.tag.endswith('}tbl'):
                table+=1;t=Table(element,document);cells=[[c.text for c in row.cells] for row in t.rows]
                add('table','\n'.join(' | '.join(row) for row in cells),f'表格 {table}',cells=cells,headers=cells[0] if cells else [],units='保留原单元格内单位')
    elif suffix=='.xlsx':
        verify_zip(path)
        import openpyxl
        book=openpyxl.load_workbook(path,data_only=False);values=openpyxl.load_workbook(path,data_only=True)
        try:
            if sum(s.max_row*s.max_column for s in book.worksheets)>200000:raise ValueError('工作簿超过演示单元格限制')
            for sheet in book:
                heading=sheet.title;merged=[str(r) for r in sheet.merged_cells.ranges]
                rows=[];formulas=[]
                for row in sheet:
                    cells=[]
                    for cell in row:
                        value=cell.value
                        if cell.data_type=='f':
                            cached=values[sheet.title][cell.coordinate].value
                            formulas.append(dict(cell=cell.coordinate,formula=value,cached=cached))
                            value=str(cached) if cached is not None else '[公式未缓存，待核对] '+str(value)
                        if value is None:
                            for region in sheet.merged_cells.ranges:
                                if cell.coordinate in region:value=sheet.cell(region.min_row,region.min_col).value;break
                        cells.append('' if value is None else str(value))
                    rows.append(cells)
                nonempty=[(i+1,row) for i,row in enumerate(rows) if any(row)]
                if nonempty:
                    header_index=max(range(min(10,len(nonempty))),key=lambda i:len(set(x for x in nonempty[i][1] if x)))
                    headers=nonempty[header_index][1]
                    for row_number,row in nonempty[:header_index]:add('text',' | '.join(row),f'工作表 {sheet.title}!A{row_number} / 表前说明')
                    for start in range(header_index+1,len(nonempty),8):
                        group=nonempty[start:start+8];cells=[headers]+[r for _,r in group]
                        a=group[0][0];b=group[-1][0]
                        add('table','\n'.join(' | '.join(r) for r in cells),f'工作表 {sheet.title}!A{a}:{openpyxl.utils.get_column_letter(sheet.max_column)}{b}',
                            cells=cells,headers=headers,merged_ranges=merged,formulas=formulas,units='表头与单元格原有单位随内容保留')
                    if len(nonempty)==header_index+1:add('table',' | '.join(headers),f'工作表 {sheet.title}!A{nonempty[header_index][0]}',cells=[headers],headers=headers,merged_ranges=merged,formulas=formulas)
                for i,picture in enumerate(sheet._images):image(picture._data(),f'工作表 {sheet.title} / 图片 {i+1}',ocr=True)
        finally:book.close();values.close()
    elif suffix=='.pdf':
        render=pdfium.PdfDocument(path)
        try:
            if len(render)>80:raise ValueError('演示入口限 80 页 PDF，请拆分较大文件')
            with pdfplumber.open(path) as pdf:
                for number,page in enumerate(pdf.pages,1):
                    heading=f'物理第 {number} 页';text=page.extract_text() or ''
                    if len(text.strip())<30:
                        im=render[number-1].render(scale=1.6).to_pil();buffer=BytesIO();im.save(buffer,format='PNG')
                        image(buffer.getvalue(),f'PDF 物理第 {number} 页 / 扫描原图',number,[0,0,page.width,page.height],ocr=True);continue
                    tables=page.find_tables();boxes=[t.bbox for t in tables]
                    from .core import _lines
                    chars=[c for c in page.chars if not any(b[0]<=c['x0']<=b[2] and b[1]<=c['top']<=b[3] for b in boxes)]
                    blocks=[]
                    for line in _lines(chars):
                        if not blocks or line['top']-blocks[-1][-1]['bottom']>8:blocks.append([line])
                        else:blocks[-1].append(line)
                    for i,block in enumerate(blocks):
                        s=' '.join(x['text'] for x in block)
                        add('text',s,f'PDF 物理第 {number} 页 / 段落 {i+1}',number,[min(x['x0'] for x in block),block[0]['top'],max(x['x1'] for x in block),block[-1]['bottom']])
                    for i,t in enumerate(tables):
                        cells=[[norm(c or '') for c in row] for row in t.extract()]
                        add('table','\n'.join(' | '.join(row) for row in cells),f'PDF 物理第 {number} 页 / 表格 {i+1}',number,list(t.bbox),cells=cells,headers=cells[0] if cells else [])
                    for i,img in enumerate(page.images):
                        box=[img['x0'],img['top'],img['x1'],img['bottom']]
                        if box[2]-box[0]<35 or box[3]-box[1]<35:continue
                        im=render[number-1].render(scale=1.5).to_pil().crop(tuple(round(x*1.5) for x in box));buffer=BytesIO();im.save(buffer,format='PNG')
                        image(buffer.getvalue(),f'PDF 物理第 {number} 页 / 图片 {i+1}',number,box,ocr=True)
        finally:render.close()
    elif suffix in ('.txt','.md'):
        content=path.read_text(encoding='utf-8-sig')
        for index,paragraph in enumerate(re.split(r'\n\s*\n',content)):
            if paragraph.strip():add('text',paragraph,f'文本段落 {index+1}')
    elif suffix in ('.png','.jpg','.jpeg','.webp'):image(path.read_bytes(),'上传图片',ocr=True)
    else:raise ValueError('支持 PDF、DOCX、XLSX、PNG/JPEG/WEBP')
    if not nodes:raise ValueError('未提取到有效内容；请检查文件是否加密或为空')
    if len(nodes)>2000:raise ValueError('解析对象数量超过本演示限制')
    return nodes


def refresh_ocr(nodes,models):
    """Re-run only OCR whose recorded real model configuration has changed."""
    if not hasattr(models,'configuration'):return nodes
    configuration=models.configuration('ocr');result=deepcopy(nodes)
    for image in list(result):
        if image['kind']!='image' or not image.get('image_path'):continue
        previous=image.get('ocr_configuration')
        if previous is None:continue  # Historical unknown configs are preserved, never invented.
        if digest(previous)==digest(configuration):continue
        children=[n for n in result if n.get('derived_from')==image['id']]
        if any(n.get('manual_override') for n in children):raise ValueError('OCR配置变化涉及人工校正，请重新上传原文件并核对OCR，旧版本继续有效')
        recognized=models.ocr(image['image_path']);fresh=[]
        for i,line in enumerate(recognized['lines']):
            box=line['box'];b=[min(x[0] for x in box),min(x[1] for x in box),max(x[0] for x in box),max(x[1] for x in box)]
            width,height=image['image_dimensions'];area=image['bbox']
            bbox=[area[0]+b[0]/width*(area[2]-area[0]),area[1]+b[1]/height*(area[3]-area[1]),area[0]+b[2]/width*(area[2]-area[0]),area[1]+b[3]/height*(area[3]-area[1])]
            n=dict(id=image['id']+':ocr-refresh-'+str(i),kind='ocr',text=norm(line['text']),location=image['location']+f' / OCR 行 {i+1}',page=image['page'],bbox=bbox,
                section=image['section'],ocr_image_box=b,confidence=line['confidence'],derived_from=image['id'],related_ids=[image['id']],ocr_configuration=configuration)
            n['source_hash']=digest(['ocr',n['text'],None,None]);fresh.append(n)
        aligned,issues,_=align_nodes(children,fresh)
        if issues:raise ValueError('OCR配置变化后的行对应关系不确定，请重新上传文件并核对来源，旧版本继续有效')
        ids={n['id'] for n in children};result=[n for n in result if n['id'] not in ids]
        image['related_ids']=[x for x in image.get('related_ids',[]) if x not in ids]+[n['id'] for n in aligned]
        image['ocr_configuration']=configuration;result.extend(aligned)
    return result


def align_nodes(old,new,resolutions=None):
    """Global unique fingerprints survive page moves. Repeated/fuzzy ties require review."""
    resolutions=resolutions or {};output=deepcopy(new);used=set();issues=[];changes=[]
    old_count=Counter((n['kind'],n['source_hash']) for n in old)
    new_count=Counter((n['kind'],n['source_hash']) for n in new)
    remap={};old_ids={n['id'] for n in old}
    # Reserve all unique exact matches before any fuzzy match can steal their IDs.
    reserved={o['id'] for o in old if old_count[(o['kind'],o['source_hash'])]==new_count[(o['kind'],o['source_hash'])]==1}
    from .alignment import suggestions
    automatic,uncertain=suggestions(old,new,resolutions,reserved)
    for n in output:
        original_id=n['id'];key=(n['kind'],n['source_hash']);match=None
        exact=[o for o in old if (o['kind'],o['source_hash'])==key and o['id'] not in used]
        requested=resolutions.get(original_id)
        if requested=='new':pass
        elif requested:
            match=next((o for o in old if o['id']==requested and o['id'] not in used and o['kind']==n['kind']),None)
            if not match:raise ValueError('人工对齐目标无效或被重复使用')
        elif len(exact)==1 and old_count[key]==new_count[key]==1:match=exact[0]
        elif exact:
            issues.append(dict(new_id=original_id,reason='重复内容无法唯一对齐',candidates=[o['id'] for o in exact],
                candidate_details=[dict(id=o['id'],location=o.get('location'),text=o['text'][:120]) for o in exact],new_location=n.get('location'),text=n['text'][:160]))
        else:
            match=automatic.get(original_id)
            if match and match['id'] in used:match=None
            if original_id in uncertain:
                reason,plausible=uncertain[original_id]
                issues.append(dict(new_id=original_id,reason=reason,candidates=[o['id'] for _,o in plausible[:6]],
                candidate_details=[dict(id=o['id'],location=o.get('location'),text=o['text'][:120]) for _,o in plausible[:6]],new_location=n.get('location'),text=n['text'][:160]))
        if match:
            n['id']=match['id'];used.add(match['id']);remap[original_id]=n['id']
            change='unchanged' if match['source_hash']==n['source_hash'] else 'modified'
            if change=='unchanged' and (match.get('location')!=n.get('location') or match['page']!=n['page'] or match.get('section')!=n.get('section') or (match.get('order') is not None and n.get('order') is not None and match['order']!=n['order'])):change='moved'
            changes.append(dict(id=n['id'],change=change,before=match['text'],after=n['text'],before_location=match.get('location'),after_location=n.get('location')))
        else:
            if n['id'] in old_ids:
                n['id']=n['id']+'~'+digest(n['source_hash'])[:10]
                for issue in issues:
                    if issue['new_id']==original_id:issue['new_id']=n['id']
            remap[original_id]=n['id']
            changes.append(dict(id=n['id'],change='added',before='',after=n['text'],after_location=n.get('location')))
    for n in output:
        n['related_ids']=[remap.get(k,k) for k in n.get('related_ids',[])]
        if n.get('derived_from'):n['derived_from']=remap.get(n['derived_from'],n['derived_from'])
    for n in old:
        if n['id'] not in used:changes.append(dict(id=n['id'],change='removed',before=n['text'],after='',before_location=n.get('location')))
    if len({n['id'] for n in output})!=len(output):raise ValueError('来源标识重复，请核对人工对齐选择')
    return output,issues,changes


def chunks(nodes,max_chars=1400):
    records=[];mapping={n['id']:[] for n in nodes};by_id={n['id']:n for n in nodes}
    for n in nodes:
        if not n['text'] and n['kind']!='image':continue
        parts=re.split(r'(?<=[。.!?])\s+|\n',n['text'])
        groups=[]
        for part in [piece for p in parts for piece in ([p[i:i+max_chars] for i in range(0,len(p),max_chars)] or [''])]:
            if not groups or len(groups[-1])+len(part)>max_chars:groups.append(part)
            else:groups[-1]+=' '+part
        for index,text in enumerate(groups or ['']):
            context=[by_id[x] for x in n.get('related_ids',[]) if x in by_id and by_id[x]['kind']!='image']
            ids=[n['id']]+[x['id'] for x in context]
            record=dict(id='k-'+digest([n['id'],index,text])[:18],text=text,source_ids=list(dict.fromkeys(ids)),kind=n['kind'],input_hash=digest([text,n['source_hash'],[(x['id'],x['source_hash']) for x in context]]))
            records.append(record)
            for source in record['source_ids']:mapping[source].append(record['id'])
    return records,mapping
