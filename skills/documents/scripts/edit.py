#!/usr/bin/env python3
"""Change an existing Word, Excel or PowerPoint file.

The original is never touched: the changed copy goes to --out. Everything
that is not named in the command (formatting, styles, comments, tracked
changes, charts, other sheets) is carried over byte for byte.

  edit.py docx IN.docx --out OUT.docx
          [--replace OLD NEW]...            every occurrence, in the body, headers, footers and notes
          [--delete-paragraph TEXT]...      remove each paragraph whose whole text is TEXT
          [--insert-after TEXT MORE.md]...  put the Markdown file's content after that paragraph
          [--append MORE.md]                put the Markdown file's content at the end

  edit.py pptx IN.pptx --out OUT.pptx --replace OLD NEW ...     slides and speaker notes

  edit.py xlsx IN.xlsx --out OUT.xlsx
          [--set "Sheet!B7=1200"]...        a number, text, TRUE/FALSE, or a formula: "B7==SUM(B2:B6)"; "B7=" empties it
          [--append-rows SHEET ROWS.csv]... add rows under the last row of that sheet
          [--add-sheet DATA.csv]...         add a new sheet named after the file

A --replace that matches nothing stops the whole command, so a typo cannot
pass silently. Add --force to write over an existing --out file.
"""
import argparse
import csv
import datetime
import os
import re
import shutil
import sys
import tempfile
import zipfile
from xml.sax.saxutils import escape, unescape

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make  # noqa: E402

ENT = {"&quot;": '"', "&apos;": "'"}


def fail(msg):
    sys.exit("edit.py: " + msg)


