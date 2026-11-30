"""Native document outputs for approved V2 architecture drafts.

The design headings follow the supplied legacy DDD reference. Generated narrative is
restricted to user-reviewed content; blank sections are identified as awaiting detail.
"""
from __future__ import annotations
import io
import json
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

SECTIONS = ['Assumptions', 'Constraints', 'Overview', 'Messaging / Interface',
            'Sequence Diagram', 'Solution', 'Request Validation', 'API Logic', 'Error Handling']


def word_document(draft: dict, kind: str = 'DDD') -> bytes:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from pathlib import Path
    template=Path(__file__).resolve().parents[2]/'docs'/'templates'/'Detail-design-document (1).docx'
    if template.exists() and kind=='DDD':
        # Inherit source DDD styles/theme/page setup without copying any sample
        # IVR-specific narrative, company links or sample table rows into output.
        d=Document(template)
        body=d._element.body
        for child in list(body):
            if not child.tag.endswith('}sectPr'):body.remove(child)
        for part in [d.sections[0].header,d.sections[0].footer]:
            for paragraph in part.paragraphs:paragraph.text=''
    else:
        d=Document()
    from docx.enum.style import WD_STYLE_TYPE
    for style_name in ('Title','Subtitle','Heading 1','Heading 2'):
        if style_name not in [style.name for style in d.styles]:
            d.styles.add_style(style_name,WD_STYLE_TYPE.PARAGRAPH)
    if 'Table Grid' not in [style.name for style in d.styles]:
        d.styles.add_style('Table Grid',WD_STYLE_TYPE.TABLE)
    sec = d.sections[0]
    sec.header.paragraphs[0].text = 'AI DLC  /  ENGINEERING DESIGN'
    sec.left_margin = sec.right_margin = Inches(.85)
    d.styles['Normal'].font.name = 'Aptos'
    d.styles['Normal'].font.size = Pt(10)
    d.styles['Normal'].font.color.rgb = RGBColor(41, 51, 71)
    for name, size in [('Title', 25), ('Heading 1', 16), ('Heading 2', 12)]:
        d.styles[name].font.name = 'Aptos Display'
        d.styles[name].font.size = Pt(size)
        d.styles[name].font.color.rgb = RGBColor(35, 61, 104)
    d.add_paragraph('TECHNICAL DESIGN  /  REVIEWED ARTIFACT', 'Subtitle')
    d.add_heading(f'{kind} — {draft["title"]}', 0)
    d.add_paragraph(f'Source: {draft.get("source_name", "-")}  ·  Approved by: {draft.get("approved_by") or "-"}')
    d.add_heading('Revision History', 1)
    table = d.add_table(rows=1, cols=4)
    table.style = 'Light Shading Accent 1' if 'Light Shading Accent 1' in [style.name for style in d.styles] else 'Table Grid'
    for cell, value in zip(table.rows[0].cells, ['Date (UTC)', 'Version', 'Description', 'Reviewer']): cell.text = value
    date = (draft.get('approved_at') or datetime.now(timezone.utc).isoformat())[:10]
    for cell, value in zip(table.add_row().cells, [date, '1.0', 'Approved AI DLC design draft', draft.get('approved_by') or '-']): cell.text = value
    d.add_heading('Requirements Traceability', 1)
    table = d.add_table(rows=1, cols=3)
    table.style = 'Light Shading Accent 1' if 'Light Shading Accent 1' in [style.name for style in d.styles] else 'Table Grid'
    for cell, value in zip(table.rows[0].cells, ['ID', 'Requirement', 'Acceptance Criteria']): cell.text = value
    for entry in draft.get('requirements', [])[:60]:
        for cell, value in zip(table.add_row().cells, [entry.get('id',''), entry.get('description',''), entry.get('acceptance_criteria','')]): cell.text = str(value)
    sections = SECTIONS if kind == 'DDD' else ['Assumptions', 'Constraints', 'Overview', 'Messaging / Interface', 'Sequence Diagram', 'Solution', 'Error Handling']
    for index, name in enumerate(sections, 1):
        d.add_heading(f'{index}. {name}', 1)
        content = (draft.get('design') or {}).get(name, '').strip()
        d.add_paragraph(content or '[Not provided — review and complete before relying on this section]')
        if name=='Sequence Diagram' and re.match(r'^\s*(?:```mermaid\s*)?(?:sequenceDiagram|flowchart|graph)\b',content,re.I):
            from app.v2.diagrams import diagram_png
            try:
                picture=diagram_png(content)
                d.add_picture(io.BytesIO(picture),width=Inches(6.15))
            except (ValueError,ImportError):
                d.add_paragraph('Diagram source was retained above; unsupported or invalid notation must be reviewed.')
    d.add_heading('Evidence and Review', 1)
    d.add_paragraph(f'Source SHA-256: {draft.get("source_hash", "-")}')
    d.add_paragraph('This document is a human-approved draft. Approval does not independently validate the architecture against source systems.')
    footer = sec.footer.paragraphs[0]
    footer.text = 'AI DLC 2.0   •   Generated locally   •   Source-controlled design review'
    buf = io.BytesIO(); d.save(buf); return buf.getvalue()


