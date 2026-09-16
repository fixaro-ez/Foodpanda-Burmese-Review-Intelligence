from __future__ import annotations

import sys
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


FONT = "Times New Roman"
BLACK = RGBColor(0, 0, 0)


def set_run_font(run, size=None, bold=None, italic=None, color=BLACK, name=FONT):
    run.font.name = name
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
        rfonts.set(qn(f"w:{key}"), name)


def format_runs(paragraph, **kwargs):
    for run in paragraph.runs:
        set_run_font(run, **kwargs)


def remove_paragraph(paragraph):
    element = paragraph._element
    element.getparent().remove(element)


def set_cell_margins(cell, top=60, start=80, bottom=60, end=80):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_edges(table, *, minimalist=False):
    tbl_pr = table._tbl.tblPr
    old = tbl_pr.first_child_found_in("w:tblBorders")
    if old is not None:
        tbl_pr.remove(old)
    borders = OxmlElement("w:tblBorders")
    if minimalist:
        values = {
            "top": ("single", "8", "000000"),
            "left": ("nil", "0", "auto"),
            "bottom": ("single", "8", "000000"),
            "right": ("nil", "0", "auto"),
            "insideH": ("single", "4", "D9D9D9"),
            "insideV": ("nil", "0", "auto"),
        }
    else:
        values = {edge: ("nil", "0", "auto") for edge in (
            "top", "left", "bottom", "right", "insideH", "insideV"
        )}
    for edge, (value, size, color) in values.items():
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), value)
        node.set(qn("w:sz"), size)
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)
        borders.append(node)
    tbl_pr.append(borders)


def clear_cell_fill(cell):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), "FFFFFF")
    shd.set(qn("w:val"), "clear")


def set_page_number_start(section, start=3):
    sect_pr = section._sectPr
    pg_num = sect_pr.find(qn("w:pgNumType"))
    if pg_num is None:
        pg_num = OxmlElement("w:pgNumType")
        sect_pr.append(pg_num)
    pg_num.set(qn("w:start"), str(start))


def set_paragraph_bottom_border(paragraph):
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = p_pr.find(qn("w:pBdr"))
    if p_bdr is None:
        p_bdr = OxmlElement("w:pBdr")
        p_pr.append(p_bdr)
    bottom = p_bdr.find(qn("w:bottom"))
    if bottom is None:
        bottom = OxmlElement("w:bottom")
        p_bdr.append(bottom)
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "4")
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), "000000")


def suppress_paragraph_numbering(paragraph):
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = p_pr.find(qn("w:numPr"))
    if num_pr is None:
        num_pr = OxmlElement("w:numPr")
        p_pr.append(num_pr)
    num_id = num_pr.find(qn("w:numId"))
    if num_id is None:
        num_id = OxmlElement("w:numId")
        num_pr.append(num_id)
    num_id.set(qn("w:val"), "0")


def configure_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(12)
    normal.font.color.rgb = BLACK
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.space_before = Pt(12)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.0
    normal.paragraph_format.first_line_indent = Pt(0)

    title = doc.styles["Title"]
    title.font.name = FONT
    title.font.size = Pt(16)
    title.font.bold = True
    title.font.color.rgb = BLACK
    title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(0)

    h1 = doc.styles["Heading 1"]
    h1.font.name = FONT
    h1.font.size = Pt(14)
    h1.font.bold = True
    h1.font.color.rgb = BLACK
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h1.paragraph_format.left_indent = Pt(0)
    h1.paragraph_format.space_before = Pt(24)
    h1.paragraph_format.space_after = Pt(12)
    h1.paragraph_format.keep_with_next = True

    h2 = doc.styles["Heading 2"]
    h2.font.name = FONT
    h2.font.size = Pt(12)
    h2.font.bold = True
    h2.font.color.rgb = BLACK
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h2.paragraph_format.left_indent = Pt(21)
    h2.paragraph_format.space_before = Pt(10)
    h2.paragraph_format.space_after = Pt(6)
    h2.paragraph_format.keep_with_next = True

    caption = doc.styles["Caption"]
    caption.font.name = FONT
    caption.font.size = Pt(10)
    caption.font.bold = False
    caption.font.italic = False
    caption.font.color.rgb = BLACK
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_before = Pt(0)
    caption.paragraph_format.space_after = Pt(0)

    for name, left in (("toc 1", 0), ("toc 2", 22), ("toc 3", 36)):
        if name in doc.styles:
            style = doc.styles[name]
            style.font.name = FONT
            style.font.size = Pt(12)
            style.font.bold = False
            style.font.color.rgb = BLACK
            style.paragraph_format.left_indent = Pt(left)
            style.paragraph_format.space_before = Pt(0)
            style.paragraph_format.space_after = Pt(0)
            style.paragraph_format.line_spacing = 1.0

    for name in ("TOC Heading", "TOC Heading1"):
        if name in doc.styles:
            style = doc.styles[name]
            style.font.name = FONT
            style.font.size = Pt(14)
            style.font.bold = True
            style.font.color.rgb = BLACK
            style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            style.paragraph_format.space_before = Pt(0)
            style.paragraph_format.space_after = Pt(12)


