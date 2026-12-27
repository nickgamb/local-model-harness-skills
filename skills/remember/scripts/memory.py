#!/usr/bin/env python3
"""The memory index: ~/memories/memories.jsonl

  memory.py walk                      what to re-read at the start of a session
  memory.py list [--topic T] [--kind K] [--status S]
  memory.py show ID [ID ...]
  memory.py add --kind K --topic T --summary "..." [--note PATH]
                [--from SEQ] [--to SEQ] [--session ID] [--status S]
  memory.py resolve ID STATUS [--note PATH] [--why "..."]
  memory.py correct ID --summary "..." --why "..."
  memory.py audit

Kinds: fragment, question, rejection, pointer, episode.
`add` fills in the id, today's date, and the session and position it was
written at, so every memory can be traced back into the transcript.
"""
import argparse
import datetime
import glob
import json
import os
import sqlite3
import sys

HOME = os.path.expanduser("~")
PY = "python" if sys.platform == "win32" else "python3"
INDEX = os.path.join(HOME, "memories", "memories.jsonl")
NOTES = os.path.join(HOME, "notes")
DB = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"), "opencode", "opencode.db")
HERE = os.path.dirname(os.path.abspath(__file__))
RECALL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "recall", "scripts", "recall.py")

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))

KINDS = {"fragment": "active", "question": "open", "rejection": "rejected",
         "pointer": "active", "episode": "active"}
STATUSES = {"open", "active", "rejected", "synthesized", "configured", "resolved", "superseded"}
MAX_NEW = 400      # a new summary longer than this belongs in a note
MAX_WARN = 600     # audit flags existing summaries longer than this
ORDER = ["id", "kind", "topic", "summary", "source", "status", "corrected", "resolved"]


def load():
    if not os.path.exists(INDEX):
        return []
    out = []
    for n, line in enumerate(open(INDEX, encoding="utf-8"), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                sys.exit(f"Line {n} of {INDEX} is not valid JSON ({e}). Fix that line before anything else.")
    return out


def dump(e):
    e = {k: e[k] for k in ORDER if k in e} | {k: v for k, v in e.items() if k not in ORDER}
    return json.dumps(e, ensure_ascii=False, separators=(",", ":"))


def save(entries):
    tmp = INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(dump(e) for e in entries) + "\n")
    os.replace(tmp, INDEX)


def db():
    try:
        return sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    except sqlite3.Error:
        return None


def current_session():
    """The session being written from: the most recently active top-level one."""
    con = db()
    if not con:
        return None, None
    try:
        row = con.execute("select id from session_v2 where parent_id is null"
                          " order by time_updated desc limit 1").fetchone()
        if not row:
            return None, None
        seq = con.execute("select max(seq) from session_message where session_id = ?", row).fetchone()[0]
        return row[0], seq
    except sqlite3.Error:
        return None, None


def tilde(path):
    return (path.replace(HOME, "~", 1) if path.startswith(HOME) else path).replace("\\", "/")


def src(e):
    s = e.get("source")
    return s if isinstance(s, dict) else {}


def line(e, full=True, width=110):
    s = e.get("summary", "")
    if not full and len(s) > width:
        s = s[: width - 1] + "…"
    return f"[{e.get('id')}] {s}"


def replay_hint(e):
    s = src(e)
    seq = s.get("seq")
    if s.get("session") and isinstance(seq, list) and len(seq) == 2:
        return f"      replay: {PY} {tilde(RECALL)} replay {s['session']} {seq[0]} {seq[1]}"
    return None


def cmd_walk(a):
    entries = load()
    now = datetime.datetime.now()
    print(f"MEMORY WALK   now: {now.strftime('%A %Y-%m-%d %H:%M')} (local time on this machine)")
    con = db()
    if con:
        try:
            rows = con.execute("select id, title, time_created, time_updated from session_v2"
                               " where parent_id is null order by time_updated desc limit 4").fetchall()
            print("\nSessions, newest first (the first is normally this one):")
            for sid, title, tc, tu in rows:
                f = lambda ms, fmt: datetime.datetime.fromtimestamp(ms / 1000).strftime(fmt)
                print(f"  {sid}  {f(tc, '%Y-%m-%d %H:%M')}–{f(tu, '%H:%M')}  {title}")
        except sqlite3.Error:
            pass
    if not entries:
        print("\nThe index is empty. Nothing to walk yet.")
        return
    live = [e for e in entries if e.get("status") != "superseded"]

    def section(title, rows, full=True, hints=False):
        if not rows:
            return
        print(f"\n== {title}")
        for e in rows:
            print(line(e, full))
            if hints and replay_hint(e):
                print(replay_hint(e))

    frag = [e for e in live if e.get("kind") == "fragment"]
    section("How we work", [e for e in frag if e.get("topic") == "working-style"])
    section("Persona (yours; re-read, and keep what you still endorse)",
            [e for e in frag if e.get("topic") == "persona"], hints=True)
    section("Open questions", [e for e in live if e.get("kind") == "question" and e.get("status") == "open"])
    section("Decided against (do not re-propose)", [e for e in live if e.get("kind") == "rejection"])
    section("Recent episodes (moments worth replaying)",
            [e for e in live if e.get("kind") == "episode"][-5:], hints=True)
    ptr = [e for e in live if e.get("kind") == "pointer"]
    if ptr:
        print("\n== Notes on file (read the note when the topic comes up)")
        for e in ptr:
            print(f"[{e['id']}] {e.get('topic')}  →  {src(e).get('note', '(no note)')}")
    rest = [e for e in frag if e.get("topic") not in ("working-style", "persona")]
    rest += [e for e in live if e.get("kind") == "question" and e.get("status") != "open"]
    section("Other entries (memory.py show ID for the full text)", rest, full=False)
    print(f"\n{len(live)} entries. Take new memories as you go: memory.py add --help")