def pdf_document(draft: dict, kind: str = 'DDD') -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='DocTitle', parent=styles['Title'], fontSize=20, leading=25, spaceAfter=14, textColor=colors.HexColor('#213d68')))
    styles.add(ParagraphStyle(name='DocSection', parent=styles['Heading2'], fontSize=12, leading=17, spaceBefore=15, spaceAfter=7, textColor=colors.HexColor('#213d68')))
    styles.add(ParagraphStyle(name='DocBody', parent=styles['BodyText'], fontSize=9, leading=14, spaceAfter=7))
    body = [Paragraph('AI DLC / ENGINEERING DESIGN', styles['BodyText']), Spacer(1, 5*mm),
            Paragraph(escape(f'{kind} — {draft["title"]}'), styles['DocTitle']),
            Paragraph(escape('Approved by: ' + (draft.get('approved_by') or '-')), styles['DocBody'])]
    body.append(Paragraph('Requirements Traceability', styles['DocSection']))
    for item in draft.get('requirements', [])[:60]:
        body.append(Paragraph(escape(item.get('id','')) + '   ' + escape(item.get('description','')), styles['DocBody']))
    sections = SECTIONS if kind == 'DDD' else ['Assumptions', 'Constraints', 'Overview', 'Messaging / Interface', 'Sequence Diagram', 'Solution', 'Error Handling']
    for i, name in enumerate(sections, 1):
        body.append(Paragraph(escape(f'{i}. {name}'), styles['DocSection']))
        content = (draft.get('design') or {}).get(name, '').strip() or '[Not provided — review and complete]'
        for line in content.splitlines()[:200]:
            body.append(Paragraph(escape(line or ' '), styles['DocBody']))
        if name=='Sequence Diagram' and re.match(r'^\s*(?:```mermaid\s*)?(?:sequenceDiagram|flowchart|graph)\b',content,re.I):
            try:
                from app.v2.diagrams import diagram_png
                from reportlab.platypus import Image
                from PIL import Image as PillowImage
                png=diagram_png(content)
                image=PillowImage.open(io.BytesIO(png)); w,h=image.size
                width=min(165*mm, w*0.35); height=width*h/max(1,w)
                body.append(Image(io.BytesIO(png),width=width,height=height))
            except (ValueError,ImportError):pass
    body.append(Paragraph('Human-reviewed draft • Verify technical details with source systems.', styles['DocBody']))
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=19*mm, rightMargin=19*mm, topMargin=19*mm, bottomMargin=19*mm)
    doc.build(body)
    return buf.getvalue()


def csv_requirements(draft: dict) -> bytes:
    import csv
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(['ID', 'Title', 'Description', 'Acceptance criteria', 'Evidence', 'Status'])
    for row in draft.get('requirements', []):
        def guard(value):
            s = str(value or '')
            return "'"+s if s.lstrip().startswith(('=', '+', '-', '@')) else s
        w.writerow([guard(row.get(k)) for k in ['id', 'title', 'description', 'acceptance_criteria', 'evidence', 'status']])
    return output.getvalue().encode('utf-8-sig')


def xlsx_requirements(draft: dict) -> bytes:
    """Small XLSX writer using OOXML, with no external spreadsheet dependency."""
    import re
    from xml.sax.saxutils import escape
    headers = ['ID', 'Title', 'Description', 'Acceptance Criteria', 'Evidence', 'Status']
    keys = ['id', 'title', 'description', 'acceptance_criteria', 'evidence', 'status']
    rows = [headers] + [[str(entry.get(k, '')) for k in keys] for entry in draft.get('requirements', [])]
    def col_name(n):
        s = ''
        while n: n, r = divmod(n-1,26); s = chr(65+r)+s
        return s
    cells = []
    for rn, values in enumerate(rows, 1):
        entries = []
        for cn, value in enumerate(values, 1):
            # Formula injection guard (Excel must treat all source text literally).
            if value.lstrip().startswith(('=', '+', '-', '@')): value = "'" + value
            value = ''.join(ch for ch in value if ch in '\t\n\r' or ord(ch)>=32)[:30000]
            entries.append(f'<c r="{col_name(cn)}{rn}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>')
        cells.append(f'<row r="{rn}">{"".join(entries)}</row>')
    sheet = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"/></sheetViews><sheetFormatPr defaultRowHeight="16"/><cols><col min="1" max="1" width="13" customWidth="1"/><col min="2" max="2" width="34" customWidth="1"/><col min="3" max="5" width="52" customWidth="1"/><col min="6" max="6" width="15" customWidth="1"/></cols><sheetData>'+''.join(cells)+'</sheetData></worksheet>'
    buf = io.BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as zip:
        zip.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        zip.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        zip.writestr('xl/workbook.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Requirements" sheetId="1" r:id="rId1"/></sheets></workbook>')
        zip.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        zip.writestr('xl/worksheets/sheet1.xml', sheet)
    return buf.getvalue()