def configure_page_system(doc):
    doc.settings.odd_and_even_pages_header_footer = True
    section = doc.sections[0]
    section.page_width = Inches(8.2680555556)
    section.page_height = Inches(11.6930555556)
    section.top_margin = Inches(0.9638888889)
    section.right_margin = Inches(0.9847222222)
    section.bottom_margin = Inches(0.9847222222)
    section.left_margin = Inches(0.9847222222)
    section.header_distance = Inches(0.39375)
    section.footer_distance = Inches(0.1972222222)
    section.different_first_page_header_footer = False
    set_page_number_start(section, 3)

    odd_header = section.header
    odd_p = odd_header.paragraphs[0]
    odd_p.text = ""

    even_header = section.even_page_header
    even_p = even_header.paragraphs[0]
    even_p.text = "Dataset Analysis Report"
    even_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    even_p.paragraph_format.space_before = Pt(0)
    even_p.paragraph_format.space_after = Pt(0)
    set_paragraph_bottom_border(even_p)
    format_runs(even_p, size=12, bold=False, italic=False)

    for footer in (section.footer, section.even_page_footer):
        for p in footer.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            for run in p.runs:
                set_run_font(run, size=12, bold=False, italic=False)


def configure_cover(doc, logo_path):
    paragraphs = list(doc.paragraphs)
    university = next(p for p in paragraphs if p.text == "University of Information Technology")
    year = next(p for p in paragraphs if p.text == "2025-2026 Academic Year")
    course = next(p for p in paragraphs if p.text == "CST-8316 Data Analysis and Management")
    main_title = next(p for p in paragraphs if p.text == "Dataset Analysis Report")
    subtitle = next(p for p in paragraphs if p.text == "Foodpanda Review Dataset Analysis")
    source_line = next(p for p in paragraphs if p.text.startswith("Dataset source:"))
    date_line = next(p for p in paragraphs if p.text.startswith("Analysis date:"))
    first_break = next(p for p in paragraphs if p._p.xpath('.//w:br[@w:type="page"]'))
    member_heading = next(p for p in paragraphs if p.text == "Project Member List")
    member_note = next(p for p in paragraphs if p.text.startswith("Member details were not supplied"))
    second_break = next(
        p for p in paragraphs[paragraphs.index(first_break) + 1:]
        if p._p.xpath('.//w:br[@w:type="page"]')
    )

    remove_paragraph(source_line)
    remove_paragraph(date_line)

    logo_p = course.insert_paragraph_before()
    logo_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    logo_p.paragraph_format.space_before = Pt(0)
    logo_p.paragraph_format.space_after = Pt(36)
    logo_p.add_run().add_picture(str(logo_path), width=Inches(1.62), height=Inches(1.44))

    cover_specs = (
        (university, 16, 28, 12),
        (year, 16, 0, 34),
        (course, 16, 0, 30),
        (main_title, 16, 0, 6),
        (subtitle, 14, 0, 0),
    )
    for p, size, before, after in cover_specs:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        p.paragraph_format.line_spacing = 1.0
        format_runs(p, size=size, bold=True, italic=False)
    main_title.style = doc.styles["Title"]

    member_heading.style = doc.styles["Normal"]
    member_heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    member_heading.paragraph_format.space_before = Pt(140)
    member_heading.paragraph_format.space_after = Pt(8)
    member_heading.paragraph_format.keep_with_next = True
    format_runs(member_heading, size=12, bold=True, italic=False)
    first_break._p.addprevious(member_heading._p)

    member_table = doc.tables[0]
    if len(member_table.rows) > 1:
        header_row = member_table.rows[0]._tr
        header_row.getparent().remove(header_row)
    member_table.alignment = WD_TABLE_ALIGNMENT.LEFT
    member_table.autofit = False
    widths = (Inches(0.55), Inches(1.65), Inches(3.35))
    for row in member_table.rows:
        for idx, cell in enumerate(row.cells):
            cell.width = widths[idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell, top=30, bottom=30, start=0, end=100)
            clear_cell_fill(cell)
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                format_runs(p, size=12, bold=False, italic=False)
    set_table_edges(member_table, minimalist=False)
    member_table._tbl.getparent().remove(member_table._tbl)
    first_break._p.addprevious(member_table._tbl)

    # Remove the now-obsolete separate member page content and its page break.
    for p in (member_note, second_break):
        remove_paragraph(p)
    for p in list(doc.paragraphs):
        if not p.text and p._p.getparent() is not None:
            # Remove the blank that immediately followed the member heading.
            previous = p._p.getprevious()
            following = p._p.getnext()
            if previous is member_heading._p or following is second_break._p:
                remove_paragraph(p)


