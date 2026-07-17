from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from xml.sax.saxutils import escape


def generate_pdf_from_text(*, title: str, text: str, output_path: str) -> str:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = [Paragraph(escape(title), styles['Title']), Spacer(1, 12)]

    for raw_line in (text or '').splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if len(line) > 1200:
            chunks = [line[i:i+1200] for i in range(0, len(line), 1200)]
        else:
            chunks = [line]
        for chunk in chunks:
            story.append(Paragraph(escape(chunk), styles['BodyText']))
            story.append(Spacer(1, 6))

    doc.build(story)
    return str(path).replace('\\', '/')
