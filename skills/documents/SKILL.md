---
name: Documents
description: Read, create and change PDF, Word, Excel and PowerPoint files. Use whenever a task involves a .pdf, .docx, .xlsx, .pptx, .doc, .rtf, .odt or .html file, such as a paper, a spec, a report, a spreadsheet or a slide deck, before trying to read it any other way. Also use when the user asks for a Word document, a spreadsheet, a slide deck or a PDF as the result, wants an existing file changed, wants PDFs merged, split, rotated or a PDF form filled in, or wants something he can send, print or open in Office.
---

# Documents

These files cannot be read directly. One script turns any of them into plain
text. Everything it needs is already set up, so do not create a Python
environment or install a library to read a document. If it says that
PyMuPDF or LibreOffice is missing, tell the user; do not install them yourself.

    python ~/.config/opencode/skills/documents/scripts/extract.py FILE

Write the command out in full, as above: it runs without a permission prompt
only in exactly this form.

It writes the text to a file and prints a summary: where the text is, how
long it is in lines and approximate tokens, and anything that did not come
through. The document's text is not printed, so a long paper does not land in
the conversation.

## Options

    extract.py paper.pdf --pages 3-12      # PDF only: just those pages
    extract.py report.docx --out ~/notes/sources/report.txt
    extract.py data.xlsx --max-rows 5000   # default is 2000 rows per sheet
    extract.py deck.pptx --head 20         # also print the first 20 lines

Without `--out` the text goes to a file in the temp directory, which does not
last. Use `--out` for a source you will come back to in a later session.

## Then: search, do not read it all

Look at the size in the summary first.

- Under about 5,000 tokens: read the file.
- Larger: search it (`grep -n "term" FILE`) and read the ranges you need. A
  30-page paper is around 15,000 tokens; five of them read whole is most of a
  session's working room.
- More than three documents for one question: give each to an `explore`
  sub-agent with the path of the extracted text (see the `research` skill).

## What the text looks like

| File | Markers in the text | What is lost |
|---|---|---|
| PDF | `===== page 4 of 30 =====` before each page | figures, table layout, anything in a scanned image |
| Word | headings as `#`, tables between `[table N]` and `[end table]` with cells joined by ` \| `, footnotes at the end | formatting, comments, tracked changes, images |
| Excel | `===== sheet: Name \| rows \| formula cells =====`, then one line per row: row number, then the cells, tab-separated from column A | formulas (you see the last saved value), charts, formatting |
| PowerPoint | `===== slide 3 of 12 =====`, then `[speaker notes]` if any | charts, images, layout |
| Web page | headings as `#` | scripts, styles; menus are included |

Cite by these markers: "page 14", "sheet Budget, row 7", "slide 3".

## Limits to be honest about

- The summary's `note:` line says when pages have no text layer. Those pages
  are scanned images and their text is missing from the output. Say so. Do
  not fill the gap from the title or from what such a document usually says.
- A `warning:` that almost no text came out means the same for the whole
  file. A saved web page that yields nothing is usually a block page, not the
  article.
- PDF text comes out in reading order as best the file allows. Two-column
  layouts and tables can interleave. If a number matters, read the lines
  around it and check that it belongs to the row you think it does.
- A spreadsheet's formula cells show the value from the last save. If the
  file was never opened and saved in Excel, they can be empty.
- Reading a file does not change it. To change one, see the next section.

## Creating and changing files

Three more scripts write files. Do not create a Python environment or
install a library for any of this. PDF work uses the PyMuPDF package, and
making a PDF or calculating spreadsheet formulas uses LibreOffice; if a
script says either is missing, tell the user.

| To | Command, written out in full |
|---|---|
| make a Word file | `python ~/.config/opencode/skills/documents/scripts/make.py docx SOURCE.md --out NAME.docx` |
| make a PDF | `python ~/.config/opencode/skills/documents/scripts/make.py pdf SOURCE.md --out NAME.pdf` |
| make a slide deck | `python ~/.config/opencode/skills/documents/scripts/make.py pptx SLIDES.md --out NAME.pptx` |
| make a spreadsheet | `python ~/.config/opencode/skills/documents/scripts/make.py xlsx DATA.csv --out NAME.xlsx` |
| change a Word, Excel or PowerPoint file | `python ~/.config/opencode/skills/documents/scripts/edit.py docx IN.docx --out OUT.docx …` |
| merge, split, rotate or fill in a PDF | `python ~/.config/opencode/skills/documents/scripts/pdftool.py merge A.pdf B.pdf --out ALL.pdf` |
| look at a page as a picture | `python ~/.config/opencode/skills/documents/scripts/pdftool.py render FILE --page 1` |

**Before the first of these in a session, read
`~/.config/opencode/skills/documents/creating.md`.** It has the options, what
the Markdown and CSV may contain, and what each command cannot do. Do not
guess options from this table.

Written out in full, these run without a permission prompt. None of them
replaces a file that exists, and none changes the file it reads: `edit.py`
and `pdftool.py` always write a new file to `--out`. To write over an
existing file add `--force`, which asks the user first; a new name is usually
better.

The steps are always the same.

1. Write the content as a file with the write tool: Markdown for a document
   or a deck, CSV or JSON for a spreadsheet. Put it next to where the result
   will go, or in `~/notes/drafts/` if the user gave no place. Keep it; it is the
   editable original.
2. Run the command.
3. Check the result. Read it back with `extract.py`: every heading present,
   table rows and columns in place, totals right. For anything where layout
   matters (a deck, a cover page, a chart, a filled form) also run
   `pdftool.py render` and look at the PNG with the read tool.
4. Tell the user the path of the file and of the source you made it from, and
   anything from the list below that applies.

## What this cannot do

- Record tracked changes or add comments. An edit is a plain change. Tracked
  changes and comments already in a file are kept.
- Restyle a document: change fonts, colours, margins or a template's design.
- Charts inside Word or PowerPoint, and images inside a spreadsheet. Use a
  picture of the chart instead (see the `diagrams` skill).
- Add, delete or reorder slides in an existing deck, or change its layout.
  Only its words can be changed. Make a new deck for anything more.
- Sign a PDF, add or remove a password, or edit the words on a PDF page.
- Read text in a scanned page (no OCR).
- These files have been opened in LibreOffice, not in Microsoft Office,
  which is not on this machine. If the user reports that Word or
  Excel shows something wrong, believe them.

Say which of these applies instead of producing something that only looks
like what was asked for.