def norm(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def rewrite(src, out, changed, added=None, removed=()):
    """Copy the package, swapping the parts in `changed` and adding the ones in `added`."""
    tmp = out + ".part"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename in removed:
                continue
            data = changed.get(item.filename)
            if data is None:
                data = zin.read(item.filename)
            elif isinstance(data, str):
                data = data.encode("utf-8")
            zout.writestr(item, data)
        for name, data in (added or {}).items():
            if isinstance(data, str) and os.path.isfile(data):
                zout.write(data, name)
            else:
                zout.writestr(name, data)
    os.replace(tmp, out)


# ---------------------------------------------------------- text in runs

def tokens(p, t):
    return re.compile(rf"<{p}(?: [^>]*)?(/?)>|(</{p}>)|<{t}(?: [^>]*)?>(.*?)</{t}>", re.S)


def paragraphs(xml, p="w:p", t="w:t"):
    """[(start, end, text, [text-run matches])] for every paragraph, innermost first where nested."""
    out, stack = [], []
    for m in tokens(p, t).finditer(xml):
        if m.group(3) is not None:
            if stack:
                stack[-1][1].append(m)
        elif m.group(2):
            if stack:
                start, runs = stack.pop()
                out.append((start, m.end(), "".join(unescape(r.group(3), ENT) for r in runs), runs))
        elif m.group(1):
            out.append((m.start(), m.end(), "", []))
        else:
            stack.append((m.start(), []))
    return out


def replace_text(xml, pairs, counts, p="w:p", t="w:t"):
    """Replace text even where Word has split it across several runs. counts[i] += matches of pairs[i]."""
    edits = []
    for _, _, text, runs in paragraphs(xml, p, t):
        if not runs or not any(old in text for old, _ in pairs):
            continue
        texts = [unescape(r.group(3), ENT) for r in runs]
        for i, (old, new) in enumerate(pairs):
            full = "".join(texts)
            hits, pos = [], full.find(old)
            while pos >= 0:
                hits.append(pos)
                pos = full.find(old, pos + len(old))
            if not hits:
                continue
            counts[i] += len(hits)
            offs, n = [], 0
            for x in texts:
                offs.append(n)
                n += len(x)
            for s in reversed(hits):
                e = s + len(old)
                rs = max(k for k in range(len(texts)) if offs[k] <= s)
                re_ = max(k for k in range(len(texts)) if offs[k] < e)
                tail = texts[re_][e - offs[re_]:]
                if rs == re_:
                    texts[rs] = texts[rs][:s - offs[rs]] + new + tail
                else:
                    texts[rs] = texts[rs][:s - offs[rs]] + new
                    texts[re_] = tail
                    for k in range(rs + 1, re_):
                        texts[k] = ""
        for r, new_text in zip(runs, texts):
            if new_text != unescape(r.group(3), ENT):
                tag = f'<{t} xml:space="preserve">' if t == "w:t" else f"<{t}>"
                edits.append((r.start(), r.end(), f"{tag}{escape(new_text)}</{t}>"))
    for start, end, new in sorted(edits, reverse=True):
        xml = xml[:start] + new + xml[end:]
    return xml


def check_replacements(pairs, counts, kind):
    missing = [old for (old, _), n in zip(pairs, counts) if n == 0]
    if missing:
        fail("no match for " + ", ".join(repr(m) for m in missing) + f". Nothing was written. Extract the {kind}'s text and copy the "
             "wording exactly: curly quotes, dashes and non-breaking spaces differ from the ones you type.")


# -------------------------------------------------------------------- Word

def docx_fragment(md_path, doc_xml, styles_xml, n):
    """Markdown -> (body XML, relationships, media files) that can be dropped into this document."""
    if not os.path.isfile(md_path):
        fail(f"no such file: {md_path}")
    known = set(re.findall(r'w:styleId="([^"]+)"', styles_xml or ""))
    d = make.Docx(base=os.path.dirname(os.path.abspath(md_path)), portable=True, known_styles=known,
                  tag=f"e{n}{int(datetime.datetime.now().timestamp()) % 100000}")
    size = re.findall(r'<w:pgSz\b[^>]*\sw:w="(\d+)"', doc_xml)
    margin = re.findall(r"<w:pgMar\b[^>]*>", doc_xml)
    if size and margin:
        left, right = re.search(r'w:left="(\d+)"', margin[-1]), re.search(r'w:right="(\d+)"', margin[-1])
        if left and right:
            d.text_w = max(2880, int(size[-1]) - int(left.group(1)) - int(right.group(1)))
    blocks = make.parse(open(md_path, encoding="utf-8").read())
    if not blocks:
        fail(f"{md_path} is empty")
    d.add(blocks)
    rels = [(f"r{d.tag}Link{k}", "hyperlink", u, True) for k, u in enumerate(d.links, 1)]
    rels += [(f"r{d.tag}Img{k}", "image", "media/" + d.media_name(k)) for k in range(1, len(d.images) + 1)]
    media = {"word/media/" + d.media_name(k): path for k, (path, _) in enumerate(d.images, 1)}
    return "".join(d.body), rels, media, {e for _, e in d.images}, d.counts


def edit_docx(src, out, a):
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        if "word/document.xml" not in names:
            fail(f"{src} is not a Word document")
        doc = z.read("word/document.xml").decode("utf-8")
        styles = z.read("word/styles.xml").decode("utf-8") if "word/styles.xml" in names else ""
        others = {n: z.read(n).decode("utf-8") for n in names
                  if re.fullmatch(r"word/(header\d*|footer\d*|footnotes|endnotes)\.xml", n)}
        rels_name = "word/_rels/document.xml.rels"
        rels = z.read(rels_name).decode("utf-8") if rels_name in names else make.rels_xml([])
        types = z.read("[Content_Types].xml").decode("utf-8")
    changed, added, report = {}, {}, []
    pairs = [tuple(p) for p in a.replace or ()]
    if pairs:
        counts = [0] * len(pairs)
        doc = replace_text(doc, pairs, counts)
        for n in others:
            new = replace_text(others[n], pairs, counts)
            if new != others[n]:
                changed[n] = new
        check_replacements(pairs, counts, "document")
        report += [f"replaced {old!r} with {new!r}: {n} time{'s' if n != 1 else ''}" for (old, new), n in zip(pairs, counts)]
    for target in a.delete_paragraph or ():
        hits = [(s, e) for s, e, text, _ in paragraphs(doc) if norm(text) == norm(target)]
        if not hits:
            fail(f"no paragraph whose whole text is {target!r}. Nothing was written.")
        for s, e in sorted(hits, reverse=True):
            alone = re.search(r"(</w:tcPr>|<w:tc>)\s*$", doc[:s]) and doc[e:].lstrip().startswith("</w:tc>")
            doc = doc[:s] + ("<w:p/>" if alone else "") + doc[e:]
        report.append(f"deleted {len(hits)} paragraph{'s' if len(hits) != 1 else ''} reading {target!r}")
    inserts = [(t, f) for t, f in a.insert_after or ()] + ([(None, a.append)] if a.append else [])
    new_rels, exts = [], set()
    for n, (target, md) in enumerate(inserts, 1):
        body, r, media, e, counts = docx_fragment(os.path.expanduser(md), doc, styles, n)
        if target is None:
            at = doc.rfind("<w:sectPr")
            end = doc.rfind("</w:body>")
            if end < 0:
                fail("the document has no body")
            if at < 0 or "</w:p>" in doc[at:end]:
                at = end
            where = "at the end"
        else:
            paras = paragraphs(doc)
            hits = [p for p in paras if norm(p[2]) == norm(target)] or [p for p in paras if norm(target) in norm(p[2])]
            if not hits:
                fail(f"no paragraph reading {target!r}. Nothing was written.")
            if len(hits) > 1 and norm(hits[0][2]) != norm(target):
                fail(f"{len(hits)} paragraphs contain {target!r}. Give the whole text of the one you mean.")
            at, where = hits[0][1], f"after {hits[0][2][:50]!r}"
        doc = doc[:at] + body + doc[at:]
        new_rels += r
        added.update(media)
        exts |= e
        report.append(f"inserted {', '.join(f'{v} {k}' for k, v in counts.items() if v)} {where}")
    if not report:
        fail("nothing to do. Give --replace, --delete-paragraph, --insert-after or --append.")
    changed["word/document.xml"] = doc
    if new_rels:
        extra = make.rels_xml(new_rels)
        extra = extra[extra.index("<Relationship "):extra.rindex("</Relationships>")]
        changed[rels_name] = rels.replace("</Relationships>", extra + "</Relationships>")
        if rels_name not in names:
            added[rels_name] = changed.pop(rels_name)
    for ext in exts:
        if not re.search(rf'Extension="{ext}"', types, re.I):
            types = re.sub(r"(<Types\b[^>]*>)", rf'\1<Default Extension="{ext}" ContentType="image/{ext}"/>', types, count=1)
            changed["[Content_Types].xml"] = types
    rewrite(src, out, changed, added)
    return report


def edit_pptx(src, out, a):
    pairs = [tuple(p) for p in a.replace or ()]
    if not pairs:
        fail("nothing to do. Give --replace OLD NEW.")
    counts, changed, where = [0] * len(pairs), {}, []
    with zipfile.ZipFile(src) as z:
        parts = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/(slides|notesSlides)/\w+\.xml", n)),
                       key=lambda n: (n.split("/")[1], int(re.search(r"(\d+)\.xml", n).group(1))))
        if not parts:
            fail(f"{src} is not a PowerPoint file")
        for n in parts:
            xml = z.read(n).decode("utf-8")
            before = sum(counts)
            new = replace_text(xml, pairs, counts, "a:p", "a:t")
            if new != xml:
                changed[n] = new
                kind = "notes of slide" if "notesSlides" in n else "slide"
                number = re.search(r"(\d+)\.xml", n).group(1)
    where.append(f"{kind} {number} ({sum(counts) - before})")
    check_replacements(pairs, counts, "deck")
    rewrite(src, out, changed)
    return [f"replaced {old!r} with {new!r}: {n} time{'s' if n != 1 else ''}" for (old, new), n in zip(pairs, counts)] + ["in " + ", ".join(where)]


