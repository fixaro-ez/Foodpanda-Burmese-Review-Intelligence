from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


FONT = "Times New Roman"
BLACK = RGBColor(0, 0, 0)


def set_run_font(run, size: float | None = None, bold: bool | None = None,
                 italic: bool | None = None, color: RGBColor = BLACK,
                 name: str = FONT) -> None:
    run.font.name = name
    run.font.color.rgb = color
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
        rfonts.set(qn(f"w:{key}"), name)


def format_paragraph_runs(paragraph, *, size: float | None = None,
                          bold: bool | None = None,
                          italic: bool | None = None,
                          color: RGBColor = BLACK,
                          name: str = FONT) -> None:
    for run in paragraph.runs:
        set_run_font(run, size=size, bold=bold, italic=italic,
                     color=color, name=name)


def remove_paragraph(paragraph) -> None:
    element = paragraph._element
    element.getparent().remove(element)


def set_cell_margins(cell, top=70, start=95, bottom=70, end=95) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start),
                          ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def remove_table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is not None:
        tbl_pr.remove(borders)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "nil")
        borders.append(node)
    tbl_pr.append(borders)


def shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_table_borders(table, color: str = "D9D9D9", size: str = "6") -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is not None:
        tbl_pr.remove(borders)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), size)
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)
        borders.append(node)
    tbl_pr.append(borders)


def format_front_matter(doc: Document, paragraphs) -> None:
    # Remove spacer-only paragraphs from the cover and use deterministic spacing.
    for idx in (2, 3, 4, 5):
        remove_paragraph(paragraphs[idx])

    cover_specs = {
        0: (18, True, 28, 6),
        1: (14, True, 0, 86),
        6: (16, True, 0, 22),
        7: (22, True, 0, 12),
        8: (16, True, 0, 28),
        9: (11, False, 0, 6),
        10: (11, False, 0, 0),
    }
    for idx, (size, bold, before, after) in cover_specs.items():
        p = paragraphs[idx]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        p.paragraph_format.line_spacing = 1.0
        format_paragraph_runs(p, size=size, bold=bold, color=BLACK)

    paragraphs[7].style = doc.styles["Title"]

    # Front-matter page headings use a consistent centered treatment.
    for idx in (12, 16):
        p = paragraphs[idx]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(18)
        p.paragraph_format.space_after = Pt(14)
        format_paragraph_runs(p, size=16, bold=True, color=BLACK)

    toc_heading = paragraphs[19]
    if "TOC Heading" in doc.styles:
        toc_heading.style = doc.styles["TOC Heading"]
    toc_heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_heading.paragraph_format.space_before = Pt(18)
    toc_heading.paragraph_format.space_after = Pt(12)
    format_paragraph_runs(toc_heading, size=16, bold=True, color=BLACK)

    # Keep the supplied member placeholder, but present it as a restrained note.
    note = paragraphs[14]
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note.paragraph_format.space_before = Pt(12)
    note.paragraph_format.space_after = Pt(0)
    format_paragraph_runs(note, size=10, italic=True,
                          color=RGBColor(89, 89, 89))


def format_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(12)
    normal.font.color.rgb = BLACK
    normal._element.rPr.rFonts.set(qn("w:ascii"), FONT)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), FONT)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    title = doc.styles["Title"]
    title.font.name = FONT
    title.font.size = Pt(22)
    title.font.bold = True
    title.font.color.rgb = BLACK
    title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    h1 = doc.styles["Heading 1"]
    h1.font.name = FONT
    h1.font.size = Pt(14)
    h1.font.bold = True
    h1.font.color.rgb = BLACK
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h1.paragraph_format.space_before = Pt(12)
    h1.paragraph_format.space_after = Pt(6)
    h1.paragraph_format.keep_with_next = True

    h2 = doc.styles["Heading 2"]
    h2.font.name = FONT
    h2.font.size = Pt(12)
    h2.font.bold = True
    h2.font.color.rgb = BLACK
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h2.paragraph_format.space_before = Pt(10)
    h2.paragraph_format.space_after = Pt(4)
    h2.paragraph_format.keep_with_next = True

    caption = doc.styles["Caption"]
    caption.font.name = FONT
    caption.font.size = Pt(10)
    caption.font.italic = True
    caption.font.color.rgb = BLACK
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_before = Pt(4)
    caption.paragraph_format.space_after = Pt(8)

    if "TOC Heading" in doc.styles:
        style = doc.styles["TOC Heading"]
        style.font.name = FONT
        style.font.size = Pt(16)
        style.font.bold = True
        style.font.color.rgb = BLACK
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER


