#!/usr/bin/env python3
"""Work on PDF files. On a Mac this uses the PDF engine built into macOS; elsewhere the PyMuPDF package.

  pdftool.py info   FILE.pdf
  pdftool.py merge  A.pdf B.pdf [C.pdf ...] --out ALL.pdf
  pdftool.py pages  FILE.pdf --keep 1-3,7,5 --out PART.pdf     (keep, drop, reorder or repeat pages)
  pdftool.py rotate FILE.pdf --by 90 [--pages 2-4] --out TURNED.pdf
  pdftool.py images A.png B.jpg [...] --out SCANS.pdf           (one image per page)
  pdftool.py fields FORM.pdf                                    (list the form's fields)
  pdftool.py fill   FORM.pdf --data VALUES.json --out FILLED.pdf
  pdftool.py render FILE [--page N] [--width 1400] [--out PAGE.png]

render also takes .docx, .pptx and .xlsx (it makes a temporary PDF first) and
writes a PNG picture of one page, so the layout can be looked at.

Every command that writes a file refuses to replace an existing one unless
--force is given. The input file is never changed.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))

JXA = r"""
ObjC.import('Foundation'); ObjC.import('Quartz'); ObjC.import('AppKit');
function str(x) { return (x === undefined || x === null || (x.isNil && x.isNil())) ? null : ObjC.unwrap(x); }
function open(p) {
  var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(p));
  if (d.isNil()) throw new Error('cannot open ' + p + ' as a PDF');
  if (d.isLocked) throw new Error(p + ' is password-protected');
  return d;
}
function save(doc, out) {
  if (!doc.writeToFile(out)) throw new Error('could not write ' + out);
  return Number(doc.pageCount);
}
function widgets(doc) {
  var out = [];
  for (var i = 0; i < doc.pageCount; i++) {
    var anns = doc.pageAtIndex(i).annotations;
    for (var j = 0; j < anns.count; j++) {
      var a = anns.objectAtIndex(j);
      if (str(a.type) === 'Widget') out.push([i + 1, a]);
    }
  }
  return out;
}
function describe(pair) {
  var a = pair[1], ft = str(a.widgetFieldType), o = {page: pair[0], name: str(a.fieldName)};
  if (ft === '/Btn') {
    var ct = Number(a.widgetControlType);
    o.type = ct === 2 ? 'checkbox' : ct === 1 ? 'radio' : 'button';
    o.on = Number(a.buttonWidgetState) === 1;
    o.on_value = str(a.buttonWidgetStateString);
  } else if (ft === '/Ch') {
    o.type = 'choice'; o.value = str(a.widgetStringValue); o.choices = [];
    var ch = a.choices;
    if (ch && !ch.isNil()) for (var k = 0; k < ch.count; k++) o.choices.push(str(ch.objectAtIndex(k)));
  } else if (ft === '/Sig') { o.type = 'signature';
  } else { o.type = 'text'; o.value = str(a.widgetStringValue); }
  return o;
}
function work(job) {
  var doc, out, i, n;
  if (job.cmd === 'info') {
    doc = open(job.input);
    var b = doc.pageCount ? doc.pageAtIndex(0).boundsForBox($.kPDFDisplayBoxMediaBox) : null;
    return {pages: Number(doc.pageCount), fields: widgets(doc).length, encrypted: !!doc.isEncrypted,
            width_pt: b ? Math.round(b.size.width) : null, height_pt: b ? Math.round(b.size.height) : null};
  }
  if (job.cmd === 'merge') {
    out = $.PDFDocument.alloc.init;
    job.inputs.forEach(function (p) {
      var d = open(p);
      for (var k = 0; k < d.pageCount; k++) out.insertPageAtIndex(d.pageAtIndex(k).copy, out.pageCount);
    });
    return {pages: save(out, job.out)};
  }
  if (job.cmd === 'pages') {
    doc = open(job.input); out = $.PDFDocument.alloc.init;
    job.keep.forEach(function (p) {
      if (p < 1 || p > doc.pageCount) throw new Error('page ' + p + ' is not in the file, which has ' + doc.pageCount + ' pages');
      out.insertPageAtIndex(doc.pageAtIndex(p - 1).copy, out.pageCount);
    });
    return {pages: save(out, job.out), source_pages: Number(doc.pageCount)};
  }
  if (job.cmd === 'rotate') {
    doc = open(job.input); n = 0;
    for (i = 0; i < doc.pageCount; i++) {
      if (job.pages && job.pages.indexOf(i + 1) < 0) continue;
      var pg = doc.pageAtIndex(i);
      pg.setRotation(((Number(pg.rotation) + job.by) % 360 + 360) % 360); n++;
    }
    return {pages: save(doc, job.out), rotated: n};
  }
  if (job.cmd === 'images') {
    out = $.PDFDocument.alloc.init;
    job.inputs.forEach(function (p) {
      var img = $.NSImage.alloc.initWithContentsOfFile(p);
      if (img.isNil()) throw new Error(p + ' is not an image this Mac can read');
      out.insertPageAtIndex($.PDFPage.alloc.initWithImage(img), out.pageCount);
    });
    return {pages: save(out, job.out)};
  }
  if (job.cmd === 'fields') { doc = open(job.input); return {fields: widgets(doc).map(describe)}; }
  if (job.cmd === 'fill') {
    doc = open(job.input);
    var ws = widgets(doc), used = {}, changed = 0;
    ws.forEach(function (pair) {
      var a = pair[1], name = str(a.fieldName), ft = str(a.widgetFieldType);
      if (name === null || !(name in job.data)) return;
      var v = job.data[name]; used[name] = true;
      if (ft === '/Sig') throw new Error('field ' + name + ' is a signature; it has to be signed by a person');
      if (ft === '/Btn') {
        var on;
        if (Number(a.widgetControlType) === 1) on = String(v) === str(a.buttonWidgetStateString);
        else on = (v === true || /^(true|yes|on|1|x)$/i.test(String(v)));
        a.setButtonWidgetState(on ? 1 : 0);
      } else { a.setWidgetStringValue($(v === null ? '' : String(v))); }
      changed++;
    });
    var missing = Object.keys(job.data).filter(function (k) { return !used[k]; });
    if (missing.length) throw new Error('no field named: ' + missing.join(', ') + '. Run "fields" to see the names.');
    return {pages: save(doc, job.out), filled: Object.keys(used).length, widgets: changed};
  }
  if (job.cmd === 'render') {
    doc = open(job.input);
    if (job.page < 1 || job.page > doc.pageCount) throw new Error('page ' + job.page + ' is not in the file, which has ' + doc.pageCount + ' pages');
    var page = doc.pageAtIndex(job.page - 1), box = page.boundsForBox($.kPDFDisplayBoxMediaBox);
    var w = box.size.width, h = box.size.height;
    if (Number(page.rotation) % 180 !== 0) { var t = w; w = h; h = t; }
    var H = Math.round(job.width * h / w);
    var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
      null, job.width, H, 8, 4, true, false, $.NSCalibratedRGBColorSpace, 0, 0);
    var ctx = $.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep);
    $.NSGraphicsContext.saveGraphicsState;
    $.NSGraphicsContext.setCurrentContext(ctx);
    $.NSColor.whiteColor.set;
    $.NSRectFill($.NSMakeRect(0, 0, job.width, H));
    var thumb = page.thumbnailOfSizeForBox($.NSMakeSize(job.width, H), $.kPDFDisplayBoxMediaBox);
    thumb.drawInRect($.NSMakeRect(0, 0, job.width, H));
    $.NSGraphicsContext.restoreGraphicsState;
    var png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({}));
    if (!png.writeToFileAtomically(job.out, true)) throw new Error('could not write ' + job.out);
    return {pages: Number(doc.pageCount), width: job.width, height: H};
  }
  throw new Error('unknown command ' + job.cmd);
}
function run(argv) {
  try { return JSON.stringify(work(JSON.parse(argv[0]))); }
  catch (e) { return JSON.stringify({error: String(e.message || e)}); }
}
"""


def fail(msg):
    sys.exit("pdftool.py: " + msg)


def jxa(job):
    if sys.platform != "darwin":                       # no macOS PDF engine here: use the PyMuPDF package
        import pdf_other
        try:
            return pdf_other.work(job)
        except pdf_other.PdfError as e:
            fail(str(e))
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(JXA)
    try:
        r = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", f.name, json.dumps(job)],
                           capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        fail("the PDF engine took longer than five minutes and was stopped")
    finally:
        os.unlink(f.name)
    try:
        res = json.loads(r.stdout.strip() or "null")
    except ValueError:
        res = None
    if not isinstance(res, dict):
        fail("the PDF engine failed: " + (r.stderr.strip() or r.stdout.strip() or "no output")[:300])
    if "error" in res:
        fail(res["error"])
    return res


def source(path, kinds=(".pdf",)):
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        fail(f"no such file: {path}")
    if kinds and not p.lower().endswith(kinds):
        fail(f"{path} is not a {' or '.join(kinds)} file")
    return p


def target(path, ext, force):
    out = os.path.abspath(os.path.expanduser(path))
    if not out.lower().endswith(ext):
        fail(f"--out must end in {ext}")
    if os.path.exists(out) and not force:
        fail(f"{path} already exists. Choose another name, or add --force to replace it.")
    if not os.path.isdir(os.path.dirname(out)):
        fail(f"the folder {os.path.dirname(out)} does not exist")
    return out


def page_list(spec):
    out = []
    for piece in spec.split(","):
        piece = piece.strip()
        if not piece:
            continue
        a, _, b = piece.partition("-")
        try:
            a, b = int(a), int(b or a)
        except ValueError:
            fail(f'"{spec}" is not a page list. Write pages like 1-3,7')
        out += list(range(a, b + 1)) if a <= b else list(range(a, b - 1, -1))
    if not out:
        fail("no pages given")
    return out


def done(out, lines):
    print(f"created: {out}")
    print(f"size:    {os.path.getsize(out):,} bytes")
    for line in lines:
        print(line)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info"); p.add_argument("input")
    p = sub.add_parser("fields"); p.add_argument("input")
    p = sub.add_parser("merge"); p.add_argument("inputs", nargs="+")
    p = sub.add_parser("images"); p.add_argument("inputs", nargs="+")
    p = sub.add_parser("pages"); p.add_argument("input"); p.add_argument("--keep", required=True)
    p = sub.add_parser("rotate"); p.add_argument("input"); p.add_argument("--by", type=int, required=True, choices=(90, 180, 270, -90)); p.add_argument("--pages")
    p = sub.add_parser("fill"); p.add_argument("input"); p.add_argument("--data", required=True, help="JSON file: {\"field name\": value}")
    p = sub.add_parser("render"); p.add_argument("input"); p.add_argument("--page", type=int, default=1); p.add_argument("--width", type=int, default=1400)
    for name in ("merge", "images", "pages", "rotate", "fill"):
        sub.choices[name].add_argument("--out", required=True)
        sub.choices[name].add_argument("--force", action="store_true")
    sub.choices["render"].add_argument("--out")
    sub.choices["render"].add_argument("--force", action="store_true")
    a = ap.parse_args()

    if a.cmd == "info":
        r = jxa({"cmd": "info", "input": source(a.input)})
        print(f"pages:   {r['pages']}")
        if r["width_pt"]:
            print(f"page:    {r['width_pt']} x {r['height_pt']} points ({r['width_pt'] / 72:.2f} x {r['height_pt'] / 72:.2f} in)")
        print(f"form:    {r['fields']} fields" if r["fields"] else "form:    none")
        if r["encrypted"]:
            print("note:    the file is encrypted")
    elif a.cmd == "fields":
        r = jxa({"cmd": "fields", "input": source(a.input)})
        if not r["fields"]:
            print("This PDF has no fillable form fields. If it looks like a form, it is a picture of one: it cannot be filled in here.")
            return
        print(f"{len(r['fields'])} fields. Use the name exactly as shown as the key in the --data file.")
        for f in r["fields"]:
            extra = ""
            if f["type"] in ("checkbox", "radio"):
                extra = f"  now: {'on' if f['on'] else 'off'}" + (f"  on-value: {f['on_value']!r}" if f["type"] == "radio" else "")
            elif f["type"] == "choice":
                extra = f"  now: {f['value'] or ''!r}  choices: {f['choices']}"
            elif f["type"] == "text":
                extra = f"  now: {f['value'] or ''!r}"
            print(f"  page {f['page']}  {f['type']:<9} {f['name']!r}{extra}")
        print('fill:    text and choice take a string; checkbox takes true or false; for a radio group give the on-value of the one to select.')
    elif a.cmd == "merge":
        if len(a.inputs) < 2:
            fail("give at least two PDFs to merge")
        out = target(a.out, ".pdf", a.force)
        r = jxa({"cmd": "merge", "inputs": [source(p) for p in a.inputs], "out": out})
        done(out, [f"content: {r['pages']} pages from {len(a.inputs)} files, in the order given", "note:    bookmarks are not carried over"])
    elif a.cmd == "images":
        out = target(a.out, ".pdf", a.force)
        r = jxa({"cmd": "images", "inputs": [source(p, (".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".heic")) for p in a.inputs], "out": out})
        done(out, [f"content: {r['pages']} pages, one per image"])
    elif a.cmd == "pages":
        out = target(a.out, ".pdf", a.force)
        r = jxa({"cmd": "pages", "input": source(a.input), "keep": page_list(a.keep), "out": out})
        done(out, [f"content: {r['pages']} pages taken from a file of {r['source_pages']}"])
    elif a.cmd == "rotate":
        out = target(a.out, ".pdf", a.force)
        r = jxa({"cmd": "rotate", "input": source(a.input), "by": a.by, "pages": page_list(a.pages) if a.pages else None, "out": out})
        done(out, [f"content: {r['rotated']} of {r['pages']} pages turned {a.by} degrees clockwise"])
    elif a.cmd == "fill":
        out = target(a.out, ".pdf", a.force)
        try:
            data = json.load(open(source(a.data, (".json",)), encoding="utf-8"))
        except ValueError as e:
            fail(f"{a.data} is not valid JSON: {e}")
        if not isinstance(data, dict) or not data:
            fail(f'{a.data} must be a JSON object such as {{"Full name": "Ana Diaz", "Agree": true}}')
        r = jxa({"cmd": "fill", "input": source(a.input), "data": data, "out": out})
        done(out, [f"content: {r['filled']} fields filled", "check:   run fields on the new file and confirm every value, then render the page and look at it."])
    elif a.cmd == "render":
        src = source(a.input, (".pdf", ".docx", ".pptx", ".xlsx", ".doc", ".odt", ".rtf", ".html", ".htm"))
        if a.out:
            out = target(a.out, ".png", a.force)
        else:
            folder = os.path.join(tempfile.gettempdir(), "opencode-documents")
            os.makedirs(folder, exist_ok=True)
            tag = hashlib.sha1(src.encode()).hexdigest()[:6]
            out = os.path.join(folder, f"{os.path.basename(src)}.{tag}.p{a.page}.png")
        tmp = None
        if not src.lower().endswith(".pdf"):
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import make
            tmp = tempfile.mkdtemp(prefix="pdftool-render-")
            try:
                src = make.convert(src, "pdf", tmp, soft=True)
            except RuntimeError as e:
                fail(str(e))
        try:
            r = jxa({"cmd": "render", "input": src, "page": a.page, "width": max(200, min(a.width, 4000)), "out": out})
        finally:
            if tmp:
                import shutil
                shutil.rmtree(tmp, ignore_errors=True)
        print(f"image:   {out}")
        print(f"size:    {r['width']} x {r['height']} pixels, page {a.page} of {r['pages']}")
        print("next:    open the image with the read tool and look at it.")


if __name__ == "__main__":
    main()
