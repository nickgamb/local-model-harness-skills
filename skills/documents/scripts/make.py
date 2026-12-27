#!/usr/bin/env python3
"""Create Word, Excel, PowerPoint and PDF files.

  make.py docx NOTES.md  --out REPORT.docx [layout options]
  make.py pdf  NOTES.md  --out REPORT.pdf  [layout options]
  make.py pdf  FILE.docx --out FILE.pdf        (also .xlsx .pptx .odt .rtf .html)
  make.py pptx SLIDES.md --out DECK.pptx
  make.py xlsx DATA.csv [MORE.csv | DATA.json ...] --out BOOK.xlsx
               [--format C:E=money] [--total-row] [--chart "kind=bar x=A y=B,C title=..."]

Layout options for docx and pdf:
  --title T --subtitle S --author A --date D --cover --toc --page-numbers
  --header TEXT --footer TEXT --paper letter|a4 --landscape

Every command refuses to replace an existing file unless --force is given.
Word, Excel and PowerPoint files are written with Python's standard library.
PDF, and the stored results of spreadsheet formulas, need LibreOffice.
"""
import argparse
import csv
import datetime
import json
import math
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))

FONT, MONO = "Arial", "Menlo"

# LibreOffice run from the command line sees only the fonts it ships with, so
# code would lose its fixed width and Chinese, Japanese or Korean text would
# come out blank. Each run gets a throwaway profile with links to these.
FONT_DIRS = ("/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts", "~/Library/Fonts")
FONT_NAMES = ("arial", "courier new", "menlo", "times new roman", "georgia", "verdana", "helvetica", "tahoma",
              "trebuchet", "calibri", "cambria", "hiragino sans gb", "songti", "applesdgothicneo", "symbol")

# Series colours for charts, in fixed order. Never cycled: more series than
# colours is an error, because a ninth colour would not be told apart.
PALETTE = ("257DE0", "F47230", "00B894", "F2A600", "EE7FAC", "008A17", "6A4CE2", "EC4647")
ACCENT, INK, GREY, RULE, SHADE = "257DE0", "191919", "555555", "999999", "EDEDED"

XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PKG = "http://schemas.openxmlformats.org/package/2006"
OFFICE = "application/vnd.openxmlformats-officedocument"
WARNINGS = []


def fail(msg):
    sys.exit("make.py: " + msg)


def q(s):
    return escape(str(s), {'"': "&quot;"})


def out_path(path, ext, force, tool="make.py"):
    out = os.path.abspath(os.path.expanduser(path))
    if not out.lower().endswith(ext):
        sys.exit(f"{tool}: --out must end in {ext}")
    if os.path.exists(out) and not force:
        sys.exit(f"{tool}: {path} already exists. Choose another name, or add --force to replace it.")
    if not os.path.isdir(os.path.dirname(out)):
        sys.exit(f"{tool}: the folder {os.path.dirname(out)} does not exist")
    return out


def rels_xml(items):
    """items: (id, type, target) or (id, type, target, True) for an external link."""
    out = [f'{XML}<Relationships xmlns="{PKG}/relationships">']
    for it in items:
        kind = it[1] if it[1].startswith("http") else f"{R_NS}/{it[1]}"
        ext = ' TargetMode="External"' if len(it) > 3 and it[3] else ""
        out.append(f'<Relationship Id="{it[0]}" Type="{kind}" Target="{q(it[2])}"{ext}/>')
    return "".join(out) + "</Relationships>"


def types_xml(overrides, defaults=()):
    out = [f'{XML}<Types xmlns="{PKG}/content-types">'
           '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
           '<Default Extension="xml" ContentType="application/xml"/>']
    for ext in sorted(set(defaults)):
        out.append(f'<Default Extension="{ext}" ContentType="image/{ext}"/>')
    for part, kind in overrides:
        out.append(f'<Override PartName="{part}" ContentType="{kind}"/>')
    return "".join(out) + "</Types>"


def core_xml(title):
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f'{XML}<cp:coreProperties xmlns:cp="{PKG}/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{escape(title or "")}</dc:title><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>')


CORE_TYPE = "application/vnd.openxmlformats-package.core-properties+xml"
CORE_REL = f"{PKG}/relationships/metadata/core-properties"


# ------------------------------------------------------------------ images

def image_size(path):
    """(extension, width, height) in pixels for a PNG, JPEG or GIF."""
    with open(path, "rb") as f:
        d = f.read()
    if d[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", d[16:24])
        return "png", w, h
    if d[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", d[6:10])
        return "gif", w, h
    if d[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(d):
            if d[i] != 0xFF:
                i += 1
                continue
            m = d[i + 1]
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", d[i + 5:i + 9])
                return "jpeg", w, h
            if m in (0xD8, 0x01, 0xFF) or 0xD0 <= m <= 0xD7:
                i += 2
            else:
                i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    fail(f"{path} is not a PNG, JPEG or GIF image")


def find_image(src, base):
    if re.match(r"^[a-z]+://", src):
        fail(f"image {src} is a web address. Save the image to a file first and give its path.")
    path = os.path.expanduser(src)
    if not os.path.isabs(path):
        path = os.path.join(base, path)
    if not os.path.isfile(path):
        fail(f"image not found: {path}")
    return path


def fit(w, h, box_w, box_h, grow=False):
    scale = min(box_w / w, box_h / h)
    if not grow:
        scale = min(scale, 1)
    return max(1, int(w * scale)), max(1, int(h * scale))


# ---------------------------------------------------------------- Markdown

INLINE = re.compile(
    r"(?P<code>`[^`\n]+`)"
    r"|(?P<link>\[[^\]\n]+\]\([^)\s]+\))"
    r"|(?P<bi>\*\*\*[^*\n]+\*\*\*)"
    r"|(?P<b>\*\*[^*\n]+\*\*|__[^_\n]+__)"
    r"|(?P<i>\*[^*\s][^*\n]*\*|(?<![A-Za-z0-9])_[^_\s][^_\n]*_(?![A-Za-z0-9]))")


def inlines(text):
    """Split a line into runs: (text, bold, italic, code, url)."""
    runs, pos = [], 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], False, False, False, None))
        tok = m.group(0)
        if m.lastgroup == "code":
            runs.append((tok[1:-1], False, False, True, None))
        elif m.lastgroup == "link":
            label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", tok).groups()
            runs.append((label, False, False, False, url))
        elif m.lastgroup == "bi":
            runs.append((tok[3:-3], True, True, False, None))
        elif m.lastgroup == "b":
            runs.append((tok[2:-2], True, False, False, None))
        else:
            runs.append((tok[1:-1], False, True, False, None))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], False, False, False, None))
    return runs or [("", False, False, False, None)]


def plain(text):
    return "".join(r[0] for r in inlines(text))


LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
IMAGE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
SEPARATOR = re.compile(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?")


def cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def parse(md):
    """Markdown text -> list of blocks."""
    lines = md.replace("\r\n", "\n").expandtabs(4).split("\n")
    blocks, i, para = [], 0, []

    def flush():
        if para:
            blocks.append(("p", " ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```") or s.startswith("~~~"):
            flush()
            fence, body = s[:3], []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                body.append(lines[i])
                i += 1
            blocks.append(("code", body))
        elif not s:
            flush()
        elif re.match(r"^#{1,6}\s", s):
            flush()
            level = len(s) - len(s.lstrip("#"))
            blocks.append(("h", level, s[level:].strip().rstrip("#").strip()))
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", s):
            flush()
            blocks.append(("hr",))
        elif s == "\\pagebreak":
            flush()
            blocks.append(("pagebreak",))
        elif IMAGE.match(s):
            flush()
            m = IMAGE.match(s)
            blocks.append(("img", m.group(1), m.group(2).strip()))
        elif "|" in s and i + 1 < len(lines) and SEPARATOR.fullmatch(lines[i + 1].strip()):
            flush()
            rows = [cells(s)]
            aligns = ["center" if x.startswith(":") and x.endswith(":") else "right" if x.endswith(":") else "left"
                      for x in cells(lines[i + 1])]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i]))
                i += 1
            width = max(len(r) for r in rows)
            blocks.append(("table", [r + [""] * (width - len(r)) for r in rows], aligns + ["left"] * (width - len(aligns))))
            continue
        elif LIST.match(line):
            flush()
            items = []
            while i < len(lines):
                m = LIST.match(lines[i])
                if m:
                    items.append([min(len(m.group(1)) // 2, 3), m.group(2)[0].isdigit(), m.group(3).strip()])
                elif lines[i].strip() and lines[i].startswith(" ") and items:
                    items[-1][2] += " " + lines[i].strip()
                else:
                    break
                i += 1
            blocks.append(("list", items))
            continue
        elif s.startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            blocks.append(("quote", " ".join(x for x in quote if x)))
            continue
        else:
            para.append(line)
        i += 1
    flush()
    return blocks


# -------------------------------------------------------------------- Word

W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        f'xmlns:r="{R_NS}"')
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
PAPER = {"letter": (12240, 15840), "a4": (11906, 16838)}
PPR_ORDER = ("pStyle", "keepNext", "numPr", "pBdr", "shd", "tabs", "spacing", "ind", "jc")
PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
BULLETS = "•◦▪•"


def field(instr, cached=""):
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            f'<w:r><w:instrText xml:space="preserve"> {instr} </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:t>{cached}</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')


class Docx:
    """Markdown blocks -> WordprocessingML.

    portable=True writes direct formatting only (no styles, numbering or
    bookmarks of its own), so the result can be inserted into someone else's
    document by edit.py.
    """

    def __init__(self, base=".", paper="letter", landscape=False, portable=False, known_styles=(), tag="mk"):
        w, h = PAPER[paper]
        if landscape:
            w, h = h, w
        self.pw, self.ph, self.landscape = w, h, landscape
        self.text_w = w - 2880
        self.base, self.portable, self.known, self.tag = base, portable, set(known_styles), tag
        self.front, self.body, self.links, self.images, self.heads = [], [], [], [], []
        self.nums = 2                                   # numId 1 = bullets, 3+ = one per numbered list
        self.pic_base = 100 if not portable else 20000 + int(datetime.datetime.now().timestamp()) % 10000 * 10
        self.counts = {"headings": 0, "paragraphs": 0, "tables": 0, "list items": 0, "code blocks": 0, "images": 0}

    # -- runs and paragraphs
    def run(self, text, bold=False, italic=False, code=False, url=None, size=None, color=None):
        props = ""
        if code:
            props += f'<w:rFonts w:ascii="{MONO}" w:hAnsi="{MONO}" w:cs="{MONO}"/>'
            size = size or 19
        if bold:
            props += "<w:b/>"
        if italic:
            props += "<w:i/>"
        if url:
            color = "0563C1"
        if color:
            props += f'<w:color w:val="{color}"/>'
        if size:
            props += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
        if url:
            props += '<w:u w:val="single"/>'
        r = f'<w:r>{"<w:rPr>" + props + "</w:rPr>" if props else ""}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
        if url:
            self.links.append(url)
            return f'<w:hyperlink xmlns:r="{R_NS}" r:id="r{self.tag}Link{len(self.links)}">{r}</w:hyperlink>'
        return r

    def runs(self, text, bold=False, italic=False, size=None, color=None):
        return "".join(self.run(t, b or bold, i or italic, c, u, size, color) for t, b, i, c, u in inlines(text))

    @staticmethod
    def P(inner, **parts):
        ppr = "".join(parts[k] for k in PPR_ORDER if parts.get(k))
        return f'<w:p>{"<w:pPr>" + ppr + "</w:pPr>" if ppr else ""}{inner}</w:p>'

    def styled(self, name):
        return f'<w:pStyle w:val="{name}"/>' if (not self.portable or name in self.known) else ""

    # -- blocks
    def add(self, blocks):
        out = self.body
        for b in blocks:
            kind = b[0]
            if kind == "h":
                out.append(self.heading(b[1], b[2]))
                self.counts["headings"] += 1
            elif kind == "p":
                out.append(self.P(self.runs(b[1])))
                self.counts["paragraphs"] += 1
            elif kind == "quote":
                if self.portable:
                    out.append(self.P(self.runs(b[1], italic=True, color="444444"), ind='<w:ind w:left="360"/>'))
                else:
                    out.append(self.P(self.runs(b[1]), pStyle=self.styled("Quote")))
                self.counts["paragraphs"] += 1
            elif kind == "hr":
                out.append(self.P("", pBdr=f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="{RULE}"/></w:pBdr>'))
            elif kind == "pagebreak":
                out.append(PAGE_BREAK)
            elif kind == "code":
                for line in b[1] or [""]:
                    if self.portable:
                        out.append(self.P(self.run(line, code=True), shd='<w:shd w:val="clear" w:color="auto" w:fill="F3F3F3"/>',
                                          spacing='<w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', ind='<w:ind w:left="120"/>'))
                    else:
                        out.append(self.P(self.run(line, code=True), pStyle=self.styled("Code")))
                self.counts["code blocks"] += 1
            elif kind == "list":
                self.list(b[1])
            elif kind == "table":
                out.append(self.table(b[1], b[2]))
                self.counts["tables"] += 1
            elif kind == "img":
                out.append(self.image(b[1], b[2]))
                self.counts["images"] += 1

    def heading(self, level, text):
        if self.portable:
            if f"Heading{level}" in self.known:
                return self.P(self.runs(text), pStyle=self.styled(f"Heading{level}"))
            size = {1: 34, 2: 28, 3: 24}.get(level, 22)
            return self.P(self.runs(text, bold=True, size=size), keepNext="<w:keepNext/>",
                          spacing='<w:spacing w:before="300" w:after="100"/>')
        n = len(self.heads) + 1
        self.heads.append((level, text, n))
        inner = f'<w:bookmarkStart w:id="{n}" w:name="_h{n}"/>{self.runs(text)}<w:bookmarkEnd w:id="{n}"/>'
        return self.P(inner, pStyle=f'<w:pStyle w:val="Heading{level}"/>')

    def list(self, items):
        num_for_level, counters = {}, {}
        for level, ordered, text in items:
            self.counts["list items"] += 1
            if self.portable:
                counters = {k: v for k, v in counters.items() if k <= level}
                if ordered:
                    counters[level] = counters.get(level, 0) + 1
                    mark = f"{counters[level]}."
                else:
                    mark = BULLETS[level]
                left = 720 + 360 * level
                self.body.append(self.P(self.run(mark) + "<w:r><w:tab/></w:r>" + self.runs(text),
                                        spacing='<w:spacing w:after="60"/>', ind=f'<w:ind w:left="{left}" w:hanging="360"/>'))
                continue
            if ordered:
                if level not in num_for_level:
                    self.nums += 1
                    num_for_level[level] = self.nums
                num = num_for_level[level]
            else:
                num = 1
            self.body.append(self.P(self.runs(text), pStyle='<w:pStyle w:val="ListParagraph"/>',
                                    numPr=f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num}"/></w:numPr>'))

    def table(self, rows, aligns):
        width = len(rows[0])
        col = self.text_w // width
        borders = "".join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="{RULE}"/>'
                          for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
        out = [f'<w:tbl><w:tblPr><w:tblW w:w="{col * width}" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders>'
               '<w:tblCellMar><w:left w:w="108" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar>'
               '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/>'
               '</w:tblPr><w:tblGrid>' + f'<w:gridCol w:w="{col}"/>' * width + "</w:tblGrid>"]
        for n, row in enumerate(rows):
            out.append("<w:tr><w:trPr><w:tblHeader/></w:trPr>" if n == 0 else "<w:tr>")
            for c, text in enumerate(row):
                shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{SHADE}"/>' if n == 0 else ""
                para = self.P(self.runs(text, bold=(n == 0), size=20), spacing='<w:spacing w:before="40" w:after="40"/>',
                              jc=f'<w:jc w:val="{aligns[c]}"/>' if aligns[c] != "left" else "")
                out.append(f'<w:tc><w:tcPr><w:tcW w:w="{col}" w:type="dxa"/>{shade}</w:tcPr>{para}</w:tc>')
            out.append("</w:tr>")
        out.append("</w:tbl><w:p/>")
        return "".join(out)

    def image(self, alt, src):
        path = find_image(src, self.base)
        ext, w, h = image_size(path)
        self.images.append((path, ext))
        n = len(self.images)
        cx, cy = fit(w * 9525, h * 9525, self.text_w * 635, int((self.ph - 2880) * 635 * 0.8))
        pid = self.pic_base + n
        return self.P(
            f'<w:r><w:drawing><wp:inline xmlns:wp="{WP_NS}" distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{pid}" name="Picture {pid}" descr="{q(alt)}"/>'
            f'<a:graphic xmlns:a="{A_NS}"><a:graphicData uri="{PIC_NS}"><pic:pic xmlns:pic="{PIC_NS}">'
            f'<pic:nvPicPr><pic:cNvPr id="{pid}" name="{q(os.path.basename(path))}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip xmlns:r="{R_NS}" r:embed="r{self.tag}Img{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r>', jc='<w:jc w:val="center"/>')

    def media_name(self, n):
        return f"{self.tag}_image{n}.{self.images[n - 1][1]}"

    # -- whole-document parts
    def title_block(self, title, subtitle, author, date, cover):
        f = self.front
        byline = " · ".join(x for x in (author, date) if x)
        if cover:
            f.append(self.P(self.runs(title or "", bold=True, size=64), spacing='<w:spacing w:before="3600" w:after="240"/>'))
            if subtitle:
                f.append(self.P(self.runs(subtitle, size=32, color="444444"), spacing='<w:spacing w:after="720"/>'))
            for line in (author, date):
                if line:
                    f.append(self.P(self.runs(line, size=24, color="444444"), spacing='<w:spacing w:after="80"/>'))
            f.append(PAGE_BREAK)
            return
        if title:
            f.append(self.P(self.runs(title), pStyle='<w:pStyle w:val="Title"/>'))
        if subtitle:
            f.append(self.P(self.runs(subtitle, size=28, color="444444")))
        if byline:
            f.append(self.P(self.runs(byline, color=GREY), spacing='<w:spacing w:after="360"/>'))

    def toc(self):
        out = [self.P(self.runs("Contents", bold=True, size=28), spacing='<w:spacing w:before="120" w:after="160"/>')]
        for level, text, n in self.heads:
            if level > 3:
                continue
            link = f'<w:hyperlink w:anchor="_h{n}" w:history="1"><w:r><w:t xml:space="preserve">{escape(plain(text))}</w:t></w:r></w:hyperlink>'
            out.append(self.P(link + "<w:r><w:tab/></w:r>" + field(f"PAGEREF _h{n} \\h"),
                              tabs=f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{self.text_w}"/></w:tabs>',
                              spacing='<w:spacing w:after="60"/>', ind=f'<w:ind w:left="{360 * (level - 1)}"/>'))
        out.append(PAGE_BREAK)
        return out

    def styles(self):
        def heading(n, size, before):
            return (f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/><w:basedOn w:val="Normal"/>'
                    f'<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="{before}" w:after="100"/>'
                    f'<w:outlineLvl w:val="{n - 1}"/></w:pPr><w:rPr><w:b/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr></w:style>')
        return (f'{XML}<w:styles {W_NS}>'
                f'<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>'
                '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US"/></w:rPr></w:rPrDefault>'
                '<w:pPrDefault><w:pPr><w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
                '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
                '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
                '<w:pPr><w:spacing w:after="240"/></w:pPr><w:rPr><w:b/><w:sz w:val="48"/><w:szCs w:val="48"/></w:rPr></w:style>'
                + heading(1, 34, 360) + heading(2, 28, 300) + heading(3, 24, 240) + heading(4, 22, 200) + heading(5, 22, 200) + heading(6, 22, 200) +
                '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:qFormat/>'
                '<w:pPr><w:spacing w:after="60"/></w:pPr></w:style>'
                '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/><w:qFormat/>'
                '<w:pPr><w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="BBBBBB"/></w:pBdr><w:ind w:left="360"/></w:pPr>'
                '<w:rPr><w:i/><w:color w:val="444444"/></w:rPr></w:style>'
                '<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/><w:basedOn w:val="Normal"/>'
                '<w:pPr><w:shd w:val="clear" w:color="auto" w:fill="F3F3F3"/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/><w:ind w:left="120"/></w:pPr></w:style>'
                '</w:styles>')

    def numbering(self):
        def levels(ordered):
            out = []
            for i in range(4):
                fmt, text = ("decimal", f"%{i + 1}.") if ordered else ("bullet", BULLETS[i])
                out.append(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/>'
                           f'<w:pPr><w:ind w:left="{720 + 360 * i}" w:hanging="360"/></w:pPr></w:lvl>')
            return "".join(out)
        nums = '<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
        for n in range(3, self.nums + 1):
            nums += f'<w:num w:numId="{n}"><w:abstractNumId w:val="2"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>'
        return (f'{XML}<w:numbering {W_NS}>'
                f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{levels(False)}</w:abstractNum>'
                f'<w:abstractNum w:abstractNumId="2"><w:multiLevelType w:val="hybridMultilevel"/>{levels(True)}</w:abstractNum>{nums}</w:numbering>')

    def save(self, out, title, toc=False, page_numbers=False, header=None, footer=None, cover=False):
        t = self.tag
        doc_rels = [("rStyles", "styles", "styles.xml"), ("rNum", "numbering", "numbering.xml")]
        doc_rels += [(f"r{t}Link{n}", "hyperlink", u, True) for n, u in enumerate(self.links, 1)]
        doc_rels += [(f"r{t}Img{n}", "image", "media/" + self.media_name(n)) for n in range(1, len(self.images) + 1)]
        overrides = [("/word/document.xml", f"{OFFICE}.wordprocessingml.document.main+xml"),
                     ("/word/styles.xml", f"{OFFICE}.wordprocessingml.styles+xml"),
                     ("/word/numbering.xml", f"{OFFICE}.wordprocessingml.numbering+xml"),
                     ("/docProps/core.xml", CORE_TYPE)]
        parts, refs = {}, ""
        small = f'<w:rPr><w:color w:val="{GREY}"/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>'
        if header:
            parts["word/header1.xml"] = (f'{XML}<w:hdr {W_NS}><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r>{small}'
                                         f'<w:t xml:space="preserve">{escape(header)}</w:t></w:r></w:p></w:hdr>')
            doc_rels.append(("rHdr", "header", "header1.xml"))
            overrides.append(("/word/header1.xml", f"{OFFICE}.wordprocessingml.header+xml"))
            refs += '<w:headerReference w:type="default" r:id="rHdr"/>'
        if footer or page_numbers:
            page = "".join(r.replace("<w:r>", f"<w:r>{small}", 1) for r in re.findall(r"<w:r>.*?</w:r>", field("PAGE", "1")))
            text = f'<w:r>{small}<w:t xml:space="preserve">{escape(footer)}</w:t></w:r>' if footer else ""
            if footer and page_numbers:
                ppr = f'<w:pPr><w:tabs><w:tab w:val="right" w:pos="{self.text_w}"/></w:tabs></w:pPr>'
                inner = text + f"<w:r>{small}<w:tab/></w:r>" + page
            else:
                ppr, inner = '<w:pPr><w:jc w:val="center"/></w:pPr>', text or page
            parts["word/footer1.xml"] = f"{XML}<w:ftr {W_NS}><w:p>{ppr}{inner}</w:p></w:ftr>"
            doc_rels.append(("rFtr", "footer", "footer1.xml"))
            overrides.append(("/word/footer1.xml", f"{OFFICE}.wordprocessingml.footer+xml"))
            refs += '<w:footerReference w:type="default" r:id="rFtr"/>'
        if toc and self.heads:
            parts["word/settings.xml"] = f'{XML}<w:settings {W_NS}><w:updateFields w:val="true"/></w:settings>'
            doc_rels.append(("rSettings", "settings", "settings.xml"))
            overrides.append(("/word/settings.xml", f"{OFFICE}.wordprocessingml.settings+xml"))
        orient = ' w:orient="landscape"' if self.landscape else ""
        sect = (f'<w:sectPr>{refs}<w:pgSz w:w="{self.pw}" w:h="{self.ph}"{orient}/>'
                '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
                + ("<w:titlePg/>" if cover else "") + "</w:sectPr>")
        body = self.front + (self.toc() if toc and self.heads else []) + self.body
        parts["word/document.xml"] = f'{XML}<w:document {W_NS}><w:body>{"".join(body)}{sect}</w:body></w:document>'
        parts["word/styles.xml"] = self.styles()
        parts["word/numbering.xml"] = self.numbering()
        parts["word/_rels/document.xml.rels"] = rels_xml(doc_rels)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", types_xml(overrides, [e for _, e in self.images]))
            z.writestr("_rels/.rels", rels_xml([("rId1", "officeDocument", "word/document.xml"), ("rId2", CORE_REL, "docProps/core.xml")]))
            z.writestr("docProps/core.xml", core_xml(plain(title or "")))
            for name, data in parts.items():
                z.writestr(name, data)
            for n, (path, _) in enumerate(self.images, 1):
                z.write(path, "word/media/" + self.media_name(n))


def build_docx(src, out, a):
    md = open(src, encoding="utf-8").read()
    blocks = parse(md)
    if not blocks:
        fail(f"{src} is empty")
    title = a.title
    if title is None and blocks[0][0] == "h" and blocks[0][1] == 1:
        title, blocks = blocks[0][2], blocks[1:]
    d = Docx(base=os.path.dirname(src), paper=a.paper, landscape=a.landscape)
    d.title_block(title, a.subtitle, a.author, a.date, a.cover)
    d.add(blocks)
    d.save(out, title, toc=a.toc, page_numbers=a.page_numbers, header=a.header, footer=a.footer, cover=a.cover)
    note = ", ".join(f"{v} {k}" for k, v in d.counts.items() if v) or "no content"
    extras = [x for x, on in (("cover page", a.cover), ("contents list", a.toc and d.heads), ("page numbers", a.page_numbers)) if on]
    if a.toc and d.heads:
        WARNINGS.append("the contents list gets its page numbers when the file is opened: Word asks once whether to update fields; answer Yes")
    return note + ("; " + ", ".join(extras) if extras else "")


# ------------------------------------------------------------------- Excel

S_URI = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
S_NS = f'xmlns="{S_URI}"'
S = "{" + S_URI + "}"
C_URI = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?([eE][-+]?\d+)?")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NAMED_FORMATS = {"money": "#,##0.00", "int": "#,##0", "percent": "0.0%", "date": "yyyy-mm-dd", "text": "@"}


def col_name(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_index(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def sheet_name(name, used):
    name = re.sub(r"[\[\]:*?/\\]", " ", name).strip()[:31] or "Sheet"
    base, k = name, 2
    while name.lower() in used:
        name = f"{base[:28]} {k}"
        k += 1
    used.add(name.lower())
    return name


def load_tables(paths):
    tables, used = [], set()
    for p in paths:
        ext = os.path.splitext(p)[1].lower()
        stem = os.path.splitext(os.path.basename(p))[0]
        if ext == ".json":
            data = json.load(open(p, encoding="utf-8"))
            if isinstance(data, list):
                data = {stem: data}
            if not isinstance(data, dict):
                fail(f"{p}: expected a list of rows, or an object mapping sheet names to rows")
            for name, rows in data.items():
                if rows and isinstance(rows[0], dict):
                    keys = list(dict.fromkeys(k for r in rows for k in r))
                    rows = [keys] + [[r.get(k, "") for k in keys] for r in rows]
                tables.append((sheet_name(str(name), used), [list(r) for r in rows]))
        elif ext in (".csv", ".tsv", ".txt"):
            with open(p, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.reader(f, delimiter="\t" if ext == ".tsv" else ","))
            tables.append((sheet_name(stem, used), rows))
        else:
            fail(f"{p}: give .csv, .tsv or .json files")
    return tables


class CellStyles:
    """Collects the cell formats a workbook uses and writes styles.xml."""

    def __init__(self):
        self.fmts, self.xfs = {}, [(None, False, False, False, False)]

    def get(self, fmt=None, bold=False, fill=False, top=False, right=False):
        key = (fmt, bold, fill, top, right)
        if key not in self.xfs:
            self.xfs.append(key)
        if fmt and fmt not in self.fmts:
            self.fmts[fmt] = 164 + len(self.fmts)
        return self.xfs.index(key)

    def xml(self):
        fmts = "".join(f'<numFmt numFmtId="{i}" formatCode="{q(c)}"/>' for c, i in self.fmts.items())
        xfs = ""
        for fmt, bold, fill, top, right in self.xfs:
            xfs += (f'<xf numFmtId="{self.fmts[fmt] if fmt else 0}" fontId="{int(bold)}" fillId="{2 if fill else 0}" borderId="{int(top)}" xfId="0"'
                    + (' applyNumberFormat="1"' if fmt else "") + (' applyFont="1"' if bold else "")
                    + (' applyFill="1"' if fill else "") + (' applyBorder="1"' if top else "")
                    + (' applyAlignment="1"><alignment horizontal="right"/></xf>' if right else "/>"))
        return (f'{XML}<styleSheet {S_NS}>' + (f'<numFmts count="{len(self.fmts)}">{fmts}</numFmts>' if fmts else "") +
                f'<fonts count="2"><font><sz val="11"/><name val="{FONT}"/></font><font><b/><sz val="11"/><name val="{FONT}"/></font></fonts>'
                '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                f'<fill><patternFill patternType="solid"><fgColor rgb="FF{SHADE}"/><bgColor indexed="64"/></patternFill></fill></fills>'
                '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
                '<border><left/><right/><top style="thin"><color rgb="FF666666"/></top><bottom/><diagonal/></border></borders>'
                '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                f'<cellXfs count="{len(self.xfs)}">{xfs}</cellXfs></styleSheet>')


def typed_cell(ref, val, style, as_text=False):
    """One <c> element. Returns (xml, kind); kind is 'formula', 'number', 'text', 'bool', 'date' or None."""
    s = f' s="{style}"' if style else ""
    if val is None or val == "":
        return (f'<c r="{ref}"{s}/>' if style else ""), None
    if isinstance(val, bool):
        return f'<c r="{ref}"{s} t="b"><v>{int(val)}</v></c>', "bool"
    if isinstance(val, (int, float)) and not as_text:
        return f'<c r="{ref}"{s}><v>{val}</v></c>', "number"
    text = str(val)
    if not as_text:
        if text.startswith("=") and len(text) > 1:
            return f'<c r="{ref}"{s}><f>{escape(text[1:])}</f></c>', "formula"
        if NUMBER.fullmatch(text.strip()):
            return f'<c r="{ref}"{s}><v>{text.strip()}</v></c>', "number"
        if ISO_DATE.fullmatch(text.strip()):
            try:
                serial = (datetime.date.fromisoformat(text.strip()) - datetime.date(1899, 12, 30)).days
                return f'<c r="{ref}"{s}><v>{serial}</v></c>', "date"
            except ValueError:
                pass
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>', "text"


def find_sheet(spec, flag, name, names):
    hit = [i for i, n in enumerate(names) if n.lower() == name.strip().strip("'").lower()]
    if not hit:
        fail(f'{flag} "{spec}": no sheet named {name}. Sheets: {", ".join(names)}')
    return hit[0]


def parse_formats(specs, names):
    """--format [Sheet!]COLS=FMT -> {sheet index: {column index: format code}}"""
    out = {i: {} for i in range(len(names))}
    for spec in specs or ():
        if "=" not in spec:
            fail(f'--format "{spec}": write it as COLUMNS=FORMAT, for example C:E=money')
        target, fmt = spec.split("=", 1)
        code = NAMED_FORMATS.get(fmt.strip().lower(), fmt.strip())
        sheets = range(len(names))
        if "!" in target:
            sname, target = target.rsplit("!", 1)
            sheets = [find_sheet(spec, "--format", sname, names)]
        cols = []
        for piece in target.split(","):
            m = re.fullmatch(r"([A-Z]{1,3})(?::([A-Z]{1,3}))?", piece.strip().upper())
            if not m:
                fail(f'--format "{spec}": {piece.strip()} is not a column or a column range like B:D')
            cols += range(col_index(m.group(1)), col_index(m.group(2) or m.group(1)) + 1)
        for i in sheets:
            for c in cols:
                out[i][c] = code
    return out


def parse_chart(spec, names):
    parts = dict((k.lower(), v.strip()) for k, v in re.findall(r"(\w+)=(.*?)(?=\s+\w+=|$)", spec.strip()))
    kind = parts.get("kind", "bar").lower()
    kind = {"column": "bar", "col": "bar"}.get(kind, kind)
    if kind not in ("bar", "line", "pie"):
        fail(f'--chart "{spec}": kind must be bar, line or pie')
    if "x" not in parts or "y" not in parts:
        fail(f'--chart "{spec}": give x= (the label column) and y= (one or more value columns), for example x=A y=B,C')
    sheet = find_sheet(spec, "--chart", parts["sheet"], names) if "sheet" in parts else 0
    ys = [col_index(y.strip()) for y in parts["y"].split(",") if y.strip()]
    if kind == "pie" and len(ys) > 1:
        fail(f'--chart "{spec}": a pie chart shows one value column; give one y= column')
    if len(ys) > len(PALETTE):
        fail(f'--chart "{spec}": {len(ys)} series is more than a reader can tell apart. Chart at most {len(PALETTE)}, or make several charts.')
    rows = None
    if "rows" in parts:
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", parts["rows"])
        if not m:
            fail(f'--chart "{spec}": rows= is a range of sheet rows like 2-13')
        rows = (int(m.group(1)), int(m.group(2)))
    return {"kind": kind, "sheet": sheet, "x": col_index(parts["x"]), "ys": ys, "title": parts.get("title", ""), "rows": rows}


def chart_xml(ch, name, grid, values):
    """grid: {(row, col): raw value}; values: {ref: (type, text)} calculated by LibreOffice."""
    r1, r2 = ch["rows"]
    sheet = "'" + name.replace("'", "''") + "'"

    def rng(c, a, b):
        return f"{sheet}!${col_name(c)}${a}:${col_name(c)}${b}"

    def value(r, c):
        ref = f"{col_name(c)}{r}"
        if ref in values:
            return values[ref][1]
        v = grid.get((r, c), "")
        return "" if isinstance(v, str) and v.startswith("=") else v

    def strcache(c, a, b):
        pts = "".join(f'<c:pt idx="{i}"><c:v>{escape(str(value(r, c)))}</c:v></c:pt>' for i, r in enumerate(range(a, b + 1)))
        return f'<c:strRef><c:f>{escape(rng(c, a, b))}</c:f><c:strCache><c:ptCount val="{b - a + 1}"/>{pts}</c:strCache></c:strRef>'

    def numcache(c, a, b):
        pts = ""
        for i, r in enumerate(range(a, b + 1)):
            v = str(value(r, c)).strip()
            if NUMBER.fullmatch(v):
                pts += f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>'
        return (f'<c:numRef><c:f>{escape(rng(c, a, b))}</c:f><c:numCache><c:formatCode>General</c:formatCode>'
                f'<c:ptCount val="{b - a + 1}"/>{pts}</c:numCache></c:numRef>')

    kind, sers = ch["kind"], ""
    for i, y in enumerate(ch["ys"]):
        colour = f'<a:solidFill><a:srgbClr val="{PALETTE[i]}"/></a:solidFill>'
        if kind == "bar":
            look = f'<c:spPr>{colour}</c:spPr><c:invertIfNegative val="0"/>'
        elif kind == "line":
            look = f'<c:spPr><a:ln w="25400" cap="rnd">{colour}<a:round/></a:ln></c:spPr><c:marker><c:symbol val="none"/></c:marker>'
        else:
            look = "".join(f'<c:dPt><c:idx val="{k}"/><c:bubble3D val="0"/><c:spPr><a:solidFill><a:srgbClr val="{PALETTE[k % len(PALETTE)]}"/></a:solidFill>'
                           '<a:ln w="19050"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:ln></c:spPr></c:dPt>'
                           for k in range(min(r2 - r1 + 1, len(PALETTE))))
        sers += (f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx>{strcache(y, 1, 1)}</c:tx>{look}'
                 f'<c:cat>{strcache(ch["x"], r1, r2)}</c:cat><c:val>{numcache(y, r1, r2)}</c:val>'
                 + ('<c:smooth val="0"/>' if kind == "line" else "") + "</c:ser>")
    axes = ('<c:catAx><c:axId val="50010"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/><c:axPos val="b"/>'
            '<c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            f'<c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="{RULE}"/></a:solidFill></a:ln></c:spPr>'
            '<c:crossAx val="50020"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>'
            '<c:valAx><c:axId val="50020"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/><c:axPos val="l"/>'
            '<c:majorGridlines><c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="E3E3E3"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'
            '<c:numFmt formatCode="General" sourceLinked="1"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            '<c:spPr><a:ln><a:noFill/></a:ln></c:spPr><c:crossAx val="50010"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>')
    if kind == "bar":
        plot = (f'<c:barChart><c:barDir val="col"/><c:grouping val="clustered"/><c:varyColors val="0"/>{sers}'
                '<c:gapWidth val="80"/><c:axId val="50010"/><c:axId val="50020"/></c:barChart>' + axes)
    elif kind == "line":
        plot = (f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>{sers}'
                '<c:marker val="1"/><c:axId val="50010"/><c:axId val="50020"/></c:lineChart>' + axes)
    else:
        plot = f'<c:pieChart><c:varyColors val="1"/>{sers}<c:firstSliceAng val="0"/></c:pieChart>'
    title = ""
    if ch["title"]:
        title = ('<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="1400" b="1"/></a:pPr>'
                 f'<a:r><a:rPr lang="en-US" sz="1400" b="1"/><a:t>{escape(ch["title"])}</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>')
    legend = '<c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>' if (len(ch["ys"]) > 1 or kind == "pie") else ""
    return (f'{XML}<c:chartSpace xmlns:c="{C_URI}" xmlns:a="{A_NS}" xmlns:r="{R_NS}"><c:roundedCorners val="0"/>'
            f'<c:chart>{title}<c:autoTitleDeleted val="{0 if title else 1}"/><c:plotArea><c:layout/>{plot}</c:plotArea>{legend}'
            '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
            '<c:spPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:ln><a:noFill/></a:ln></c:spPr></c:chartSpace>')


def drawing_xml(anchors):
    """anchors: (col, row) for the top-left of each chart; each is 8 columns by 18 rows."""
    X = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
    out = [f'{XML}<xdr:wsDr xmlns:xdr="{X}" xmlns:a="{A_NS}">']
    for n, (c, r) in enumerate(anchors, 1):
        out.append(f'<xdr:twoCellAnchor><xdr:from><xdr:col>{c}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{r}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
                   f'<xdr:to><xdr:col>{c + 8}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{r + 18}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
                   f'<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="{n + 1}" name="Chart {n}"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
                   '<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic>'
                   f'<a:graphicData uri="{C_URI}"><c:chart xmlns:c="{C_URI}" xmlns:r="{R_NS}" r:id="rId{n}"/></a:graphicData></a:graphic>'
                   '</xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>')
    return "".join(out) + "</xdr:wsDr>"


def sheet_parts(z):
    """[(sheet name, part path)] in workbook order."""
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels}
    out = []
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(S + "sheet"):
        t = target[s.get("{" + R_NS + "}id")]
        out.append((s.get("name"), t.lstrip("/") if t.startswith("/") else "xl/" + t))
    return out


def read_values(path):
    """Every cell's stored value, per sheet in workbook order: [(sheet name, {ref: (type, text)})]."""
    out = []
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(S + "si"):
                shared.append("".join(t.text or "" for t in si.iter(S + "t")))
        for name, part in sheet_parts(z):
            vals = {}
            if part not in z.namelist():
                out.append((name, vals))
                continue
            for c in ET.fromstring(z.read(part)).iter(S + "c"):
                v, t = c.find(S + "v"), c.get("t", "n")
                if t == "inlineStr":
                    vals[c.get("r")] = ("str", "".join(x.text or "" for x in c.iter(S + "t")))
                elif v is not None and v.text is not None:
                    vals[c.get("r")] = ("str", shared[int(v.text)]) if t == "s" else (t, v.text)
            out.append((name, vals))
    return out


def computed_values(path):
    """Have LibreOffice calculate a copy of the workbook; return read_values() of the result, or None."""
    if not office():
        return None
    tmp = tempfile.mkdtemp(prefix="make-calc-")
    try:
        src = os.path.join(tmp, "in", "book.xlsx")
        os.makedirs(os.path.dirname(src))
        shutil.copy(path, src)
        return read_values(convert(src, "xlsx", tmp, soft=True))
    except (RuntimeError, KeyError, ET.ParseError, zipfile.BadZipFile):
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


FORMULA_CELL = re.compile(r"<c\b([^>]*)>\s*(<f\b[^>]*/>|<f\b[^>]*>.*?</f>)\s*(?:<v>.*?</v>|<v/>)?\s*</c>", re.S)


def inject_values(xml, vals):
    """Give every formula cell in a sheet its calculated value; vals=None clears stale ones.
    Returns (xml, formula cell count, error cells)."""
    seen = {"n": 0, "errors": []}

    def repl(m):
        attrs = re.sub(r'\st="[^"]*"', "", m.group(1))
        ref = re.search(r'\sr="([A-Z]+\d+)"', attrs)
        seen["n"] += 1
        if vals is None or not ref or ref.group(1) not in vals:
            return f"<c{attrs}>{m.group(2)}</c>"
        t, v = vals[ref.group(1)]
        if t == "e":
            seen["errors"].append(f"{ref.group(1)} {v}")
        tt = {"str": ' t="str"', "b": ' t="b"', "e": ' t="e"'}.get(t, "")
        return f"<c{attrs}{tt}>{m.group(2)}<v>{escape(v)}</v></c>"

    return FORMULA_CELL.sub(repl, xml), seen["n"], seen["errors"]


def build_xlsx(paths, out, a):
    tables = load_tables(paths)
    if not tables:
        fail("no data")
    names = [n for n, _ in tables]
    header = not a.no_header
    formats = parse_formats(a.format, names)
    charts = [parse_chart(c, names) for c in a.chart or ()]
    if a.total_row == []:
        totals = set(range(len(names)))
    else:
        totals = {find_sheet(t, "--total-row", t, names) for t in a.total_row or ()}
    styles, sheets, grids, formulas, summary = CellStyles(), [], [], 0, []
    for i, (name, rows) in enumerate(tables):
        width = max((len(r) for r in rows), default=0)
        widths, body, grid = [8] * width, [], {}
        numeric = set()                                  # columns whose first data cell is a number: their header goes right
        if header and len(rows) > 1:
            numeric = {c for c, v in enumerate(rows[1]) if formats[i].get(c) != "@"
                       and typed_cell("A1", v, 0)[1] in ("number", "formula", "date")}
        for r, row in enumerate(rows, 1):
            head, total = header and r == 1, i in totals and r == len(rows) and len(rows) > 1
            cs = []
            for c, val in enumerate(row):
                fmt = formats[i].get(c)
                grid[(r, c)] = val
                as_text = head or fmt == "@"
                probe = typed_cell("A1", val, 0, as_text=as_text)[1]
                use = None if head or probe in ("text", "bool", None) else fmt or ("yyyy-mm-dd" if probe == "date" else None)
                if fmt == "@" and not head:
                    use = "@"
                style = styles.get(use, bold=head or total, fill=head, top=total, right=head and c in numeric)
                xml, kind = typed_cell(f"{col_name(c)}{r}", val, style, as_text=as_text)
                formulas += kind == "formula"
                cs.append(xml)
                widths[c] = max(widths[c], min(len(str(val)) + (5 if use and "," in use else 2), 60))
            body.append(f'<row r="{r}">{"".join(cs)}</row>')
        cols = "".join(f'<col min="{k + 1}" max="{k + 1}" width="{w}" customWidth="1"/>' for k, w in enumerate(widths))
        pane = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                if header and len(rows) > 1 else "")
        turn = "landscape" if sum(widths) > 95 else "portrait"     # printing and PDF: never split columns across pages
        sheets.append(f'{XML}<worksheet {S_NS} xmlns:r="{R_NS}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>{pane}'
                      + (f"<cols>{cols}</cols>" if cols else "") + f'<sheetData>{"".join(body)}</sheetData>'
                      + f'<pageSetup orientation="{turn}" fitToWidth="1" fitToHeight="0"/></worksheet>')
        grids.append((grid, len(rows), width))
        summary.append(f"{name}: {len(rows)} rows x {width} columns")

    def package(path, sheet_xml, extra=None, per=None):
        extra, per = extra or {}, per or {}
        overrides = [("/xl/workbook.xml", f"{OFFICE}.spreadsheetml.sheet.main+xml"), ("/xl/styles.xml", f"{OFFICE}.spreadsheetml.styles+xml")]
        overrides += [(f"/xl/worksheets/sheet{n}.xml", f"{OFFICE}.spreadsheetml.worksheet+xml") for n in range(1, len(tables) + 1)]
        overrides += [(f"/xl/drawings/drawing{si + 1}.xml", f"{OFFICE}.drawing+xml") for si in per]
        overrides += [("/" + p, f"{OFFICE}.drawingml.chart+xml") for p in extra if p.startswith("xl/charts/")]
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", types_xml(overrides))
            z.writestr("_rels/.rels", rels_xml([("rId1", "officeDocument", "xl/workbook.xml")]))
            z.writestr("xl/workbook.xml", f'{XML}<workbook {S_NS} xmlns:r="{R_NS}"><sheets>'
                       + "".join(f'<sheet name="{q(n)}" sheetId="{k}" r:id="rId{k}"/>' for k, n in enumerate(names, 1))
                       + '</sheets><calcPr fullCalcOnLoad="1"/></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", rels_xml(
                [(f"rId{k}", "worksheet", f"worksheets/sheet{k}.xml") for k in range(1, len(tables) + 1)]
                + [(f"rId{len(tables) + 1}", "styles", "styles.xml")]))
            z.writestr("xl/styles.xml", styles.xml())
            for k, x in enumerate(sheet_xml, 1):
                if k - 1 in per:
                    x = x.replace("</worksheet>", '<drawing r:id="rId1"/></worksheet>')
                    z.writestr(f"xl/worksheets/_rels/sheet{k}.xml.rels", rels_xml([("rId1", "drawing", f"../drawings/drawing{k}.xml")]))
                z.writestr(f"xl/worksheets/sheet{k}.xml", x)
            for name_, data in extra.items():
                z.writestr(name_, data)

    note = "; ".join(summary)
    computed = None
    if formulas:
        tmp = tempfile.mkdtemp(prefix="make-xlsx-")
        try:
            draft = os.path.join(tmp, "draft.xlsx")
            package(draft, sheets)
            computed = computed_values(draft)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if computed and len(computed) == len(sheets):
            errors = []
            for k in range(len(sheets)):
                sheets[k], _, errs = inject_values(sheets[k], computed[k][1])
                errors += [f"{names[k]}!{e}" for e in errs]
            note += f". {formulas} formula cells, calculated and stored"
            if errors:
                WARNINGS.append("formulas that did not calculate: " + ", ".join(errors[:8]) + ". Fix the source and run again.")
        else:
            note += f". {formulas} formula cells; they will calculate when the file is opened"
    extra, per = {}, {}
    for n, ch in enumerate(charts, 1):
        grid, nrows, width = grids[ch["sheet"]]
        if ch["rows"] is None:
            ch["rows"] = (2 if header else 1, nrows - 1 if ch["sheet"] in totals else nrows)
        if ch["rows"][1] < ch["rows"][0] or ch["rows"][1] > nrows:
            fail(f'--chart: rows {ch["rows"][0]}-{ch["rows"][1]} are not in sheet {names[ch["sheet"]]}, which has {nrows} rows')
        per.setdefault(ch["sheet"], []).append(n)
        extra[f"xl/charts/chart{n}.xml"] = chart_xml(ch, names[ch["sheet"]], grid, (computed[ch["sheet"]][1] if computed else {}))
    for si, nums in per.items():
        nrows, width = grids[si][1], grids[si][2]            # short tables: charts go underneath; long ones: to the right
        spots = [(0, nrows + 1 + 20 * k) if nrows <= 40 else (width + 1, 1 + 20 * k) for k in range(len(nums))]
        extra[f"xl/drawings/drawing{si + 1}.xml"] = drawing_xml(spots)
        extra[f"xl/drawings/_rels/drawing{si + 1}.xml.rels"] = rels_xml([(f"rId{k}", "chart", f"../charts/chart{n}.xml") for k, n in enumerate(nums, 1)])
    package(out, sheets, extra, per)
    if charts:
        note += f". {len(charts)} chart{'s' if len(charts) > 1 else ''}"
    return note


# -------------------------------------------------------------- PowerPoint

P_URI = "http://schemas.openxmlformats.org/presentationml/2006/main"
P_NS = f'xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_URI}"'
SW, SH, INCH, PT = 12192000, 6858000, 914400, 12700
GROUP = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
         '<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
CLR_MAP = ('bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
           'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"')
MARGIN, TITLE_Y, TITLE_H, BODY_Y = int(0.6 * INCH), int(0.42 * INCH), int(0.9 * INCH), int(1.6 * INCH)
BODY_W, BODY_H = SW - 2 * MARGIN, int(5.4 * INCH)


def xfrm(x, y, w, h, tag="a"):
    return f'<{tag}:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/></{tag}:xfrm>'


def placeholder(n, name, kind, x, y, w, h, body, anchor="t"):
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph {kind}/></p:nvPr></p:nvSpPr>'
            f'<p:spPr>{xfrm(x, y, w, h)}</p:spPr><p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}">'
            f'<a:normAutofit/></a:bodyPr><a:lstStyle/>{body}</p:txBody></p:sp>')


def bar(n, x, y, w, h):
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="Accent"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{xfrm(x, y, w, h)}'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{ACCENT}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp>')


class Deck:
    def __init__(self, base):
        self.base, self.media, self.counts = base, [], {"slides": 0, "tables": 0, "images": 0, "with notes": 0}

    def runs(self, text, size, links, bold=False, italic=False, color=None):
        out = []
        for t, b, i, c, u in inlines(text):
            attrs = f' lang="en-US" sz="{int(size * 100)}"' + (' b="1"' if b or bold else "") + (' i="1"' if i or italic else "") + (' u="sng"' if u else "")
            inner = f'<a:solidFill><a:srgbClr val="{"0563C1" if u else color}"/></a:solidFill>' if (color or u) else ""
            if c:
                inner += f'<a:latin typeface="{MONO}"/><a:cs typeface="{MONO}"/>'
            if u:
                links.append(u)
                inner += f'<a:hlinkClick r:id="rLink{len(links)}"/>'
            out.append(f"<a:r><a:rPr{attrs}>{inner}</a:rPr><a:t>{escape(t)}</a:t></a:r>")
        return "".join(out)

    @staticmethod
    def paragraphs(items):
        """Text blocks -> [(text, level, kind)], kind in plain, bullet, number, bold, quote, code."""
        out = []
        for b in items:
            if b[0] == "p":
                out.append((b[1], 0, "plain"))
            elif b[0] == "h":
                out.append((b[2], 0, "bold"))
            elif b[0] == "quote":
                out.append((b[1], 0, "quote"))
            elif b[0] == "code":
                out += [(line, 0, "code") for line in b[1]]
            elif b[0] == "list":
                out += [(t, lvl, "number" if ordered else "bullet") for lvl, ordered, t in b[1]]
        return out

    @staticmethod
    def text_height(paras, size, width):
        total = 0
        for text, level, kind in paras:
            usable = width / PT - 22 * (level + (kind in ("bullet", "number")))
            per_line = max(8, int(usable / (size * (0.62 if kind == "code" else 0.5))))
            lines = 1 if kind == "code" else max(1, math.ceil(len(plain(text)) / per_line))
            total += lines * size * 1.2 + (0 if kind == "code" else size * 0.45)
        return int(total * PT)

    def text_xml(self, paras, size, links):
        out = []
        for text, level, kind in paras:
            gap = f'<a:spcBef><a:spcPts val="{0 if kind == "code" else int(size * 45)}"/></a:spcBef>'
            if kind in ("bullet", "number"):
                mark = ('<a:buFont typeface="+mj-lt"/><a:buAutoNum type="arabicPeriod"/>' if kind == "number"
                        else f'<a:buFont typeface="Arial"/><a:buChar char="{BULLETS[level]}"/>')
                ppr = f'<a:pPr marL="{285750 * (level + 1)}" indent="-285750" lvl="{level}">{gap}{mark}</a:pPr>'
            else:
                ppr = f'<a:pPr marL="0" indent="0">{gap}<a:buNone/></a:pPr>'
            if kind == "code":
                r = (f'<a:r><a:rPr lang="en-US" sz="{int(size * 85)}"><a:latin typeface="{MONO}"/><a:cs typeface="{MONO}"/></a:rPr>'
                     f'<a:t>{escape(text)}</a:t></a:r>') if text else ""
            else:
                r = self.runs(text, size, links, bold=(kind == "bold"), italic=(kind == "quote"), color=GREY if kind == "quote" else None)
            out.append(f"<a:p>{ppr}{r}</a:p>")
        return "".join(out) or "<a:p/>"

    def table_xml(self, n, rows, aligns, x, y, w, size, links):
        cols, row_h = len(rows[0]), int(size * 2.1 * PT)
        line = f'<a:solidFill><a:srgbClr val="{RULE}"/></a:solidFill>'
        edges = "".join(f'<a:{e} w="6350">{line}</a:{e}>' for e in ("lnL", "lnR", "lnT", "lnB"))
        out = [f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{n}" name="Table {n}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
               f'{xfrm(x, y, w, row_h * len(rows), "p")}<a:graphic><a:graphicData uri="{A_NS[:-4]}table"><a:tbl><a:tblPr firstRow="1"/>'
               '<a:tblGrid>' + f'<a:gridCol w="{w // cols}"/>' * cols + "</a:tblGrid>"]
        for r, row in enumerate(rows):
            out.append(f'<a:tr h="{row_h}">')
            for c, text in enumerate(row):
                algn = {"right": ' algn="r"', "center": ' algn="ctr"'}.get(aligns[c], "")
                fill = f'<a:solidFill><a:srgbClr val="{SHADE if r == 0 else "FFFFFF"}"/></a:solidFill>'
                out.append(f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:pPr{algn}/>{self.runs(text, size, links, bold=(r == 0), color=INK)}</a:p></a:txBody>'
                           f'<a:tcPr marL="72000" marR="72000" marT="36000" marB="36000" anchor="ctr">{edges}{fill}</a:tcPr></a:tc>')
            out.append("</a:tr>")
        out.append("</a:tbl></a:graphicData></a:graphic></p:graphicFrame>")
        return "".join(out), row_h * len(rows)

    def picture(self, n, alt, src, x, y, w, h, rels):
        path = find_image(src, self.base)
        ext, pw, ph = image_size(path)
        if path not in [m[0] for m in self.media]:
            self.media.append((path, ext))
        k = [m[0] for m in self.media].index(path) + 1
        rid = f"rImg{len(rels) + 1}"
        rels.append((rid, "image", f"../media/image{k}.{ext}"))
        cx, cy = fit(pw * 9525, ph * 9525, w, h, grow=True)
        return (f'<p:pic><p:nvPicPr><p:cNvPr id="{n}" name="Picture {n}" descr="{q(alt)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                f'<p:spPr>{xfrm(x + (w - cx) // 2, y + (h - cy) // 2, cx, cy)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')

    def slide(self, num, s):
        links, rels, shapes, ids = [], [], [], iter(range(2, 999))
        title = s["title"]
        tsize = 32 if len(plain(title)) <= 48 else 28 if len(plain(title)) <= 80 else 24
        shapes.append(placeholder(next(ids), "Title", 'type="title"', MARGIN, TITLE_Y, BODY_W, TITLE_H,
                                  f'<a:p>{self.runs(title, tsize, links, bold=True, color=INK)}</a:p>', anchor="b"))
        shapes.append(bar(next(ids), MARGIN, TITLE_Y + TITLE_H + int(0.08 * INCH), int(1.1 * INCH), int(0.05 * INCH)))
        paras = self.paragraphs([b for b in s["items"] if b[0] in ("p", "h", "quote", "code", "list")])
        tables = [b for b in s["items"] if b[0] == "table"]
        images = [b for b in s["items"] if b[0] == "img"]
        side = bool(images) and bool(paras or tables)
        main_w = int(BODY_W * 0.54) if side else BODY_W

        def table_size(t):
            return 14 if len(t[1]) <= 8 else 12 if len(t[1]) <= 12 else 10

        tables_h = sum(int(table_size(t) * 2.1 * PT) * len(t[1]) + int(0.15 * INCH) for t in tables)
        text_h = 0
        for size in (24, 20, 18, 16, 14, 12):
            text_h = self.text_height(paras, size, main_w)
            if text_h + tables_h <= BODY_H:
                break
        else:
            WARNINGS.append(f"slide {num} ({plain(title)[:40]!r}) has more than fits; split it into two slides")
        y = BODY_Y
        if paras:
            shapes.append(placeholder(next(ids), "Content", 'idx="1"', MARGIN, y, main_w, max(text_h, int(0.4 * INCH)), self.text_xml(paras, size, links)))
            y += text_h + int(0.2 * INCH)
        for t in tables:
            xml, h = self.table_xml(next(ids), t[1], t[2], MARGIN, y, main_w, table_size(t), links)
            shapes.append(xml)
            y += h + int(0.15 * INCH)
            self.counts["tables"] += 1
            if len(t[1]) > 14:
                WARNINGS.append(f"slide {num}: a table with {len(t[1])} rows will not be readable; cut it or split it")
        if images:
            if side:
                x0, w, each = MARGIN + int(BODY_W * 0.58), BODY_W - int(BODY_W * 0.58), BODY_H // len(images)
                boxes = [(x0, BODY_Y + k * each, w, each - int(0.1 * INCH)) for k in range(len(images))]
            else:
                each = BODY_W // len(images)
                boxes = [(MARGIN + k * each, BODY_Y, each - int(0.1 * INCH), BODY_H) for k in range(len(images))]
            for b, box in zip(images, boxes):
                shapes.append(self.picture(next(ids), b[1], b[2], *box, rels))
                self.counts["images"] += 1
        rels = [("rId1", "slideLayout", "../slideLayouts/slideLayout2.xml")] + rels
        rels += [(f"rLink{k}", "hyperlink", u, True) for k, u in enumerate(links, 1)]
        return shapes, rels

    def title_slide(self, title, subtitle):
        links = []
        size = 44 if len(plain(title)) <= 40 else 36
        shapes = [placeholder(2, "Title", 'type="ctrTitle"', MARGIN, int(2.0 * INCH), BODY_W, int(1.6 * INCH),
                              f'<a:p>{self.runs(title, size, links, bold=True, color=INK)}</a:p>', anchor="b"),
                  bar(3, MARGIN, int(3.75 * INCH), int(1.6 * INCH), int(0.06 * INCH))]
        if subtitle:
            body = "".join(f'<a:p><a:pPr marL="0" indent="0"><a:buNone/></a:pPr>{self.runs(t, 20, links, color=GREY)}</a:p>' for t in subtitle)
            shapes.append(placeholder(4, "Subtitle", 'type="subTitle" idx="1"', MARGIN, int(4.0 * INCH), BODY_W, int(1.5 * INCH), body))
        return shapes, [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")] + [(f"rLink{k}", "hyperlink", u, True) for k, u in enumerate(links, 1)]


def split_slides(blocks):
    deck, slides, cur, in_notes = {"title": None, "subtitle": []}, [], None, False
    for b in blocks:
        k = b[0]
        if k == "h" and b[1] == 1 and deck["title"] is None and not slides:
            deck["title"] = b[2]
            continue
        if k == "h" and b[1] <= 2:
            cur, in_notes = {"title": b[2], "items": [], "notes": []}, False
            slides.append(cur)
            continue
        if k in ("hr", "pagebreak"):
            continue
        if cur is None:
            if deck["title"] is not None and k == "p":
                deck["subtitle"].append(b[1])
                continue
            cur = {"title": "", "items": [], "notes": []}
            slides.append(cur)
        if k == "p" and re.match(r"(?i)^(speaker\s+)?notes?\s*:", b[1]):
            in_notes = True
            rest = b[1].split(":", 1)[1].strip()
            if rest:
                cur["notes"].append(rest)
            continue
        if in_notes:
            if k in ("p", "quote"):
                cur["notes"].append(b[1])
            elif k == "list":
                cur["notes"] += ["- " + t for _, _, t in b[1]]
            continue
        cur["items"].append(b)
    return deck, slides


def theme_xml(name):
    solid = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    accents = "".join(f'<a:accent{i}><a:srgbClr val="{c}"/></a:accent{i}>' for i, c in enumerate(PALETTE[:6], 1))
    fonts = f'<a:latin typeface="{FONT}"/><a:ea typeface=""/><a:cs typeface=""/>'
    return (f'{XML}<a:theme xmlns:a="{A_NS}" name="{name}"><a:themeElements><a:clrScheme name="{name}">'
            f'<a:dk1><a:srgbClr val="{INK}"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="444444"/></a:dk2><a:lt2><a:srgbClr val="{SHADE}"/></a:lt2>'
            f'{accents}<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink></a:clrScheme>'
            f'<a:fontScheme name="{name}"><a:majorFont>{fonts}</a:majorFont><a:minorFont>{fonts}</a:minorFont></a:fontScheme>'
            f'<a:fmtScheme name="{name}"><a:fillStyleLst>{solid * 3}</a:fillStyleLst><a:lnStyleLst>'
            + "".join(f'<a:ln w="{w}">{solid}</a:ln>' for w in (6350, 12700, 19050)) +
            '</a:lnStyleLst><a:effectStyleLst>' + "<a:effectStyle><a:effectLst/></a:effectStyle>" * 3 +
            f'</a:effectStyleLst><a:bgFillStyleLst>{solid * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def build_pptx(src, out, a):
    blocks = parse(open(src, encoding="utf-8").read())
    if not blocks:
        fail(f"{src} is empty")
    meta, slides = split_slides(blocks)
    if a.title:
        meta["title"] = a.title
    d = Deck(os.path.dirname(src))
    white = '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
    parts, pages = {}, []
    if meta["title"]:
        pages.append((d.title_slide(meta["title"], meta["subtitle"]), []))
    for s in slides:
        pages.append((d.slide(len(pages) + 1, s), s["notes"]))
    if not pages:
        fail(f"{src} has no slides. Start each slide with a ## heading.")
    P = f"{OFFICE}.presentationml"
    over = [("/ppt/presentation.xml", f"{P}.presentation.main+xml"), ("/ppt/slideMasters/slideMaster1.xml", f"{P}.slideMaster+xml"),
            ("/ppt/slideLayouts/slideLayout1.xml", f"{P}.slideLayout+xml"), ("/ppt/slideLayouts/slideLayout2.xml", f"{P}.slideLayout+xml"),
            ("/ppt/theme/theme1.xml", f"{OFFICE}.theme+xml"), ("/docProps/core.xml", CORE_TYPE)]
    any_notes = any(n for _, n in pages)
    for n, ((shapes, rels), notes) in enumerate(pages, 1):
        if notes:
            body = "".join(f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{escape(plain(t))}</a:t></a:r></a:p>' for t in notes)
            parts[f"ppt/notesSlides/notesSlide{n}.xml"] = (
                f'{XML}<p:notes {P_NS}><p:cSld><p:spTree>{GROUP}'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr>'
                '<p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
                f'<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{body}</p:txBody></p:sp></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')
            parts[f"ppt/notesSlides/_rels/notesSlide{n}.xml.rels"] = rels_xml(
                [("rId1", "notesMaster", "../notesMasters/notesMaster1.xml"), ("rId2", "slide", f"../slides/slide{n}.xml")])
            over.append((f"/ppt/notesSlides/notesSlide{n}.xml", f"{P}.notesSlide+xml"))
            rels = rels + [("rNotes", "notesSlide", f"../notesSlides/notesSlide{n}.xml")]
            d.counts["with notes"] += 1
        parts[f"ppt/slides/slide{n}.xml"] = (f'{XML}<p:sld {P_NS}><p:cSld><p:spTree>{GROUP}{"".join(shapes)}</p:spTree></p:cSld>'
                                             '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
        parts[f"ppt/slides/_rels/slide{n}.xml.rels"] = rels_xml(rels)
        over.append((f"/ppt/slides/slide{n}.xml", f"{P}.slide+xml"))
    d.counts["slides"] = len(pages)

    def box(n, name, kind, x, y, w, h, text, sz):
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph {kind}/></p:nvPr></p:nvSpPr>'
                f'<p:spPr>{xfrm(x, y, w, h)}</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="{sz}"/><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')

    def layout(kind, name, shapes):
        return (f'{XML}<p:sldLayout {P_NS} type="{kind}" preserve="1"><p:cSld name="{name}"><p:spTree>{GROUP}{shapes}</p:spTree></p:cSld>'
                '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')

    levels = "".join(f'<a:lvl{i}pPr marL="{285750 * i}" indent="-285750"><a:buFont typeface="Arial"/><a:buChar char="{BULLETS[min(i, 4) - 1]}"/>'
                     f'<a:defRPr sz="{2000 - 200 * (i - 1)}"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/></a:defRPr></a:lvl{i}pPr>'
                     for i in range(1, 6))
    parts["ppt/slideMasters/slideMaster1.xml"] = (
        f'{XML}<p:sldMaster {P_NS}><p:cSld>{white}<p:spTree>{GROUP}'
        + box(2, "Title Placeholder", 'type="title"', MARGIN, TITLE_Y, BODY_W, TITLE_H, "Title", 3200)
        + box(3, "Text Placeholder", 'type="body" idx="1"', MARGIN, BODY_Y, BODY_W, BODY_H, "Text", 2000)
        + f'</p:spTree></p:cSld><p:clrMap {CLR_MAP}/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/><p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="3200" b="1"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mj-lt"/></a:defRPr></a:lvl1pPr></p:titleStyle>'
        f'<p:bodyStyle>{levels}</p:bodyStyle><p:otherStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:otherStyle></p:txStyles></p:sldMaster>')
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = rels_xml(
        [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "slideLayout", "../slideLayouts/slideLayout2.xml"), ("rId3", "theme", "../theme/theme1.xml")])
    parts["ppt/slideLayouts/slideLayout1.xml"] = layout(
        "title", "Title Slide",
        box(2, "Title", 'type="ctrTitle"', MARGIN, int(2.0 * INCH), BODY_W, int(1.6 * INCH), "Title", 4400)
        + box(3, "Subtitle", 'type="subTitle" idx="1"', MARGIN, int(4.0 * INCH), BODY_W, int(1.5 * INCH), "Subtitle", 2000))
    parts["ppt/slideLayouts/slideLayout2.xml"] = layout(
        "obj", "Title and Content",
        box(2, "Title", 'type="title"', MARGIN, TITLE_Y, BODY_W, TITLE_H, "Title", 3200)
        + box(3, "Content", 'idx="1"', MARGIN, BODY_Y, BODY_W, BODY_H, "Text", 2000))
    for k in (1, 2):
        parts[f"ppt/slideLayouts/_rels/slideLayout{k}.xml.rels"] = rels_xml([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")])
    parts["ppt/theme/theme1.xml"] = theme_xml("Plain")
    pres_rels, notes_master = [("rId1", "slideMaster", "slideMasters/slideMaster1.xml")], ""
    if any_notes:
        parts["ppt/notesMasters/notesMaster1.xml"] = (
            f'{XML}<p:notesMaster {P_NS}><p:cSld>{white}<p:spTree>{GROUP}'
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr>'
            f'<p:nvPr><p:ph type="sldImg" idx="2"/></p:nvPr></p:nvSpPr><p:spPr>{xfrm(685800, 685800, 5486400, 3086100)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:sp>'
            + box(3, "Notes Placeholder", 'type="body" sz="quarter" idx="3"', 685800, 4400550, 5486400, 3600450, "Notes", 1200)
            + f'</p:spTree></p:cSld><p:clrMap {CLR_MAP}/></p:notesMaster>')
        parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = rels_xml([("rId1", "theme", "../theme/theme2.xml")])
        parts["ppt/theme/theme2.xml"] = theme_xml("Notes")
        over += [("/ppt/notesMasters/notesMaster1.xml", f"{P}.notesMaster+xml"), ("/ppt/theme/theme2.xml", f"{OFFICE}.theme+xml")]
        pres_rels.append(("rId2", "notesMaster", "notesMasters/notesMaster1.xml"))
        notes_master = '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
    ids = ""
    for n in range(1, len(pages) + 1):
        pres_rels.append((f"rId{n + 2}", "slide", f"slides/slide{n}.xml"))
        ids += f'<p:sldId id="{255 + n}" r:id="rId{n + 2}"/>'
    pres_rels.append((f"rId{len(pages) + 3}", "theme", "theme/theme1.xml"))
    parts["ppt/presentation.xml"] = (f'{XML}<p:presentation {P_NS} saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
                                     f'{notes_master}<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="{SW}" cy="{SH}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    parts["ppt/_rels/presentation.xml.rels"] = rels_xml(pres_rels)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types_xml(over, [e for _, e in d.media]))
        z.writestr("_rels/.rels", rels_xml([("rId1", "officeDocument", "ppt/presentation.xml"), ("rId2", CORE_REL, "docProps/core.xml")]))
        z.writestr("docProps/core.xml", core_xml(plain(meta["title"] or "")))
        for name, data in parts.items():
            z.writestr(name, data)
        for k, (path, ext) in enumerate(d.media, 1):
            z.write(path, f"ppt/media/image{k}.{ext}")
    return ", ".join(f"{v} {k}" for k, v in d.counts.items() if v)


# --------------------------------------------------------------------- PDF

def office():
    places = ["/Applications/LibreOffice.app/Contents/MacOS/soffice"]
    if sys.platform == "win32":
        places = [os.path.join(os.environ.get(v, ""), "LibreOffice", "program", "soffice.exe") for v in ("ProgramFiles", "ProgramFiles(x86)")]
    return shutil.which("soffice") or shutil.which("libreoffice") or next((p for p in places if os.path.exists(p)), None)


def convert(src, fmt, outdir, soft=False):
    """Run LibreOffice to convert src into outdir. soft=True raises RuntimeError instead of exiting."""
    def stop(msg):
        if soft:
            raise RuntimeError(msg)
        fail(msg)
    exe = office()
    if not exe:
        stop("PDF output needs LibreOffice, which was not found. Tell the user; do not try to install it yourself.")
    profile = tempfile.mkdtemp(prefix="make-lo-profile-")
    fonts = os.path.join(profile, "user", "fonts")
    os.makedirs(fonts)
    for d in (FONT_DIRS if sys.platform == "darwin" else ()):      # elsewhere LibreOffice finds the system's fonts itself
        d = os.path.expanduser(d)
        for name in (os.listdir(d) if os.path.isdir(d) else ()):
            wanted = name.lower().startswith(FONT_NAMES) or not d.startswith("/System")
            if wanted and name.lower().endswith((".ttf", ".ttc", ".otf")) and not os.path.lexists(os.path.join(fonts, name)):
                os.symlink(os.path.join(d, name), os.path.join(fonts, name))
    r = None
    try:
        r = subprocess.run([exe, "-env:UserInstallation=" + pathlib.Path(profile).as_uri(), "--headless", "--convert-to", fmt, "--outdir", outdir, src],
                           capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        stop("LibreOffice took longer than five minutes and was stopped")
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    done = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + "." + fmt.split(":")[0])
    if not os.path.exists(done):
        stop("LibreOffice could not convert the file: " + (r.stderr.strip() or r.stdout.strip() or "no output")[:300])
    return done


def build_pdf(src, out, a):
    ext = os.path.splitext(src)[1].lower()
    tmp = tempfile.mkdtemp(prefix="make-pdf-")
    try:
        if ext in (".md", ".markdown", ".txt"):
            stage = os.path.join(tmp, "document.docx")
            note = build_docx(src, stage, a)
        elif ext in (".docx", ".doc", ".odt", ".rtf", ".xlsx", ".ods", ".pptx", ".odp", ".html", ".htm"):
            stage, note = src, f"converted from {ext}"
        else:
            fail(f"cannot make a PDF from a {ext} file")
        shutil.move(convert(stage, "pdf", tmp), out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    WARNINGS[:] = [w for w in WARNINGS if "contents list" not in w]
    pages = len(re.findall(rb"/Type\s*/Page[^s]", open(out, "rb").read()))
    return note + (f"; {pages} pages" if pages else "")


# -------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="kind", required=True)
    for kind in ("docx", "pdf", "pptx"):
        p = sub.add_parser(kind)
        p.add_argument("source")
        p.add_argument("--out", required=True)
        p.add_argument("--title", help="title (default: the first # heading)")
        p.add_argument("--force", action="store_true", help="replace an existing file")
        if kind != "pptx":
            p.add_argument("--subtitle")
            p.add_argument("--author")
            p.add_argument("--date")
            p.add_argument("--cover", action="store_true", help="put the title, subtitle, author and date on a page of their own")
            p.add_argument("--toc", action="store_true", help="add a contents list after the title")
            p.add_argument("--page-numbers", action="store_true")
            p.add_argument("--header", help="text at the top right of every page")
            p.add_argument("--footer", help="text at the bottom of every page")
            p.add_argument("--paper", choices=sorted(PAPER), default="letter")
            p.add_argument("--landscape", action="store_true")
    p = sub.add_parser("xlsx")
    p.add_argument("sources", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--no-header", action="store_true", help="the first row is data, not column names")
    p.add_argument("--format", action="append", metavar="[SHEET!]COLS=FORMAT",
                   help="number format for columns, e.g. C:E=money. Names: money, int, percent, date, text; or an Excel format code")
    p.add_argument("--total-row", nargs="*", metavar="SHEET", help="make the last row bold with a rule above it (all sheets, or the ones named)")
    p.add_argument("--chart", action="append", metavar="SPEC",
                   help='"kind=bar|line|pie x=A y=B,C title=Text [sheet=Name] [rows=2-13]"')
    p.add_argument("--force", action="store_true")
    a = ap.parse_args()

    srcs = a.sources if a.kind == "xlsx" else [a.source]
    srcs = [os.path.abspath(os.path.expanduser(s)) for s in srcs]
    for s in srcs:
        if not os.path.isfile(s):
            fail(f"no such file: {s}")
    out = out_path(a.out, "." + a.kind, a.force)
    is_md = os.path.splitext(srcs[0])[1].lower() in (".md", ".markdown", ".txt")
    if a.kind == "docx":
        if not is_md:
            fail("docx is made from a Markdown file. Write the content as .md first. To change an existing .docx, use edit.py.")
        note = build_docx(srcs[0], out, a)
    elif a.kind == "pptx":
        if not is_md:
            fail("pptx is made from a Markdown file. Write the slides as .md first. To change an existing .pptx, use edit.py.")
        note = build_pptx(srcs[0], out, a)
    elif a.kind == "xlsx":
        note = build_xlsx(srcs, out, a)
    else:
        note = build_pdf(srcs[0], out, a)
    print(f"created: {out}")
    print(f"size:    {os.path.getsize(out):,} bytes")
    print(f"content: {note}")
    for w in WARNINGS:
        print(f"warning: {w}")
    print("check:   read it back with extract.py and confirm it says what you meant before telling the user it is done.")


if __name__ == "__main__":
    main()
