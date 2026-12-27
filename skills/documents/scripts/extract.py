#!/usr/bin/env python3
"""Turn a document into plain text you can search and read in ranges.

  extract.py FILE [--pages 3-12] [--out PATH] [--max-rows N] [--head N]

Handles: .pdf  .docx  .xlsx/.xlsm  .pptx  .html/.htm  .doc/.rtf/.odt/.webarchive
Needs nothing installed: macOS's own PDF and text tools plus Python's standard
library. The text is written to a file; only a short summary is printed, so a
long document does not land in the conversation.
"""
import argparse
import hashlib
import html.parser
import os
import re
import subprocess
import sys
import tempfile
import datetime
import zipfile
import xml.etree.ElementTree as ET

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"

JXA_PDF = r"""
ObjC.import('PDFKit'); ObjC.import('Foundation');
function run(argv) {
  var doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  if (doc.isNil()) return 'ERR cannot open this file as a PDF';
  if (doc.isLocked) return 'ERR the PDF is password-protected';
  var n = doc.pageCount, first = Math.max(1, parseInt(argv[2])), last = Math.min(n, parseInt(argv[3]));
  var out = '', empty = 0;
  for (var i = first - 1; i < last; i++) {
    var s = doc.pageAtIndex(i).string, t = s.isNil() ? '' : ObjC.unwrap(s);
    if (t.replace(/\s/g, '').length < 20) empty++;
    out += '\n\n===== page ' + (i + 1) + ' of ' + n + ' =====\n' + t;
  }
  $(out).writeToFileAtomicallyEncodingError(argv[1], true, $.NSUTF8StringEncoding, null);
  return 'OK ' + n + ' ' + first + ' ' + last + ' ' + empty;
}
"""


def fail(msg):
    sys.exit("extract.py: " + msg)


def pdf(path, out, pages):
    first, last = pages or (1, 10 ** 6)
    if sys.platform != "darwin":                       # no macOS PDF engine here: use the PyMuPDF package
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import pdf_other
        try:
            n, a, b, empty = pdf_other.text(path, out, first, last)
        except pdf_other.PdfError as e:
            fail(str(e))
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(JXA_PDF)
        try:
            r = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", f.name, path, out, str(first), str(last)],
                               capture_output=True, text=True, timeout=600)
        finally:
            os.unlink(f.name)
        res = (r.stdout or "").strip()
        if not res.startswith("OK"):
            fail(res[4:] if res.startswith("ERR") else (r.stderr.strip() or "PDF extraction failed"))
        _, n, a, b, empty = res.split()
    note = f"{n} pages in the file; extracted pages {a}-{b}"
    if int(empty):
        note += (f". {empty} of those pages have no text layer (scanned images or figures): "
                 "their text is NOT in the output. Say so; do not guess what they contain")
    return note


def para_text(p):
    out = []
    for el in p.iter():
        if el.tag == W + "t":
            out.append(el.text or "")
        elif el.tag == W + "tab":
            out.append("\t")
        elif el.tag in (W + "br", W + "cr"):
            out.append("\n")
    return "".join(out)


def docx(path, out, _):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        notes = {}
        for name, label in (("word/footnotes.xml", "footnote"), ("word/endnotes.xml", "endnote")):
            if name in z.namelist():
                for fn in ET.fromstring(z.read(name)):
                    t = " ".join(para_text(p) for p in fn.iter(W + "p")).strip()
                    if t:
                        notes.setdefault(label, []).append(t)
    body = root.find(W + "body")
    lines, tables = [], 0
    for el in body:
        if el.tag == W + "p":
            text = para_text(el)
            style = el.find(f"{W}pPr/{W}pStyle")
            sval = style.get(W + "val", "") if style is not None else ""
            m = re.match(r"(?i)heading\s*(\d)", sval)
            if m and text.strip():
                text = "#" * int(m.group(1)) + " " + text.strip()
            elif sval.lower() == "title" and text.strip():
                text = "# " + text.strip()
            lines.append(text)
        elif el.tag == W + "tbl":
            tables += 1
            lines.append(f"[table {tables}]")
            for row in el.iter(W + "tr"):
                cells = [" ".join(para_text(p) for p in c.iter(W + "p")).strip() for c in row.findall(W + "tc")]
                lines.append(" | ".join(cells))
            lines.append("[end table]")
    for label, items in notes.items():
        lines.append(f"\n===== {label}s =====")
        lines += [f"[{i}] {t}" for i, t in enumerate(items, 1)]
    open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return f"{sum(1 for l in lines if l.strip())} non-empty lines, {tables} tables. Headings are marked with #"


