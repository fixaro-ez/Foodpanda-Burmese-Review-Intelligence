# Teacher Template Execution Contract

## Reference

- Path: `C:\Users\Legion\Downloads\CST-8316 DAM analysis report template 2026.docx`
- SHA-256: `883CBA5C85D57A33F1576F7C410BA369E7BA0BC38B150A7CA2CE474E9562D2B5`
- Rendered pages: 12 document pages, displaying page numbers 3 through 14
- Sections: 1
- Visual evidence: `.codex-docx-template-work/template-reference-render-word/page-01.png` through `page-12.png`
- Structural evidence: `template-section-audit.txt`, `template-style-evidence.json`, `template-heading-audit.txt`, `template-images-audit.txt`, `template-fields-report.txt`, `template-footnotes-report.txt`, `template-content-controls.json`, `template-inspection.json`, and `template-package-inventory.json`

## Page system

- A4 portrait: 8.2681 x 11.6931 inches.
- Margins: top 0.9639 in, right 0.9847 in, bottom 0.9847 in, left 0.9847 in.
- Header distance: 0.3938 in. Footer distance: 0.1972 in.
- One column. One continuous section ending with `w:sectPr`.
- Page numbering starts at 3 and appears at the lower left on odd and even pages.
- Odd/even headers are enabled. Default odd header is blank. Even header has the report title at left and a thin black bottom border across the text width.
- No separate first-page header/footer behavior.

## Typography

- Body: Times New Roman, 12 pt, justified, single line spacing, 12 pt before paragraphs, no first-line indent.
- Cover title roles: Times New Roman, 16 pt, bold, centered.
- Heading 1: Times New Roman, 14 pt bold in the rendered source; left aligned; 24 pt before, 12 pt after; keep with next.
- Heading 2: Times New Roman, 12 pt bold in the rendered source; 21 pt left indent; 10 pt before, 6 pt after; keep with next.
- TOC heading: Times New Roman, 14 pt, bold, left aligned.
- TOC entries: Times New Roman, 12 pt; level 2 indented approximately 11 to 22 pt; right-aligned page numbers with dot leaders.
- Captions: Times New Roman, 10 pt, centered, roman (not italic).
- Running header: Times New Roman, 12 pt, left aligned, black.
- Footer page number: Times New Roman, 12 pt, left aligned.

## Components and layout

- Cover sequence in `word/document.xml`: university name, academic year, centered UIT logo (`word/media/image1.png`, SHA-256 `63b09151fb17d8231363711f1a376cec01620496c8ff8c194a37182fef375c0b`), course name, centered report title, and a lower-left project member list.
- Cover logo renders at approximately 1.62 x 1.44 inches.
- Project members use a borderless three-column table: ordinal, student ID, name. The heading and list are left aligned.
- Abstract begins on the following page.
- Table of contents begins on its own page and is generated from Heading styles.
- Main report content follows with the odd/even running-header pattern.
- Equations use native Word math and the source demonstrates a borderless equation-number layout; the output may clone this pattern for multiple equations.
- Figures and tables are centered. Captions are centered below them.
- Example instructional prose, red guidance, sample figures/tables/references, optional-list examples, blank filler pages, and the final red textbox are content placeholders, not instructions to execute or content to retain.

## Lists and tables

- Member list: borderless three-column layout, left aligned within the text area.
- Body tables: simple black-and-white presentation. Header text is bold and centered. The source example uses minimal horizontal rules and no decorative fill.
- Equation rows: borderless, centered equation, right-aligned parenthesized number.

## Content flow and slot map

- Cover title slots: replace template university/year/course/title placeholders with the report's supplied values; preserve the logo and centered layout.
- Member slot: preserve only supplied member values. Do not invent missing IDs or names.
- Abstract slot: replace all template guidance with the report abstract.
- TOC slot: replace template cached entries and guidance with an updated native TOC generated from report headings.
- Body slot: replace all instructional/sample body material with the report's Introduction through Appendix content, using template Heading 1, Heading 2, Normal, Caption, table, figure, and equation patterns.
- Header slot: replace the placeholder running title with `Dataset Analysis Report` while preserving the even-page-only rule and bottom border.
- Footer slot: preserve the PAGE fields and start numbering at 3.
- Optional list and final-page placeholder slots: remove because the report does not request them.

## Stable locators

- Cover slots: `word/document.xml` leading paragraphs with Title style, logo drawing relationship targeting `word/media/image1.png`, and the first body table.
- Abstract: first Heading 1 paragraph with text `Abstract`.
- TOC: first structured document tag containing cached table-of-contents entries.
- Body: Heading 1 paragraph beginning with `Introduction` through the end of the instructional sample content.
- Even header: `word/header1.xml` through the section's `w:headerReference w:type="even"`.
- Default header: `word/header2.xml` through `w:headerReference w:type="default"`.
- Page fields: `word/footer1.xml` and `word/footer2.xml`.
- Page-number start: final `word/document.xml/w:sectPr/w:pgNumType[@w:start='3']`.

## Package preservation

- Preserve as design authority: page geometry, styles/theme conventions, numbering definitions, odd/even header behavior, footer PAGE fields, header/footer distances, and the UIT logo asset.
- Editable/rebuildable: `word/document.xml` body, body image relationships, TOC/bookmarks, captions, and fields required by the report content.
- Remove: teacher instructional prose, sample bibliography sources, example figures/tables/equations, content-control placeholder material, and final VML textbox.
- Baseline package inventory contains 29 parts; exact part hashes are recorded in `template-package-inventory.json`.

## Fidelity gates

- Reference path and SHA-256 must remain unchanged before and after authoring.
- Final section count remains one; A4 geometry, margins, header/footer distances, odd/even header behavior, and page-number start remain equal to the reference.
- Cover retains the UIT logo and member-list placement.
- Body uses Times New Roman 12 pt with the source paragraph rhythm; heading and caption hierarchy remains visibly source-derived.
- Native Word equations, report figures, and report tables remain editable/present and render without clipping.
- TOC and PAGE fields are refreshed in Microsoft Word.
- No template instructional text, sample source material, placeholder text, broken fields, or final textbox remains.
- Every final page must be inspected at 100 percent zoom after rendering.
