from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


def main() -> None:
    path = Path(sys.argv[1])
    doc = Document(path)
    rows: list[dict[str, object]] = []
    for idx, p in enumerate(doc.paragraphs):
        drawings = p._p.xpath('.//w:drawing')
        picts = p._p.xpath('.//w:pict')
        maths = p._p.xpath('.//m:oMath | .//m:oMathPara')
        blips = p._p.xpath('.//a:blip')
        rel_ids = [b.get(qn('r:embed')) for b in blips if b.get(qn('r:embed'))]
        rows.append({
            'index': idx,
            'style': p.style.name if p.style else None,
            'alignment': str(p.alignment),
            'text': p.text,
            'drawings': len(drawings),
            'picts': len(picts),
            'maths': len(maths),
            'rel_ids': rel_ids,
            'runs': [
                {
                    'text': r.text,
                    'bold': r.bold,
                    'italic': r.italic,
                    'size_pt': r.font.size.pt if r.font.size else None,
                    'font': r.font.name,
                    'drawings': len(r._r.xpath('.//w:drawing')),
                }
                for r in p.runs
            ],
        })

    rels = {}
    for rel_id, rel in doc.part.rels.items():
        if 'image' in rel.reltype:
            rels[rel_id] = str(rel.target_ref)

    fields = []
    for idx, p in enumerate(doc.paragraphs):
        instr = p._p.xpath('.//w:instrText')
        if instr:
            fields.append({'index': idx, 'text': p.text, 'instructions': [x.text for x in instr]})

    result = {
        'paragraph_count': len(doc.paragraphs),
        'table_count': len(doc.tables),
        'inline_shape_count': len(doc.inline_shapes),
        'sections': [
            {
                'page_width': s.page_width,
                'page_height': s.page_height,
                'top_margin': s.top_margin,
                'bottom_margin': s.bottom_margin,
                'left_margin': s.left_margin,
                'right_margin': s.right_margin,
            }
            for s in doc.sections
        ],
        'image_relationships': rels,
        'fields': fields,
        'paragraphs': rows,
        'tables': [
            [[cell.text for cell in row.cells] for row in table.rows]
            for table in doc.tables
        ],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

    media_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if media_dir:
        media_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.startswith('word/media/') and not name.endswith('/'):
                    out = media_dir / Path(name).name
                    out.write_bytes(zf.read(name))


if __name__ == '__main__':
    main()
