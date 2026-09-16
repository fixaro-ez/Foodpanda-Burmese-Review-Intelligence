from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

PATH = r"C:\Users\Legion\OneDrive\Desktop\Selenium\group_roles_and_teacher_questions.docx"
NAVY = "17324D"
TEAL = "3D7F7D"
LIGHT = "F4F6F8"
WHITE = "FFFFFF"

def set_font(run, size=8.5, color=NAVY, bold=False):
    run.font.name = "Calibri"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold

def shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)

def margins(cell, top=70, start=100, bottom=70, end=100):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")

def cell_width(cell, width):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width))
    tc_w.set(qn("w:type"), "dxa")

def geometry(table, widths):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for i, cell in enumerate(row.cells):
            cell_width(cell, widths[i])
            margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

def repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    tr_pr.append(node)

def remove_paragraph(p):
    p._element.getparent().remove(p._element)

def add_table_after(paragraph, headers, rows, widths, member_column=False):
    table = doc.add_table(rows=1, cols=len(headers))
    geometry(table, widths)
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        shade(cell, NAVY)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.alignment = 1
        run = p.add_run(header)
        set_font(run, size=8.5, color=WHITE, bold=True)
    repeat_header(table.rows[0])
    for ridx, row_values in enumerate(rows):
        row = table.add_row()
        for i, value in enumerate(row_values):
            cell = row.cells[i]
            shade(cell, LIGHT if ridx % 2 else WHITE)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            run = p.add_run(value)
            set_font(run, size=8.2 if i != 0 else 8.4, color=NAVY, bold=(member_column and i == 0))
    paragraph._p.addnext(table._tbl)
    return table

doc = Document(PATH)
paragraphs = list(doc.paragraphs)
teacher_heading = next(p for p in paragraphs if p.text == "2. Teacher Question Bank")
shared_heading = next(p for p in paragraphs if p.text == "3. Shared Questions Every Member Should Prepare")
facts_heading = next(p for p in paragraphs if p.text == "4. Key Project Facts to Memorise")
member_start = next(p for p in paragraphs if p.text == "1. Aung Kaung Mon")

# Parse member question/answer pairs from the existing paragraphs.
member_names = ["Aung Kaung Mon", "Khant Khant Wadi Hlaing", "Mi Saung Wadi Zan", "Myo Thandar Htet", "Nway Yadanar Aung", "Yoon Nwe Htun"]
current = None
teacher_rows = []
between = False
for p in paragraphs:
    if p is member_start:
        between = True
    if not between or p is shared_heading:
        continue
    if p.text in [f"{i+1}. {name}" for i, name in enumerate(member_names)]:
        current = p.text.split(". ", 1)[1]
        continue
    if p.text.startswith("Answer points: "):
        continue
    if current and p.text and not p.text.startswith("Assigned role:") and not p.text.startswith("Core ownership:") and not p.text.startswith("—"):
        # The next paragraph is the answer paragraph.
        idx = paragraphs.index(p)
        if idx + 1 < len(paragraphs) and paragraphs[idx + 1].text.startswith("Answer points: "):
            answer = paragraphs[idx + 1].text.replace("Answer points: ", "", 1)
            teacher_rows.append((current, p.text, answer))

# Remove old member question paragraphs, headings and separators.
for p in paragraphs:
    if member_start._element in []:
        pass
    if p is member_start or (member_start._element.getparent() is not None and p._element.getprevious() is not None):
        pass
start_idx = paragraphs.index(member_start)
end_idx = paragraphs.index(shared_heading)
for p in paragraphs[start_idx:end_idx]:
    remove_paragraph(p)

# Re-find the general rule paragraph and insert the teacher table after it.
paragraphs_now = list(doc.paragraphs)
general_rule = next(p for p in paragraphs_now if p.text.startswith("General answering rule:"))
add_table_after(general_rule, ["Group member", "Likely teacher question", "Answer points"], teacher_rows, [1750, 3450, 4160], member_column=True)

# Parse and replace shared questions.
paragraphs = list(doc.paragraphs)
shared_heading = next(p for p in paragraphs if p.text == "3. Shared Questions Every Member Should Prepare")
facts_heading = next(p for p in paragraphs if p.text == "4. Key Project Facts to Memorise")
shared_rows = []
shared_idx = paragraphs.index(shared_heading)
facts_idx = paragraphs.index(facts_heading)
for i in range(shared_idx + 1, facts_idx):
    p = paragraphs[i]
    if p.text and not p.text.startswith("Answer points:"):
        if i + 1 < facts_idx and paragraphs[i + 1].text.startswith("Answer points: "):
            shared_rows.append((p.text, paragraphs[i + 1].text.replace("Answer points: ", "", 1)))
for p in paragraphs[shared_idx + 1:facts_idx]:
    remove_paragraph(p)

paragraphs_now = list(doc.paragraphs)
shared_heading = next(p for p in paragraphs_now if p.text == "3. Shared Questions Every Member Should Prepare")
add_table_after(shared_heading, ["Shared teacher question", "Answer points"], shared_rows, [3500, 5860])

doc.save(PATH)
print(PATH, "teacher_rows", len(teacher_rows), "shared_rows", len(shared_rows))

