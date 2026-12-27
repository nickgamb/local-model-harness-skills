#!/usr/bin/env python3
"""Check, look at and build diagrams.

  diagram.py check  PICTURE.svg                      measure it: text that does not fit, overlaps, loose arrows, cut-off parts
  diagram.py render PICTURE.svg [--out PICTURE.png] [--width 1400]
                                                     make a PNG to look at, or to put in a Word file or a deck
  diagram.py draw   SOURCE.mmd --out PICTURE.svg [--title TEXT]
                                                     place and draw a flowchart or sequence diagram from Mermaid text

Nothing here uses the network or installs anything. Files are never replaced
unless --force is given.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.platform == "win32":
    _roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if os.environ.get(v)]
    BROWSERS = tuple(os.path.join(r, p) for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                                                  r"BraveSoftware\Brave-Browser\Application\brave.exe") for r in _roots)
elif sys.platform == "darwin":
    BROWSERS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")
else:
    BROWSERS = tuple(p for p in (shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable", "brave-browser")) if p)


def file_url(path):
    import pathlib
    return pathlib.Path(path).resolve().as_uri()

JXA_RENDER = r"""
ObjC.import('AppKit');
function run(argv) {
  var img = $.NSImage.alloc.initWithContentsOfFile(argv[0]);
  if (img.isNil()) return 'error';
  var W = Number(argv[2]), H = Number(argv[3]);
  var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
    null, W, H, 8, 4, true, false, $.NSCalibratedRGBColorSpace, 0, 0);
  $.NSGraphicsContext.saveGraphicsState;
  $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep));
  $.NSColor.whiteColor.set; $.NSRectFill($.NSMakeRect(0, 0, W, H));
  img.drawInRect($.NSMakeRect(0, 0, W, H));
  $.NSGraphicsContext.restoreGraphicsState;
  return rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({})).writeToFileAtomically(argv[1], true) ? 'ok' : 'error';
}
"""


def fail(msg):
    sys.exit("diagram.py: " + msg)


def source(path, kinds):
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        fail(f"no such file: {path}")
    if not p.lower().endswith(kinds):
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


def svg_size(path):
    """(width, height) of the drawing in its own units."""
    head = open(path, encoding="utf-8", errors="replace").read(20000)
    tag = re.search(r"<svg\b[^>]*>", head, re.S)
    if not tag:
        fail(f"{path} has no <svg> element")
    vb = re.search(r'viewBox\s*=\s*["\']([^"\']+)', tag.group(0))
    if vb:
        v = [float(x) for x in re.findall(r"-?\d*\.?\d+", vb.group(1))]
        if len(v) == 4 and v[2] > 0 and v[3] > 0:
            return v[2], v[3]
    w = re.search(r'\bwidth\s*=\s*["\']([\d.]+)', tag.group(0))
    h = re.search(r'\bheight\s*=\s*["\']([\d.]+)', tag.group(0))
    if w and h:
        return float(w.group(1)), float(h.group(1))
    return 800.0, 600.0


def render(src, out, width):
    """SVG -> PNG. Returns the name of what drew it."""
    w, h = svg_size(src)
    width = max(200, min(int(width), 4000))
    height = max(1, round(width * h / w))
    if height > 8000:
        height, width = 8000, max(1, round(8000 * w / h))
    browser = next((b for b in BROWSERS if os.path.exists(b)), None)
    if os.environ.get("DIAGRAM_NO_BROWSER"):               # macOS only: use the built-in renderer and never start a browser
        browser = None
    tmp = tempfile.mkdtemp(prefix="diagram-render-")
    try:
        if browser:
            # An <img> tag shows the file the way a document or a web page would: no scripts, nothing fetched.
            page = os.path.join(tmp, "page.html")
            with open(page, "w", encoding="utf-8") as f:
                f.write(f'<!doctype html><html><body style="margin:0;background:#fff"><img src="{file_url(src)}" '
                        f'style="display:block;width:{width}px;height:{height}px"></body></html>')
            shot = os.path.join(tmp, "shot.png")
            try:
                subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                                "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                                "--use-mock-keychain", "--password-store=basic",   # never ask for the system keychain or wallet
                                "--disable-background-networking", "--disable-component-update",
                                "--host-resolver-rules=MAP * ~NOTFOUND", f"--user-data-dir={os.path.join(tmp, 'profile')}",
                                "--force-device-scale-factor=1", f"--window-size={width},{height}",
                                f"--screenshot={shot}", file_url(page)],
                               capture_output=True, text=True, timeout=90)
            except subprocess.TimeoutExpired:
                pass
            if os.path.exists(shot) and os.path.getsize(shot) > 200:
                shutil.move(shot, out)
                return os.path.basename(browser), width, height
        if sys.platform != "darwin":
            fail("could not draw the file: no Chrome or Edge browser was found, or it produced no picture. Tell the user.")
        script = os.path.join(tmp, "render.js")
        with open(script, "w") as f:
            f.write(JXA_RENDER)
        r = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", script, src, out, str(width), str(height)],
                           capture_output=True, text=True, timeout=90)
        if r.stdout.strip() != "ok" or not os.path.exists(out):
            fail("could not draw the file. Run check on it first: it may not be valid SVG.")
        return "macOS", width, height
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def report(path):
    """Print the check of an SVG. Returns the number of errors and warnings."""
    import dg_check
    headline, findings = dg_check.check(path)
    print(f"checked: {path}")
    print(f"found:   {headline}")
    width = max((len(level) for level, _ in findings), default=0)
    for level, msg in findings[:40]:
        print(f"{level:<{width}}  {msg}")
    if len(findings) > 40:
        print(f"... and {len(findings) - 40} more")
    errors = sum(1 for level, _ in findings if level == "ERROR")
    warns = sum(1 for level, _ in findings if level == "WARN")
    notes = len(findings) - errors - warns
    if errors or warns:
        print(f"result:  {errors} error{'s' if errors != 1 else ''}, {warns} warning{'s' if warns != 1 else ''}, {notes} note{'s' if notes != 1 else ''}. "
              "Fix the errors and warnings and run check again. A warning you judge wrong after looking at the picture can stay; say so.")
    else:
        print(f"result:  nothing wrong found by measuring ({notes} note{'s' if notes != 1 else ''}). Now render it and look: "
              "measuring cannot tell whether the layout reads well.")
    return errors, warns


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("svg")
    p = sub.add_parser("render")
    p.add_argument("svg")
    p.add_argument("--out")
    p.add_argument("--width", type=int, default=1400)
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("draw")
    p.add_argument("source")
    p.add_argument("--out", required=True)
    p.add_argument("--title")
    p.add_argument("--force", action="store_true")
    a = ap.parse_args()

    if a.cmd == "check":
        errors, _ = report(source(a.svg, (".svg",)))
        sys.exit(1 if errors else 0)
    if a.cmd == "render":
        src = source(a.svg, (".svg",))
        if a.out:
            out = target(a.out, ".png", a.force)
        else:
            folder = os.path.join(tempfile.gettempdir(), "opencode-diagrams")
            os.makedirs(folder, exist_ok=True)
            out = os.path.join(folder, f"{os.path.basename(src)}.{hashlib.sha1(src.encode()).hexdigest()[:6]}.png")
        engine, w, h = render(src, out, a.width)
        print(f"image:   {out}")
        print(f"size:    {w} x {h} pixels, drawn by {engine}")
        if engine == "macOS":
            print("caution: no Chrome-family browser was found, so the macOS picture engine drew this. It does not draw <marker> arrowheads or some CSS.")
        print("next:    open the image with the read tool and look at it before telling the user the diagram is done.")
        return
    if a.cmd == "draw":
        import dg_draw
        src = source(a.source, (".mmd", ".mermaid", ".txt", ".md"))
        out = target(a.out, ".svg", a.force)
        try:
            svg, note, warnings = dg_draw.draw(open(src, encoding="utf-8").read(), title=a.title)
        except dg_draw.SourceError as e:
            fail(str(e))
        with open(out, "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"created: {out}")
        print(f"content: {note}")
        for w in warnings:
            print(f"warning: {w}")
        report(out)
        return


if __name__ == "__main__":
    main()