def configure_equation_table(doc):
    equation_table = next(
        table for table in doc.tables
        if any("Equations used in dataset analysis" in cell.text for row in table.rows for cell in row.cells)
    )
    equation_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    equation_table.autofit = False
    if len(equation_table.columns) == 2:
        equation_table.add_column(Inches(0.45))

    title_cell = equation_table.cell(0, 0)
    title_cell = title_cell.merge(equation_table.cell(0, 2))
    title_p = title_cell.paragraphs[0]
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(8)
    format_runs(title_p, size=12, bold=True, italic=False)

    widths = (Inches(2.45), Inches(3.20), Inches(0.50))
    for row_idx, row in enumerate(equation_table.rows[1:], start=1):
        for col_idx, cell in enumerate(row.cells):
            cell.width = widths[col_idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell, top=45, bottom=45, start=40, end=40)
            clear_cell_fill(cell)
            for p in cell.paragraphs:
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
        row.cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
        row.cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        number_p = row.cells[2].paragraphs[0]
        number_p.text = f"({row_idx})"
        number_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        format_runs(number_p, size=12, bold=False, italic=False)
    set_table_edges(equation_table, minimalist=False)


def configure_heading_numbering(doc):
    for p in doc.paragraphs:
        style = p.style.name if p.style else ""
        if style == "Heading 1":
            if p.text == "Abstract" or p.text == "References" or p.text.startswith("Appendix "):
                suppress_paragraph_numbering(p)
                continue
            cleaned = re.sub(r"^\d+\s+", "", p.text)
            if cleaned != p.text:
                p.text = cleaned
        elif style == "Heading 2":
            cleaned = re.sub(r"^\d+\.\d+\s+", "", p.text)
            if cleaned != p.text:
                p.text = cleaned


def configure_body(doc):
    cover_text = {
        "University of Information Technology",
        "2025-2026 Academic Year",
        "CST-8316 Data Analysis and Management",
        "Dataset Analysis Report",
        "Foodpanda Review Dataset Analysis",
        "Project Member List",
    }
    for p in doc.paragraphs:
        if p.text in cover_text or not p.text.strip():
            continue
        style = p.style.name if p.style else ""
        if style == "Normal":
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.space_before = Pt(12)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            format_runs(p, size=12, bold=None, italic=None, color=BLACK)
        elif style == "Heading 1":
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.left_indent = Pt(0)
            p.paragraph_format.space_before = Pt(24)
            p.paragraph_format.space_after = Pt(12)
            format_runs(p, size=14, bold=True, italic=False, color=BLACK)
        elif style == "Heading 2":
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.left_indent = Pt(21)
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(6)
            format_runs(p, size=12, bold=True, italic=False, color=BLACK)
        elif style == "Caption":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            format_runs(p, size=10, bold=False, italic=False, color=BLACK)

    toc_heading = next(p for p in doc.paragraphs if p.text == "Table of Contents")
    toc_heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    toc_heading.paragraph_format.space_before = Pt(0)
    toc_heading.paragraph_format.space_after = Pt(12)
    format_runs(toc_heading, size=14, bold=True, italic=False, color=BLACK)

    for table in doc.tables:
        text = " ".join(cell.text for row in table.rows for cell in row.cells)
        if "Equations used in dataset analysis" in text or "Not provided" in text:
            continue
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        set_table_edges(table, minimalist=True)
        for row_idx, row in enumerate(table.rows):
            for cell in row.cells:
                clear_cell_fill(cell)
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                set_cell_margins(cell, top=70, bottom=70, start=75, end=75)
                for p in cell.paragraphs:
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.line_spacing = 1.0
                    format_runs(p, size=10.5, bold=(True if row_idx == 0 else None), italic=False)
                    if row_idx == 0:
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def remove_template_only_objects(doc):
    """Remove the teacher template's off-page instructional textbox.

    The textbox is stored as AlternateContent inside a normal run, so deleting
    visible body paragraphs alone does not remove it from the DOCX package.
    """
    template_markers = (
        "Forsider_Bachelor_engelsk.docx",
        "Remove this textbox before printing and pdf-export!",
    )
    for run_element in list(doc.element.body.iter(qn("w:r"))):
        embedded_text = "".join(
            node.text or "" for node in run_element.iter(qn("w:t"))
        )
        if any(marker in embedded_text for marker in template_markers):
            parent = run_element.getparent()
            if parent is not None:
                parent.remove(run_element)


def main():
    source = Path(sys.argv[1])
    logo = Path(sys.argv[2])
    output = Path(sys.argv[3])
    doc = Document(source)

    configure_styles(doc)
    configure_page_system(doc)
    configure_cover(doc, logo)
    configure_heading_numbering(doc)
    configure_equation_table(doc)
    configure_body(doc)
    remove_template_only_objects(doc)

    doc.core_properties.title = "Dataset Analysis Report"
    doc.core_properties.subject = "Foodpanda Review Dataset Analysis"
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)


if __name__ == "__main__":
    main()