def cmd_list(a):
    for e in load():
        if a.topic and e.get("topic") != a.topic:
            continue
        if a.kind and e.get("kind") != a.kind:
            continue
        if a.status and e.get("status") != a.status:
            continue
        print(f"{e.get('kind', '?'):9} {e.get('status', '?'):11} {e.get('topic', '?'):28} {line(e, False, 90)}")


def cmd_show(a):
    by = {e.get("id"): e for e in load()}
    for i in a.ids:
        e = by.get(i)
        if not e:
            print(f"[{i}] not found")
            continue
        print(json.dumps(e, ensure_ascii=False, indent=2))
        if replay_hint(e):
            print(replay_hint(e).strip())


def cmd_add(a):
    entries = load()
    if a.kind not in KINDS:
        sys.exit(f"--kind must be one of: {', '.join(KINDS)}")
    status = a.status or KINDS[a.kind]
    if status not in STATUSES:
        sys.exit(f"--status must be one of: {', '.join(sorted(STATUSES))}")
    summary = " ".join(a.summary.split())
    if len(summary) > MAX_NEW:
        sys.exit(f"That summary is {len(summary)} characters; the limit is {MAX_NEW}. Put the detail in a "
                 f"note under ~/notes/ and add a short entry that points at it with --note.")
    if len(summary) < 20:
        sys.exit("That summary is too short to be useful later. Say what was learned or decided.")
    source = {}
    if a.note:
        path = os.path.expanduser(a.note)
        if not os.path.exists(path):
            sys.exit(f"The note {a.note} does not exist. Write the note first.")
        source["note"] = tilde(path)
    elif a.kind == "pointer":
        sys.exit("A pointer needs --note PATH: the note it points at.")
    sid, seq = current_session()
    sid = a.session or sid
    if sid:
        source["session"] = sid
    if a.lo is not None or a.hi is not None:
        lo = a.lo if a.lo is not None else a.hi
        hi = a.hi if a.hi is not None else a.lo
        source["seq"] = [min(lo, hi), max(lo, hi)]
    elif a.kind == "episode":
        sys.exit("An episode needs --from SEQ --to SEQ: the span to replay. "
                 "Find it with: recall.py search \"some words from it\"")
    elif seq is not None and not a.session:
        source["at_seq"] = seq
    source["date"] = datetime.date.today().isoformat()
    nums = [int(e["id"][2:]) for e in entries if str(e.get("id", "")).startswith("m-") and e["id"][2:].isdigit()]
    new = {"id": f"m-{(max(nums) + 1 if nums else 1):03d}", "kind": a.kind, "topic": a.topic.strip(),
           "summary": summary, "source": source, "status": status}
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    with open(INDEX, "a", encoding="utf-8") as f:
        f.write(dump(new) + "\n")
    print("Saved " + dump(new))
    topics = sorted({e.get("topic") for e in entries})
    if new["topic"] not in topics and topics:
        print(f"Note: '{new['topic']}' is a new topic. Existing topics: {', '.join(topics)}")


def find(entries, i):
    for e in entries:
        if e.get("id") == i:
            return e
    sys.exit(f"No entry {i}.")


def cmd_resolve(a):
    entries = load()
    e = find(entries, a.id)
    if a.status not in STATUSES:
        sys.exit(f"STATUS must be one of: {', '.join(sorted(STATUSES))}")
    e["status"] = a.status
    if a.note:
        path = os.path.expanduser(a.note)
        if not os.path.exists(path):
            sys.exit(f"The note {a.note} does not exist.")
        s = src(e); s["note"] = tilde(path); e["source"] = s
    e["resolved"] = datetime.date.today().isoformat() + (f": {a.why}" if a.why else "")
    save(entries)
    print("Updated " + dump(e))


