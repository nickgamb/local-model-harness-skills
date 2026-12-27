# Creating and changing documents

Reference for the `documents` skill. Every command below is shown short; write
it out in full, starting `python ~/.config/opencode/skills/documents/scripts/`,
or it will ask for permission.

## Word and PDF from Markdown

    make.py docx SOURCE.md --out NAME.docx [layout options]
    make.py pdf  SOURCE.md --out NAME.pdf  [layout options]

The Markdown that carries over: `#` to `######` headings, paragraphs,
`**bold**`, `*italic*`, `` `code` ``, `[links](https://...)`, bullet and
numbered lists nested up to four deep, tables (with `:---`, `:---:`, `---:`
column alignment), fenced code blocks, `>` quotes, `---` rules, and:

- `![What it shows](chart.png)` on a line of its own: an image. PNG, JPEG or
  GIF on this machine, path relative to the Markdown file. Not SVG, not a web
  address. For a diagram, render the SVG to PNG first (`diagrams` skill).
- `\pagebreak` on a line of its own: start a new page.

What does not carry over: footnotes, raw HTML, task-list checkboxes. Say it
in words or a table.

A first-line `# Title` becomes the document title, or pass `--title`.

| Option | Effect |
|---|---|
| `--title T` `--subtitle S` `--author A` `--date D` | title block at the top |
| `--cover` | put that title block on a page of its own |
| `--toc` | contents list after the title, from the headings |
| `--page-numbers` | page number in the footer |
| `--header TEXT` `--footer TEXT` | running text at the top or bottom of every page |
| `--paper letter` or `a4` | default letter |
| `--landscape` | for wide tables |

Body text is Arial 11 with one inch margins. In a `.docx` the contents list
shows its page numbers once Word updates it; in a PDF they are already
filled in. Use the options a document of that kind would have: a one-page
memo needs none, a ten-page report wants `--toc --page-numbers`.

A PDF is laid out from the same Word document, so the two look alike. Make
the PDF from the `.md`, not from a `.docx` you just made, unless the user edited
the `.docx` in between.

    make.py pdf REPORT.docx --out REPORT.pdf     # also .xlsx .pptx .odt .rtf .html

PDF needs LibreOffice. If the script says it was not found, tell the user. Do
not install anything.

## Slide decks

    make.py pptx SLIDES.md --out NAME.pptx [--title T]

    # Quarterly review
    Platform team, December 2026

    ## Where we are
    - Three services moved
      - two with no downtime
    - One left

    Notes: Mention the outage on the 4th before anyone asks.

    ## Cost by month
    | Month | Cost |
    |---|---:|
    | Oct | 4,200 |

    ## The new layout
    ![Architecture](arch.png)
    - Text beside the picture

- `# Title` and the paragraphs under it are the title slide.
- Every `##` starts a slide; its text is the slide title.
- Under it: bullets (nested by indenting), numbered lists, paragraphs,
  tables, code, a quote, images. A picture with text on the same slide goes
  beside the text; alone it fills the slide.
- A paragraph starting `Notes:` begins the speaker notes for that slide.
- Slides are 16:9, dark text on white.

Write slides, not pages. A title that states the point ("Costs fell 18%"),
at most five bullets of a few words, one idea per slide. Detail goes in the
notes. If the command warns that a slide's text was shrunk or does not fit,
split the slide; do not accept it.

Always `pdftool.py render NAME.pptx --page N` and look at two or three
slides, including the fullest one.

## Spreadsheets

    make.py xlsx DATA.csv [MORE.csv ...] --out NAME.xlsx [options]

- One CSV (or TSV) file becomes one sheet, named after the file. Several
  files become several sheets.
- A JSON file can be a list of rows, a list of objects (keys become the
  header), or an object whose keys are sheet names.
- The first row is the header: bold, shaded, frozen. `--no-header` if the
  first row is data.
- A cell that starts with `=` is a formula, written the way Excel writes it:
  `=SUM(D2:D9)`, `=B2*C2`. Use formulas for totals and anything derived, so
  the sheet stays correct when the user changes a number. Rows count from 1 and
  the header is row 1.
- Numbers are stored as numbers. Text that only looks like a number with a
  leading zero (`007`, a postcode) stays text. A date written `2026-12-24`
  becomes a real date.

| Option | Effect |
|---|---|
| `--format "C:E=money"` | number format for columns. Names: `money` (1,234.50), `int` (1,234), `percent` (12.5%), `date`, `text`; or an Excel code such as `"0.00"`. For one sheet: `"Costs!C:E=money"`. Repeatable. |
| `--total-row` | mark the last row as the total: bold with a rule above it. You write that row yourself in the CSV, with `=SUM(...)` formulas. Name sheets to limit it: `--total-row Costs`. |
| `--chart "kind=bar x=A y=B,C title=Cost by month"` | a chart the user can edit in Excel. `kind` is `bar`, `line` or `pie`; `x` is the label column, `y` one or more value columns (a pie takes one); optional `sheet=Name` and `rows=2-13`. Repeatable. |