def col_index(ref):
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def xlsx(path, out, _, max_rows=2000):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(S + "si"):
                shared.append("".join(t.text or "" for t in si.iter(S + "t")))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall(PR + "Relationship")}
        sheets = [(s.get("name"), rels.get(s.get(R + "id"))) for s in ET.fromstring(z.read("xl/workbook.xml")).iter(S + "sheet")]
        date_styles = set()                              # cell styles whose number format is a date
        if "xl/styles.xml" in names:
            st = ET.fromstring(z.read("xl/styles.xml"))
            custom = {n.get("numFmtId"): n.get("formatCode", "") for n in st.iter(S + "numFmt")}
            xfs = st.find(S + "cellXfs")
            for k, xf in enumerate(xfs.findall(S + "xf") if xfs is not None else ()):
                fid = xf.get("numFmtId", "0")
                code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", custom.get(fid, "")).lower()
                if fid in ("14", "15", "16", "17", "22") or (re.search(r"[ymd]", code) and not re.search(r"[0#]", code)):
                    date_styles.add(str(k))
        chunks, summary = [], []
        for name, target in sheets:
            target = target.lstrip("/")
            member = target if target.startswith("xl/") else "xl/" + target
            if member not in names:
                continue
            rows, total, formulas = [], 0, 0
            for row in ET.fromstring(z.read(member)).iter(S + "row"):
                total += 1
                if total > max_rows:
                    continue
                cells = {}
                for c in row.findall(S + "c"):
                    v, t = c.find(S + "v"), c.get("t")
                    f = c.find(S + "f")
                    if f is not None and (f.text or "").strip().upper() not in ("TRUE()", "FALSE()"):
                        formulas += 1
                    if t == "s" and v is not None:
                        val = shared[int(v.text)]
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(S + "t"))
                    elif t == "b" and v is not None:
                        val = "TRUE" if v.text == "1" else "FALSE"
                    elif t in (None, "n") and v is not None and c.get("s") in date_styles:
                        try:
                            day = datetime.datetime(1899, 12, 30) + datetime.timedelta(days=float(v.text))
                            val = day.strftime("%Y-%m-%d" if day.time() == datetime.time(0) else "%Y-%m-%d %H:%M")
                        except (ValueError, OverflowError):
                            val = v.text
                    else:
                        val = v.text if v is not None else ""
                    cells[col_index(c.get("r", "A"))] = (val or "").replace("\t", " ").replace("\n", " ")
                if cells:
                    width = max(cells) + 1
                    rows.append(f"{row.get('r', total)}\t" + "\t".join(cells.get(i, "") for i in range(width)))
            cut = f" (first {max_rows} shown; use --max-rows)" if total > max_rows else ""
            chunks.append(f"===== sheet: {name} | {total} rows{cut} | {formulas} formula cells =====\n"
                          "row\t(values, tab-separated by column A, B, C...)\n" + "\n".join(rows))
            summary.append(f"{name}: {total} rows")
    open(out, "w", encoding="utf-8").write("\n\n".join(chunks) + "\n")
    return ("sheets: " + "; ".join(summary) + ". Formula cells show their last saved value, not the formula")


def pptx(path, out, _):
    def num(n):
        return int(re.search(r"(\d+)\.xml$", n).group(1))
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=num)
        chunks = []
        for pos, n in enumerate(slides, 1):
            i = num(n)
            paras = ["".join(t.text or "" for t in p.iter(A + "t")) for p in ET.fromstring(z.read(n)).iter(A + "p")]
            text = "\n".join(p for p in paras if p.strip())
            note = ""
            nn = f"ppt/notesSlides/notesSlide{i}.xml"
            if nn in z.namelist():
                ps = ["".join(t.text or "" for t in p.iter(A + "t")) for p in ET.fromstring(z.read(nn)).iter(A + "p")]
                ps = [p for p in ps if p.strip() and not p.strip().isdigit()]
                if ps:
                    note = "\n[speaker notes]\n" + "\n".join(ps)
            chunks.append(f"===== slide {pos} of {len(slides)} =====\n{text}{note}")
    open(out, "w", encoding="utf-8").write("\n\n".join(chunks) + "\n")
    return f"{len(slides)} slides. Text only: charts and images are not described"