def cmd_correct(a):
    entries = load()
    e = find(entries, a.id)
    summary = " ".join(a.summary.split())
    if len(summary) > MAX_WARN:
        sys.exit(f"That summary is {len(summary)} characters; keep it under {MAX_WARN}.")
    e["summary"] = summary
    e["corrected"] = f"{datetime.date.today().isoformat()}: {a.why}"
    save(entries)
    print("Corrected " + dump(e))


def cmd_audit(a):
    problems, notes_used = [], set()
    if not os.path.exists(INDEX):
        sys.exit("No index yet.")
    entries, seen = [], set()
    for n, raw in enumerate(open(INDEX, encoding="utf-8"), 1):
        if not raw.strip():
            continue
        try:
            entries.append(json.loads(raw))
        except json.JSONDecodeError:
            problems.append(f"line {n}: not valid JSON")
    con = db()
    for e in entries:
        i = e.get("id", "(no id)")
        for k in ("id", "kind", "topic", "summary", "source", "status"):
            if k not in e:
                problems.append(f"{i}: missing '{k}'")
        if i in seen:
            problems.append(f"{i}: id used more than once")
        seen.add(i)
        if e.get("kind") not in KINDS:
            problems.append(f"{i}: unknown kind '{e.get('kind')}'")
        if e.get("status") not in STATUSES:
            problems.append(f"{i}: unknown status '{e.get('status')}'")
        if len(e.get("summary", "")) > MAX_WARN:
            problems.append(f"{i}: summary is {len(e['summary'])} characters (over {MAX_WARN}); move detail to a note")
        s = src(e)
        if s.get("note"):
            p = os.path.expanduser(s["note"])
            notes_used.add(os.path.realpath(p))
            if not os.path.exists(p):
                problems.append(f"{i}: points at a note that does not exist: {s['note']}")
        if e.get("kind") == "pointer" and not s.get("note"):
            problems.append(f"{i}: pointer without a note")
        if e.get("kind") == "episode" and not s.get("seq"):
            problems.append(f"{i}: episode without a span to replay")
        if con and s.get("session"):
            try:
                if not con.execute("select 1 from session_v2 where id = ?", (s["session"],)).fetchone():
                    problems.append(f"{i}: its session {s['session']} is no longer in the transcript database")
            except sqlite3.Error:
                pass
    for path in sorted(glob.glob(os.path.join(NOTES, "*.md"))):
        if os.path.realpath(path) not in notes_used:
            problems.append(f"note with no pointer in the index: {tilde(path)}")
        head = "".join(open(path, encoding="utf-8", errors="replace").readlines()[:8])
        if not any(ch.isdigit() for ch in head) or "20" not in head:
            problems.append(f"note with no date near the top: {tilde(path)}")
    kinds = {}
    for e in entries:
        kinds[e.get("kind")] = kinds.get(e.get("kind"), 0) + 1
    print(f"{len(entries)} entries: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items(), key=lambda x: str(x[0]))))
    open_q = [e["id"] for e in entries if e.get("kind") == "question" and e.get("status") == "open"]
    print(f"Open questions: {', '.join(open_q) if open_q else 'none'}")
    if problems:
        print(f"\n{len(problems)} thing(s) to fix:")
        for p in problems:
            print("  - " + p)
    else:
        print("\nNo structural problems found.")
    print("\nThis checks structure only. It cannot tell whether a summary is still true: "
          "re-read the entries and the tops of the notes for that.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("walk").set_defaults(fn=cmd_walk)
    p = sub.add_parser("list"); p.add_argument("--topic"); p.add_argument("--kind"); p.add_argument("--status")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("show"); p.add_argument("ids", nargs="+", metavar="ID"); p.set_defaults(fn=cmd_show)
    p = sub.add_parser("add")
    p.add_argument("--kind", required=True); p.add_argument("--topic", required=True)
    p.add_argument("--summary", required=True); p.add_argument("--note"); p.add_argument("--status")
    p.add_argument("--from", dest="lo", type=int); p.add_argument("--to", dest="hi", type=int)
    p.add_argument("--session"); p.set_defaults(fn=cmd_add)
    p = sub.add_parser("resolve"); p.add_argument("id"); p.add_argument("status")
    p.add_argument("--note"); p.add_argument("--why"); p.set_defaults(fn=cmd_resolve)
    p = sub.add_parser("correct"); p.add_argument("id")
    p.add_argument("--summary", required=True); p.add_argument("--why", required=True)
    p.set_defaults(fn=cmd_correct)
    sub.add_parser("audit").set_defaults(fn=cmd_audit)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        pass