# ------------------------------------------------------------------- Excel

CELL = re.compile(r"^([A-Za-z]{1,3})(\d+)$")


def date_styles(styles_xml):
    custom = dict(re.findall(r'<numFmt\b[^>]*numFmtId="(\d+)"[^>]*formatCode="([^"]*)"', styles_xml))
    block = re.search(r"<cellXfs\b.*?</cellXfs>", styles_xml, re.S)
    out = set()
    for k, xf in enumerate(re.findall(r"<xf\b[^>]*>", block.group(0)) if block else ()):
        fid = (re.search(r'numFmtId="(\d+)"', xf) or [None, "0"])[1]
        code = re.sub(r'&quot;.*?&quot;|\[[^\]]*\]|\\.', "", custom.get(fid, "")).lower()
        if fid in ("14", "15", "16", "17", "22") or (re.search(r"[ymd]", code) and not re.search(r"[0#]", code)):
            out.add(str(k))
    return out


def find_row(xml, n):
    return re.search(rf'<row\b(?=[^>]*\sr="{n}")[^>]*?(?:/>|>(.*?)</row>)', xml, re.S)


def find_cell(row_xml, ref):
    return re.search(rf'<c\b(?=[^>]*\sr="{ref}")([^>]*?)(?:/>|>(.*?)</c>)', row_xml, re.S)


