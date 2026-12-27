#!/usr/bin/env python3
"""Run every skill script for real, in a throwaway home folder.

    python tests/smoke.py

Works on Windows, macOS and Linux with nothing installed beyond Python. Steps
that need an optional program (LibreOffice, a Chromium-family browser, the
PyMuPDF package) are reported as SKIP when it is missing, not as failures.
Exits 1 if any step that could run did not pass.
"""
import importlib.util, json, os, shutil, sqlite3, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SK = os.path.join(ROOT, "skills")
TMP = tempfile.mkdtemp(prefix="kit-smoke-")
HOME = os.path.join(TMP, "home")
WORK = os.path.join(TMP, "work")
os.makedirs(HOME); os.makedirs(WORK)
ENV = dict(os.environ, HOME=HOME, USERPROFILE=HOME, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
ENV.pop("XDG_DATA_HOME", None)
results = []


def run(name, script, *args, expect=None, makes=None, needs=None, reads=None):
    """Run one script. needs: a reason to skip, or None. reads: a file whose text must contain expect."""
    if needs:
        results.append(("SKIP", name, needs)); print(f"SKIP  {name}: {needs}"); return ""
    r = subprocess.run([sys.executable, os.path.join(SK, script), *args], cwd=WORK, env=ENV,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    out = (r.stdout or "") + (r.stderr or "")
    shown = out
    if reads and os.path.exists(os.path.join(WORK, reads)):
        shown = open(os.path.join(WORK, reads), encoding="utf-8", errors="replace").read()
    why = None
    if r.returncode != 0:
        why = f"exit code {r.returncode}"
    elif expect and expect.lower() not in shown.lower():
        why = f"output lacks {expect!r}"
    elif makes and not (os.path.exists(os.path.join(WORK, makes)) and os.path.getsize(os.path.join(WORK, makes)) > 0):
        why = f"{makes} was not written"
    results.append(("FAIL" if why else "ok", name, why or ""))
    print(f"{'FAIL' if why else 'ok  '}  {name}" + (f": {why}\n      " + out.strip()[-600:].replace("\n", "\n      ") if why else ""))
    return out


def write(name, text):
    with open(os.path.join(WORK, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# ---- what is available on this machine ------------------------------------
spec = importlib.util.spec_from_file_location("diagram", os.path.join(SK, "diagrams", "scripts", "diagram.py"))
have_pymupdf = importlib.util.find_spec("fitz") is not None or importlib.util.find_spec("pymupdf") is not None
mac = sys.platform == "darwin"
office = shutil.which("soffice") or shutil.which("libreoffice") or next((p for p in (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    os.path.join(os.environ.get("ProgramFiles", "C:/Program Files"), "LibreOffice", "program", "soffice.exe")) if os.path.exists(p)), None)
browser = next((p for p in (
    shutil.which("google-chrome"), shutil.which("google-chrome-stable"), shutil.which("chromium"), shutil.which("chromium-browser"),
    shutil.which("microsoft-edge"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    os.path.join(os.environ.get("ProgramFiles", "C:/Program Files"), "Google", "Chrome", "Application", "chrome.exe"),
    os.path.join(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"), "Microsoft", "Edge", "Application", "msedge.exe"))
    if p and os.path.exists(p)), None)
no_office = None if office else "LibreOffice not found"
no_pdf_engine = None if (mac or have_pymupdf) else "PyMuPDF not installed (python -m pip install pymupdf)"
no_render = None if (browser or mac) else "no Chrome, Chromium or Edge found"
if os.environ.get("DIAGRAM_NO_BROWSER"):
    ENV["DIAGRAM_NO_BROWSER"] = "1"; browser = None; no_render = None if mac else "DIAGRAM_NO_BROWSER is set and this is not a Mac"
print(f"platform {sys.platform}, Python {sys.version.split()[0]} | LibreOffice: {bool(office)} | browser: {bool(browser)} | PyMuPDF: {have_pymupdf}\n")

# ---- a small transcript database, shaped like OpenCode's -------------------
dbdir = os.path.join(HOME, ".local", "share", "opencode"); os.makedirs(dbdir)
con = sqlite3.connect(os.path.join(dbdir, "opencode.db"))
con.executescript("""
create table session_v2 (id text primary key, parent_id text, title text, time_created integer, time_updated integer);
create table session_message (id text primary key, session_id text, type text, seq integer, time_created integer, time_updated integer, data text);
create table session_part (message_id text, session_id text, ordinal integer, type text, call_id text, time_created integer, time_updated integer, data text);
""")
now = int(time.time() * 1000)
con.execute("insert into session_v2 values ('ses_smoke1', null, 'Smoke test session', ?, ?)", (now - 60000, now))
con.execute("insert into session_message values ('m1', 'ses_smoke1', 'user', 1, ?, ?, ?)", (now - 50000, now - 50000, json.dumps({"text": "hello, what is a cache hit ratio?"})))
con.execute("insert into session_message values ('m2', 'ses_smoke1', 'assistant', 2, ?, ?, ?)", (now - 40000, now - 40000, json.dumps({"agent": "main"})))
con.execute("insert into session_part values ('m2', 'ses_smoke1', 0, 'text', null, ?, ?, ?)", (now - 40000, now - 40000, json.dumps({"type": "text", "text": "The share of lookups served from the cache."})))
con.commit(); con.close()

# ---- recall and remember ---------------------------------------------------
run("recall: list sessions", "recall/scripts/recall.py", "sessions", expect="Smoke test session")
run("recall: search", "recall/scripts/recall.py", "search", "cache hit", expect="ses_smoke1")
run("recall: replay", "recall/scripts/recall.py", "replay", "ses_smoke1", "1", "2", expect="served from the cache")
run("remember: add", "remember/scripts/memory.py", "add", "--kind", "question", "--topic", "smoke", "--summary", "Does the smoke test pass on this machine?")
run("remember: walk", "remember/scripts/memory.py", "walk", expect="smoke test pass")
run("remember: audit", "remember/scripts/memory.py", "audit")

# ---- documents -------------------------------------------------------------
write("report.md", "# Smoke report\n\nA paragraph with **bold** and a [link](https://example.com).\n\n## Table\n\n| Item | Cost |\n|---|---:|\n| Tea | 3.50 |\n| Cake | 4.25 |\n\n- one\n- two\n")
write("costs.csv", "Item,Cost\nTea,3.50\nCake,4.25\n")
write("deck.md", "# Smoke deck\n\n## First slide\n\n- a point\n- another point\n\n## Second slide\n\nSome text.\n")
write("more.md", "An appended paragraph.\n")
run("documents: make Word", "documents/scripts/make.py", "docx", "report.md", "--out", "report.docx", makes="report.docx")
run("documents: make Excel", "documents/scripts/make.py", "xlsx", "costs.csv", "--out", "costs.xlsx", "--total-row", makes="costs.xlsx")
run("documents: make PowerPoint", "documents/scripts/make.py", "pptx", "deck.md", "--out", "deck.pptx", makes="deck.pptx")
run("documents: read Word", "documents/scripts/extract.py", "report.docx", "--out", "report.docx.txt", reads="report.docx.txt", expect="Smoke report")
run("documents: read Excel", "documents/scripts/extract.py", "costs.xlsx", "--out", "costs.xlsx.txt", reads="costs.xlsx.txt", expect="Cake")
run("documents: read PowerPoint", "documents/scripts/extract.py", "deck.pptx", "--out", "deck.pptx.txt", reads="deck.pptx.txt", expect="First slide")
run("documents: change Word", "documents/scripts/edit.py", "docx", "report.docx", "--out", "report2.docx", "--replace", "Smoke report", "Changed report", "--append", "more.md", makes="report2.docx")
run("documents: read changed Word", "documents/scripts/extract.py", "report2.docx", "--out", "report2.docx.txt", reads="report2.docx.txt", expect="Changed report")
run("documents: make PDF", "documents/scripts/make.py", "pdf", "report.md", "--out", "report.pdf", makes="report.pdf", needs=no_office)
have_pdf = os.path.exists(os.path.join(WORK, "report.pdf"))
no_pdf = no_pdf_engine or (None if have_pdf else "no PDF to work on (making one needs LibreOffice)")
run("documents: read PDF", "documents/scripts/extract.py", "report.pdf", "--out", "report.pdf.txt", reads="report.pdf.txt", expect="Smoke report", needs=no_pdf)
run("documents: PDF info", "documents/scripts/pdftool.py", "info", "report.pdf", expect="page", needs=no_pdf)
run("documents: merge PDFs", "documents/scripts/pdftool.py", "merge", "report.pdf", "report.pdf", "--out", "both.pdf", makes="both.pdf", needs=no_pdf)
run("documents: pick PDF pages", "documents/scripts/pdftool.py", "pages", "both.pdf", "--keep", "1", "--out", "one.pdf", makes="one.pdf", needs=no_pdf)

# ---- diagrams --------------------------------------------------------------
write("flow.mmd", "flowchart LR\n  A[Request] --> B[Gateway]\n  B --> C[Service]\n  B --> D[Audit log]\n")
run("diagrams: draw", "diagrams/scripts/diagram.py", "draw", "flow.mmd", "--out", "flow.svg", makes="flow.svg")
run("diagrams: check", "diagrams/scripts/diagram.py", "check", "flow.svg")
run("diagrams: render to PNG", "diagrams/scripts/diagram.py", "render", "flow.svg", "--out", "flow.png", makes="flow.png", needs=no_render)

# ---- installer -------------------------------------------------------------
dest = os.path.join(TMP, "dest")
r = subprocess.run([sys.executable, os.path.join(ROOT, "install.py"), "--dest", dest], env=ENV, capture_output=True, text=True)
ok = r.returncode == 0 and os.path.exists(os.path.join(dest, "skills", "research", "SKILL.md")) and os.path.exists(os.path.join(dest, "AGENTS.md"))
results.append(("ok" if ok else "FAIL", "installer: full install", "" if ok else r.stdout[-300:] + r.stderr[-300:]))
print(f"{'ok  ' if ok else 'FAIL'}  installer: full install")

shutil.rmtree(TMP, ignore_errors=True)
n = {k: sum(1 for r in results if r[0] == k) for k in ("ok", "SKIP", "FAIL")}
print(f"\n{n['ok']} passed, {n['SKIP']} skipped, {n['FAIL']} failed")
sys.exit(1 if n["FAIL"] else 0)