def format_body(doc: Document, paragraphs) -> None:
    for p in doc.paragraphs:
        if p.style and p.style.name in ("Heading 1", "Heading 2", "Title", "Caption"):
            format_paragraph_runs(p, color=BLACK)

    # Ensure body section titles/subtitles are consistently left aligned.
    for p in doc.paragraphs:
        if p.style and p.style.name in ("Heading 1", "Heading 2") and p not in (
            paragraphs[12], paragraphs[16]
        ):
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT


def format_member_table(table) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    widths = (Inches(0.65), Inches(2.15), Inches(3.15))
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            cell.width = widths[idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell, top=90, bottom=90, start=100, end=100)
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                format_paragraph_runs(p, size=10.5)
    set_table_borders(table)
    for cell in table.rows[0].cells:
        shade_cell(cell, "1F4E78")
        for p in cell.paragraphs:
            format_paragraph_runs(p, size=10.5, bold=True,
                                  color=RGBColor(255, 255, 255))


def replace_toc_entries(paragraphs) -> None:
    anchor = paragraphs[20]
    anchor.text = "[[TOC]]"
    anchor.alignment = WD_ALIGN_PARAGRAPH.LEFT
    anchor.paragraph_format.space_before = Pt(0)
    anchor.paragraph_format.space_after = Pt(0)
    format_paragraph_runs(anchor, size=10.5)
    for idx in range(21, 43):
        remove_paragraph(paragraphs[idx])


def replace_equation_image(doc: Document, paragraphs) -> None:
    image_paragraph = paragraphs[54]
    table = doc.add_table(rows=7, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(2.55)
    table.columns[1].width = Inches(3.60)
    remove_table_borders(table)

    title_cell = table.cell(0, 0).merge(table.cell(0, 1))
    title_p = title_cell.paragraphs[0]
    title_p.text = "Equations used in dataset analysis"
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(5)
    title_p.paragraph_format.keep_with_next = True
    format_paragraph_runs(title_p, size=12, bold=True)

    equations = (
        ("Net sentiment for aspect a:", "[[EQ1]]"),
        ("Association-rule support:", "[[EQ2]]"),
        ("Association-rule confidence:", "[[EQ3]]"),
        ("Association-rule lift:", "[[EQ4]]"),
        ("Min-max normalization:", "[[EQ5]]"),
        ("K-means objective:", "[[EQ6]]"),
    )
    for row_idx, (label, marker) in enumerate(equations, start=1):
        left, right = table.rows[row_idx].cells
        left.width = Inches(2.55)
        right.width = Inches(3.60)
        left.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        right.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_margins(left, top=72, bottom=72, start=65, end=90)
        set_cell_margins(right, top=72, bottom=72, start=90, end=65)
        lp = left.paragraphs[0]
        lp.text = label
        lp.alignment = WD_ALIGN_PARAGRAPH.LEFT
        lp.paragraph_format.space_after = Pt(0)
        lp.paragraph_format.line_spacing = 1.0
        lp.paragraph_format.keep_with_next = row_idx < len(equations)
        format_paragraph_runs(lp, size=10.5)
        rp = right.paragraphs[0]
        rp.text = marker
        rp.alignment = WD_ALIGN_PARAGRAPH.LEFT
        rp.paragraph_format.space_after = Pt(0)
        rp.paragraph_format.line_spacing = 1.0
        rp.paragraph_format.keep_with_next = row_idx < len(equations)
        format_paragraph_runs(rp, size=11, name="Cambria Math")
        tr_pr = table.rows[row_idx]._tr.get_or_add_trPr()
        cant_split = OxmlElement("w:cantSplit")
        tr_pr.append(cant_split)

    table._tbl.getparent().remove(table._tbl)
    image_paragraph._p.addprevious(table._tbl)
    remove_paragraph(image_paragraph)

    # Keep the explanatory paragraph and figure caption visually attached.
    paragraphs[53].paragraph_format.keep_with_next = True
    paragraphs[55].paragraph_format.keep_together = True


def main() -> None:
    src = Path(sys.argv[1])
    out = Path(sys.argv[2])
    doc = Document(src)
    paragraphs = list(doc.paragraphs)

    format_styles(doc)
    format_front_matter(doc, paragraphs)
    format_member_table(doc.tables[0])
    replace_toc_entries(paragraphs)
    replace_equation_image(doc, paragraphs)
    format_body(doc, paragraphs)

    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)


if __name__ == "__main__":
    main()
