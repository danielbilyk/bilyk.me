#!/usr/bin/env python3
"""Build the downloadable CV from the same data used by Work."""
import hashlib
import json
from html import escape
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'static/CV-Bilyk-Daniel.pdf'
TEXT = colors.HexColor('#171717')
SECONDARY = colors.HexColor('#626262')
styles = {
    'name': ParagraphStyle('name', fontName='Helvetica-Bold', fontSize=25, leading=29, textColor=TEXT, spaceAfter=9),
    'intro': ParagraphStyle('intro', fontName='Helvetica', fontSize=10, leading=14, textColor=SECONDARY),
    'section': ParagraphStyle('section', fontName='Helvetica-Bold', fontSize=13, leading=17, spaceBefore=16, spaceAfter=10, textColor=TEXT, keepWithNext=True),
    'role': ParagraphStyle('role', fontName='Helvetica-Bold', fontSize=10, leading=13, spaceBefore=7, textColor=TEXT, keepWithNext=True),
    'date': ParagraphStyle('date', fontName='Helvetica', fontSize=8.5, leading=12, textColor=SECONDARY, spaceAfter=5, keepWithNext=True),
    'body': ParagraphStyle('body', fontName='Helvetica', fontSize=9.2, leading=12.7, textColor=TEXT, spaceAfter=5),
    'bullet': ParagraphStyle('bullet', fontName='Helvetica', fontSize=10, leading=14, textColor=TEXT, spaceAfter=5, leftIndent=10, firstLineIndent=-8),
    'small': ParagraphStyle('small', fontName='Helvetica', fontSize=8.5, leading=12, textColor=SECONDARY),
}


def printable(text):
    # ReportLab's base fonts support the punctuation in this English CV.
    text = text.replace('\u2011', '-').replace('\u2013', '-').replace('\u2014', '-')
    text = re.sub(r'<a\s+href="([^"]+)"[^>]*>', r'<a href="\1" color="#356787">', text)
    return text.replace('<strong>', '<b>').replace('</strong>', '</b>')


class RoundPhoto(Image):
    """Use a circular PDF clipping path, matching the portrait on the website."""
    def draw(self):
        self.canv.saveState()
        circle = self.canv.beginPath()
        circle.circle(self.drawWidth / 2, self.drawHeight / 2, min(self.drawWidth, self.drawHeight) / 2)
        self.canv.clipPath(circle, stroke=0, fill=0)
        super().draw()
        self.canv.restoreState()


def build():
    source = ROOT / 'data/cv.json'
    cv = json.loads(source.read_text())
    story = []
    media = json.loads((ROOT / 'static/optimized/manifest.json').read_text())
    photo = RoundPhoto(str(ROOT / media['cv-photo-300'].lstrip('/')), width=28*mm, height=28*mm)
    intro = [Paragraph(escape(cv['name']), styles['name']), Paragraph(escape(cv['intro']), styles['intro'])]
    header = Table([[intro, photo]], colWidths=[148*mm, 28*mm])
    header.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'TOP'), ('LEFTPADDING', (0,0), (-1,-1), 0), ('RIGHTPADDING', (0,0), (0,0), 12), ('RIGHTPADDING', (1,0), (1,0), 0)]))
    story.extend([header, Spacer(1, 9), Paragraph('<a href="mailto:hey@bilyk.me">hey@bilyk.me</a> · <a href="https://bilyk.me">bilyk.me</a> · <a href="https://linkedin.com/in/danielbilyk">linkedin.com/in/danielbilyk</a>', styles['small']), Spacer(1, 8)])
    story.append(Paragraph('<b>Languages:</b> Ukrainian, German, English', styles['small']))
    story.append(Paragraph('<b>Skills:</b> ' + escape(cv['skills']), styles['small']))
    for section in cv['sections']:
        if section['title'] == 'Selected Projects':
            story.append(PageBreak())
        story.append(Paragraph(escape(section['title']), styles['section']))
        for item in section['items']:
            if item['title']:
                story.append(Paragraph(escape(item['title']), styles['role']))
            if item['date']:
                story.append(Paragraph(printable(escape(item['date'])), styles['date']))
            for point in item['points']:
                story.append(Paragraph('- ' + printable(point), styles['bullet']))
    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(SECONDARY)
        canvas.drawString(17*mm, 11*mm, 'Daniel Bilyk · bilyk.me/work')
        canvas.drawRightString(A4[0]-17*mm, 11*mm, str(doc.page))
        canvas.restoreState()
    doc = SimpleDocTemplate(str(OUTPUT), pagesize=A4, rightMargin=17*mm, leftMargin=17*mm,
                            topMargin=15*mm, bottomMargin=20*mm, title='Daniel Bilyk — CV', author='Daniel Bilyk')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    (ROOT / 'data/cv-pdf.json').write_text(json.dumps({'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest()}, indent=2) + '\n')
    print(f'Built {OUTPUT}')


if __name__ == '__main__':
    build()