A percent column holds fractions: 0.125 shows as 12.5%.

One measure per chart: do not put columns with different units in one `y`.
At most eight columns in `y`.

The summary line says whether the formulas were calculated. Check the
calculated values with `extract.py`. A cell showing `#NAME?`, `#REF!` or
`Err:` is a formula you wrote wrong; fix the CSV and run it again.

There are no merged cells, cell colours, conditional formats or pictures in
sheets.

## Changing an existing file

    edit.py docx IN.docx --out OUT.docx
            [--replace "old words" "new words"]...
            [--delete-paragraph "the whole text of a paragraph"]...
            [--insert-after "the whole text of a paragraph" MORE.md]...
            [--append MORE.md]

    edit.py pptx IN.pptx --out OUT.pptx --replace "old" "new" ...

    edit.py xlsx IN.xlsx --out OUT.xlsx
            [--set "Sheet!B7=1200"]...
            [--append-rows SHEET ROWS.csv]...
            [--add-sheet DATA.csv]...

The original is never changed. Everything the command does not name is
carried over exactly: styles, fonts, headers, comments, tracked changes,
charts, other sheets.

First read the file with `extract.py` so that you quote its text exactly.

- `--replace` changes every occurrence, in the body, tables, headers, footers
  and notes (in a deck: slides and speaker notes). The new words take the
  formatting of the place they go. If the old words are not found, the whole
  command stops and writes nothing: check the exact wording, including
  curly quotes and dashes, and run it again.
- `--delete-paragraph` and `--insert-after` take the complete text of one
  paragraph or heading.
- `MORE.md` is Markdown as for a new document (headings, lists, tables,
  images). It is given plain formatting close to the document's own; it will
  not match an elaborate template exactly. Say so.
- `--set` takes a number, text, `TRUE`/`FALSE` or a formula. A formula has
  two equals signs: `"B7==SUM(B2:B6)"`. `"B7="` empties the cell. The cell
  keeps its format. Without `Sheet!` the first sheet is meant.
- `--append-rows` adds the CSV's rows under the last used row of that sheet,
  with no header row in the CSV. If the sheet ends in a total row, the new
  rows land under the total and the total does not include them: in that
  case use `--set` to rewrite the total's formula, or tell the user.
- After any change the formulas are calculated again. Charts keep the cell
  range they had; they do not grow with appended rows.

Afterwards read `OUT` back with `extract.py` and compare it with what was
asked. For a Word file or a deck, also render a page that changed.

Filling in someone's template is this: `--replace` each placeholder.

## PDF files

    pdftool.py info   FILE.pdf                       number of pages, page size, form fields, whether encrypted
    pdftool.py merge  A.pdf B.pdf C.pdf --out ALL.pdf
    pdftool.py pages  FILE.pdf --keep 1-3,7,5 --out PART.pdf
    pdftool.py rotate FILE.pdf --by 90 [--pages 2-4] --out TURNED.pdf
    pdftool.py images A.png B.jpg --out SCANS.pdf
    pdftool.py fields FORM.pdf
    pdftool.py fill   FORM.pdf --data VALUES.json --out FILLED.pdf
    pdftool.py render FILE [--page N] [--width 1400] [--out PAGE.png]

- `pages --keep` lists the pages of the result in order. It splits
  (`1-10`), drops (`1-4,6-20` leaves out page 5), reorders (`3,1,2`) and
  repeats. To split a file in two, run it twice.
- `rotate --by` takes 90, 180, 270 or -90, clockwise. Without `--pages` all
  pages turn.
- `images` makes one page per picture, in the order given.

**Forms.** Run `fields` first. It lists each field's name, kind, current
value and, for choices and radio buttons, the allowed values. Write a JSON
file with the write tool, `{"Field name": value}`: text for a text or choice
field, `true`/`false` for a checkbox, the option's value for a radio group.
Run `fill`. A name that is not in the form is an error, so nothing is
silently skipped. Then `render` each filled page and look: a value can be
stored and still be cut off in its box.

Fill in only what the user gave you. Leave a field empty and say so rather than
guess a date, a number or a tick. Signature fields cannot be filled; the user
signs it himself in a PDF reader.

If `fields` finds none, the PDF is a flat picture of a form, not a form.
Tell the user it has to be filled in by hand in a PDF reader.

**Looking.** `render` writes a PNG of one page of a PDF, Word, Excel or
PowerPoint file and prints its path; open it with the read tool. Without
`--out` the PNG goes to the temp directory, which is right for looking. If
the read tool does not show it as a picture, say that you checked the text
but could not look at the layout.