def set_cell(xml, ref, value, dates):
    """Return the sheet XML with one cell set. Keeps the cell's style; a new cell takes the style of the cell above."""
    m = CELL.match(ref)
    col, n = m.group(1).upper(), int(m.group(2))
    ref = f"{col}{n}"
    xml = xml.replace("<sheetData/>", "<sheetData></sheetData>")
    row = find_row(xml, n)
    if row is None:
        later = [r for r in re.finditer(r'<row\b[^>]*\sr="(\d+)"', xml) if int(r.group(1)) > n]
        at = later[0].start() if later else xml.index("</sheetData>")
        xml = xml[:at] + f'<row r="{n}"></row>' + xml[at:]
        row = find_row(xml, n)
    elif row.group(0).endswith("/>"):
        xml = xml[:row.end() - 2] + "></row>" + xml[row.end():]
        row = find_row(xml, n)
    row_xml = row.group(0)
    cell = find_cell(row_xml, ref)
    style, was_shared = None, False
    if cell is not None:
        s = re.search(r'\ss="(\d+)"', cell.group(1))
        style = s.group(1) if s else None
        was_shared = 't="shared"' in (cell.group(2) or "") and "ref=" in (cell.group(2) or "")
    elif n > 1:
        above = find_row(xml, n - 1)
        up = find_cell(above.group(0), f"{col}{n - 1}") if above else None
        s = re.search(r'\ss="(\d+)"', up.group(1)) if up else None
        style = s.group(1) if s else None
    val = value
    if isinstance(val, str) and val.strip().upper() in ("TRUE", "FALSE"):
        val = val.strip().upper() == "TRUE"
    is_date = isinstance(val, str) and make.ISO_DATE.fullmatch(val.strip()) and style in dates
    new, kind = make.typed_cell(ref, val, style, as_text=False)
    if kind == "date" and not is_date:
        new, kind = make.typed_cell(ref, val, style, as_text=True)
    if cell is not None:
        row_new = row_xml[:cell.start()] + new + row_xml[cell.end():]
    else:
        later = [c for c in re.finditer(r'<c\b[^>]*\sr="([A-Z]+)\d+"', row_xml) if make.col_index(c.group(1)) > make.col_index(col)]
        at = later[0].start() if later else row_xml.rindex("</row>")
        row_new = row_xml[:at] + new + row_xml[at:]
    return xml[:row.start()] + row_new + xml[row.end():], kind, was_shared