class Strip(html.parser.HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "blockquote", "pre", "table"}
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        if re.fullmatch(r"h[1-6]", tag) and not self.skip:
            self.out.append("#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def htm(path, out, _):
    p = Strip()
    p.feed(open(path, encoding="utf-8", errors="replace").read())
    text = re.sub(r"[ \t]+", " ", "".join(p.out))
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()
    open(out, "w", encoding="utf-8").write(text + "\n")
    return "page text only; navigation and menus are included, scripts and styles removed"


def textutil(path, out, _):
    if sys.platform != "darwin":                       # no textutil here: LibreOffice turns the file into text
        if path.lower().endswith(".webarchive"):
            fail(".webarchive is a Safari format that only a Mac can read")
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import make, shutil
        tmp = tempfile.mkdtemp(prefix="extract-")
        try:
            shutil.move(make.convert(path, "txt:Text (encoded):UTF8", tmp), out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return "converted with LibreOffice; formatting and tables are flattened"
    r = subprocess.run(["/usr/bin/textutil", "-convert", "txt", "-encoding", "UTF-8", "-output", out, path],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        fail(r.stderr.strip() or "textutil could not convert this file")
    return "converted with macOS textutil; formatting and tables are flattened"


KINDS = {".pdf": pdf, ".docx": docx, ".docm": docx, ".dotx": docx, ".xlsx": xlsx, ".xlsm": xlsx, ".pptx": pptx,
         ".html": htm, ".htm": htm, ".doc": textutil, ".rtf": textutil, ".odt": textutil, ".webarchive": textutil}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--pages", help="PDF only: a range such as 3-12, or one page")
    ap.add_argument("--out", help="where to write the text (default: a file in the temp directory)")
    ap.add_argument("--max-rows", type=int, default=2000, help="spreadsheets: rows per sheet (default 2000)")
    ap.add_argument("--head", type=int, default=0, help="also print the first N lines of the text")
    a = ap.parse_args()

    path = os.path.abspath(os.path.expanduser(a.file))
    if not os.path.isfile(path):
        fail(f"no such file: {a.file}")
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml"):
        fail(f"{ext} is already text. Search it with grep and read the range you need.")
    if ext not in KINDS:
        fail(f"cannot read {ext or 'this kind of'} files. Supported: " + " ".join(sorted(KINDS)))
    pages = None
    if a.pages:
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", a.pages)
        if not m or ext != ".pdf":
            fail("--pages takes a range such as 3-12 and applies to PDFs only")
        pages = (int(m.group(1)), int(m.group(2) or m.group(1)))
    if a.out:
        out = os.path.abspath(os.path.expanduser(a.out))
    else:
        d = os.path.join(tempfile.gettempdir(), "opencode-documents")
        os.makedirs(d, exist_ok=True)
        tag = hashlib.sha1(path.encode()).hexdigest()[:6]
        suffix = f".p{pages[0]}-{pages[1]}" if pages else ""
        out = os.path.join(d, f"{os.path.basename(path)}.{tag}{suffix}.txt")
    try:
        if ext in (".xlsx", ".xlsm"):
            note = xlsx(path, out, pages, a.max_rows)
        else:
            note = KINDS[ext](path, out, pages)
    except zipfile.BadZipFile:
        fail("the file is not a valid Office document (it may be an older format, encrypted, or damaged)")
    except KeyError as e:
        fail(f"the file is missing an expected part ({e}); it may be encrypted or damaged")

    text = open(out, encoding="utf-8", errors="replace").read()
    lines = text.count("\n")
    print(f"source: {path}")
    print(f"text:   {out}")
    print(f"size:   {lines} lines, {len(text):,} characters, roughly {len(text) // 4:,} tokens")
    print(f"note:   {note}")
    if len(text.strip()) < 50:
        print("warning: almost no text came out. Do not describe this document from its name; tell the user.")
    print("next:   search it (grep -n 'word' FILE) and read only the ranges you need.")
    if a.head:
        print("\n" + "\n".join(text.splitlines()[: a.head]))


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        pass
