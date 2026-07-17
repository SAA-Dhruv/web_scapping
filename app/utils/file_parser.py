from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def parse_file_text(path: str, file_type: str) -> dict[str, Any]:
    file_type = (file_type or '').lower().lstrip('.')
    p = Path(path)
    try:
        if file_type == 'pdf':
            return _parse_pdf(p)
        if file_type == 'docx':
            return _parse_docx(p)
        if file_type == 'xlsx':
            return _parse_xlsx(p)
        if file_type == 'xls':
            return _parse_xls(p)
        if file_type == 'csv':
            return _parse_csv(p)
        if file_type in {'json', 'xml', 'txt'}:
            return {'status': 'completed', 'text': p.read_text(encoding='utf-8', errors='ignore'), 'details': {}}
        return {'status': 'unsupported', 'text': '', 'details': {'file_type': file_type}}
    except Exception as exc:
        return {'status': 'failed', 'text': '', 'details': {'error': str(exc)}}


def _parse_pdf(p: Path) -> dict[str, Any]:
    from pypdf import PdfReader
    reader = PdfReader(str(p))
    pages = []
    for page in reader.pages:
        pages.append(page.extract_text() or '')
    return {'status': 'completed', 'text': '\n'.join(pages), 'details': {'pages': len(reader.pages)}}


def _parse_docx(p: Path) -> dict[str, Any]:
    from docx import Document
    doc = Document(str(p))
    text = '\n'.join(par.text for par in doc.paragraphs if par.text.strip())
    return {'status': 'completed', 'text': text, 'details': {'paragraphs': len(doc.paragraphs)}}


def _parse_xlsx(p: Path) -> dict[str, Any]:
    from openpyxl import load_workbook
    wb = load_workbook(str(p), data_only=True, read_only=True)
    parts = []
    for sheet in wb.worksheets:
        parts.append(f'SHEET: {sheet.title}')
        for row in sheet.iter_rows(values_only=True):
            vals = [str(v) for v in row if v is not None]
            if vals:
                parts.append(' | '.join(vals))
    return {'status': 'completed', 'text': '\n'.join(parts), 'details': {'sheets': len(wb.worksheets)}}


def _parse_xls(p: Path) -> dict[str, Any]:
    import xlrd
    wb = xlrd.open_workbook(str(p))
    parts = []
    for sheet in wb.sheets():
        parts.append(f'SHEET: {sheet.name}')
        for r in range(sheet.nrows):
            vals = [str(sheet.cell_value(r, c)) for c in range(sheet.ncols) if sheet.cell_value(r, c) not in ('', None)]
            if vals:
                parts.append(' | '.join(vals))
    return {'status': 'completed', 'text': '\n'.join(parts), 'details': {'sheets': wb.nsheets}}


def _parse_csv(p: Path) -> dict[str, Any]:
    rows = []
    with p.open('r', encoding='utf-8', errors='ignore', newline='') as f:
        reader = csv.reader(f)
        for row in reader:
            rows.append(' | '.join(row))
    return {'status': 'completed', 'text': '\n'.join(rows), 'details': {'rows': len(rows)}}