def edit_xlsx(src, out, a):
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        if "xl/workbook.xml" not in names:
            fail(f"{src} is not an Excel workbook")
        sheets = make.sheet_parts(z)
        book = z.read("xl/workbook.xml").decode("utf-8")
        rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        types = z.read("[Content_Types].xml").decode("utf-8")
        dates = date_styles(z.read("xl/styles.xml").decode("utf-8")) if "xl/styles.xml" in names else set()
        xml = {part: z.read(part).decode("utf-8") for _, part in sheets if part in names}
    by_name = {n.lower(): p for n, p in sheets}
    added, report, touched = {}, [], set()

    def part_for(name, flag):
        if name is None:
            return sheets[0][1], sheets[0][0]
        key = name.strip().strip("'").lower()
        if key not in by_name:
            fail(f'{flag}: no sheet named {name}. Sheets: {", ".join(n for n, _ in sheets)}')
        return by_name[key], next(n for n, _ in sheets if n.lower() == key)

    for spec in a.set or ():
        m = re.match(r"^(?:(.+)!)?\s*([A-Za-z]{1,3}\d+)\s*=(.*)$", spec, re.S)
        if not m:
            fail(f'--set "{spec}": write it as CELL=VALUE, for example "B7=1200" or "Costs!B7==SUM(B2:B6)"')
        part, sname = part_for(m.group(1), "--set")
        xml[part], kind, shared = set_cell(xml[part], m.group(2), m.group(3), dates)
        touched.add(part)
        report.append(f"{sname}!{m.group(2).upper()} = {m.group(3)!r} ({kind or 'emptied'})")
        if shared:
            report.append(f"warning: {m.group(2).upper()} was the first cell of a filled-down formula; the cells below it that copied it may now show errors")
    for sname, path in a.append_rows or ():
        part, sname = part_for(sname, "--append-rows")
        path = os.path.expanduser(path)
        if not os.path.isfile(path):
            fail(f"no such file: {path}")
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f, delimiter="\t" if path.lower().endswith(".tsv") else ","))
        last = max([int(r) for r in re.findall(r'<row\b[^>]*\sr="(\d+)"', xml[part])] or [0])
        for i, row in enumerate(rows, 1):
            for c, val in enumerate(row):
                if val != "":
                    xml[part], _, _ = set_cell(xml[part], f"{make.col_name(c)}{last + i}", val, dates)
        touched.add(part)
        report.append(f"{sname}: added {len(rows)} rows, {last + 1} to {last + len(rows)}")
    used = {n.lower() for n, _ in sheets}
    for path in a.add_sheet or ():
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(path):
            fail(f"no such file: {path}")
        for sname, rows in make.load_tables([path]):
            sname = make.sheet_name(sname, used)
            k = 1
            while f"xl/worksheets/sheet{k}.xml" in names or f"xl/worksheets/sheet{k}.xml" in added:
                k += 1
            body = ""
            for r, row in enumerate(rows, 1):
                cs = ""
                for c, val in enumerate(row):
                    cx, kind = make.typed_cell(f"{make.col_name(c)}{r}", val, 0)
                    if kind == "date":
                        cx, _ = make.typed_cell(f"{make.col_name(c)}{r}", val, 0, as_text=True)
                    cs += cx
                body += f'<row r="{r}">{cs}</row>'
            added[f"xl/worksheets/sheet{k}.xml"] = f"{make.XML}<worksheet {make.S_NS}><sheetData>{body}</sheetData></worksheet>"
            rid = f"rIdNew{k}"
            prefix = (re.search(r"<sheet\b[^>]*\s(\w+):id=", book) or [None, "r"])[1]
            sid = max([int(x) for x in re.findall(r'<sheet\b[^>]*sheetId="(\d+)"', book)] or [0]) + 1
            book = book.replace("</sheets>", f'<sheet name="{make.q(sname)}" sheetId="{sid}" {prefix}:id="{rid}"/></sheets>')
            rels = rels.replace("</Relationships>", f'<Relationship Id="{rid}" Type="{make.R_NS}/worksheet" Target="worksheets/sheet{k}.xml"/></Relationships>')
            types = types.replace("</Types>", f'<Override PartName="/xl/worksheets/sheet{k}.xml" ContentType="{make.OFFICE}.spreadsheetml.worksheet+xml"/></Types>')
            report.append(f"new sheet {sname}: {len(rows)} rows")
    if not report:
        fail("nothing to do. Give --set, --append-rows or --add-sheet.")
    # Formulas elsewhere depend on what changed: drop Excel's calculation order, ask for a recalculation,
    # then store fresh results so the file reads correctly even before anyone opens it.
    removed = [n for n in names if n == "xl/calcChain.xml"]
    types = re.sub(r'<Override\b[^>]*PartName="/xl/calcChain\.xml"[^>]*/>', "", types)
    rels = re.sub(r'<Relationship\b[^>]*Target="calcChain\.xml"[^>]*/>', "", rels)
    if "<calcPr" in book:
        if "fullCalcOnLoad" not in book:
            book = re.sub(r"<calcPr\b", '<calcPr fullCalcOnLoad="1"', book, count=1)
    else:
        spots = [book.find(t) for t in ("<oleSize", "<customWorkbookViews", "<pivotCaches", "<smartTagPr", "<smartTagTypes",
                                        "<webPublishing", "<fileRecoveryPr", "<webPublishObjects", "<extLst", "</workbook>")]
        at = min(x for x in spots if x >= 0)
        book = book[:at] + '<calcPr fullCalcOnLoad="1"/>' + book[at:]
    changed = dict(xml)
    changed.update({"xl/workbook.xml": book, "xl/_rels/workbook.xml.rels": rels, "[Content_Types].xml": types})
    tmp = tempfile.mkdtemp(prefix="edit-xlsx-")
    try:
        draft = os.path.join(tmp, "draft.xlsx")
        # stored results are stripped from the copy LibreOffice calculates, so nothing stale can survive
        blank = dict(changed)
        blank.update({part: make.inject_values(x, None)[0] for part, x in xml.items()})
        rewrite(src, draft, blank, added, removed)
        computed = make.computed_values(draft)
        values = {n.lower(): v for n, v in computed} if computed else None
        formulas, errors = 0, []
        for sname, part in sheets:
            if part not in xml:
                continue
            vals = values.get(sname.lower()) if values else None
            changed[part], n, errs = make.inject_values(xml[part], vals)
            formulas += n
            errors += [f"{sname}!{e}" for e in errs]
        for part in list(added):
            new_name = re.search(r'<sheet name="([^"]*)"[^>]*:id="rIdNew' + re.search(r"sheet(\d+)\.xml", part).group(1) + '"', book)
            vals = values.get(unescape(new_name.group(1), ENT).lower()) if (values and new_name) else None
            added[part], n, errs = make.inject_values(added[part], vals)
            formulas += n
        rewrite(src, out, changed, added, removed)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if formulas:
        report.append(f"{formulas} formula cells in the workbook " + ("recalculated and stored" if values else
                      "will calculate when the file is opened (LibreOffice was not available to do it now)"))
    if errors:
        report.append("warning: formulas showing an error: " + ", ".join(errors[:8]))
    return report


