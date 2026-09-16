from docx import Document

path = r"C:\Users\Legion\OneDrive\Desktop\Selenium\group_roles_and_teacher_questions.docx"
doc = Document(path)
teacher_table = doc.tables[1]
# Keep the header plus the 24 member-specific questions.
while len(teacher_table.rows) > 25:
    teacher_table._tbl.remove(teacher_table.rows[-1]._tr)
doc.save(path)
print(path, "teacher_rows", len(teacher_table.rows))