# -------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="kind", required=True)
    for kind in ("docx", "pptx", "xlsx"):
        p = sub.add_parser(kind)
        p.add_argument("source")
        p.add_argument("--out", required=True)
        p.add_argument("--force", action="store_true", help="replace an existing --out file")
        if kind != "xlsx":
            p.add_argument("--replace", nargs=2, action="append", metavar=("OLD", "NEW"))
        if kind == "docx":
            p.add_argument("--delete-paragraph", action="append", metavar="TEXT")
            p.add_argument("--insert-after", nargs=2, action="append", metavar=("TEXT", "MORE.md"))
            p.add_argument("--append", metavar="MORE.md")
        if kind == "xlsx":
            p.add_argument("--set", action="append", metavar="[SHEET!]CELL=VALUE")
            p.add_argument("--append-rows", nargs=2, action="append", metavar=("SHEET", "ROWS.csv"))
            p.add_argument("--add-sheet", action="append", metavar="DATA.csv")
    a = ap.parse_args()
    src = os.path.abspath(os.path.expanduser(a.source))
    if not os.path.isfile(src):
        fail(f"no such file: {a.source}")
    if not src.lower().endswith("." + a.kind):
        fail(f"{a.source} is not a .{a.kind} file")
    out = make.out_path(a.out, "." + a.kind, a.force, tool="edit.py")
    if os.path.exists(out) and os.path.samefile(src, out):
        fail("--out is the file being edited. Write the changed copy under a new name; the original stays as it was.")
    try:
        report = {"docx": edit_docx, "pptx": edit_pptx, "xlsx": edit_xlsx}[a.kind](src, out, a)
    except zipfile.BadZipFile:
        fail(f"{a.source} is not a readable .{a.kind} file")
    print(f"created: {out}")
    print(f"from:    {src} (unchanged)")
    for line in report:
        print(("" if line.startswith("warning:") else "change:  ") + line)
    print("check:   read the new file back with extract.py and confirm the changes before telling the user it is done.")


if __name__ == "__main__":
    main()
