#!/usr/bin/env python3
"""Read-only access to OpenCode's session transcripts.

  recall.py sessions [TEXT]              list sessions, newest first
  recall.py search TEXT [--session ID]   find where something was said
  recall.py show SESSION [--from N] [--to N] [--chars N]
                                         text-only view of a session
  recall.py replay SESSION FROM TO [--force]
                                         one exchange in full, in order

The database is opened read-only. Nothing here can change it.
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys

DB = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "opencode", "opencode.db")

if sys.platform == "win32" and not sys.flags.utf8_mode:      # Windows: read and print UTF-8, not the legacy code page
    import subprocess as _sp
    raise SystemExit(_sp.call([sys.executable, "-X", "utf8"] + sys.argv))


def connect():
    if not os.path.exists(DB):
        sys.exit(f"No transcript database at {DB}")
    return sqlite3.connect(f"file:{DB}?mode=ro", uri=True)


def when(ms, fmt="%Y-%m-%d %H:%M"):
    return datetime.datetime.fromtimestamp(ms / 1000).strftime(fmt) if ms else "-"


def one_line(text, n):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def resolve_session(db, sid):
    """Accept a full id, a unique prefix, or 'last' / 'previous'."""
    tops = [r[0] for r in db.execute(
        "select id from session_v2 where parent_id is null order by time_updated desc")]
    if sid == "last":
        return tops[0] if tops else sys.exit("No sessions.")
    if sid == "previous":
        return tops[1] if len(tops) > 1 else sys.exit("There is no earlier session.")
    hits = [r[0] for r in db.execute("select id from session_v2 where id like ?", (sid + "%",))]
    if len(hits) == 1:
        return hits[0]
    sys.exit(f"Session '{sid}' matches {len(hits)} sessions. Run: recall.py sessions")


def tool_line(part):
    st = part.get("state") or {}
    inp = st.get("input") or {}
    key = (inp.get("command") or inp.get("url") or inp.get("query") or inp.get("filePath")
           or inp.get("path") or inp.get("pattern") or inp.get("id") or json.dumps(inp))
    flag = " (failed)" if st.get("status") == "error" else ""
    return f"  > {part.get('name')}{flag}: {one_line(str(key), 160)}"


def cmd_sessions(a):
    db = connect()
    rows = db.execute(
        """select s.id, s.title, s.time_created, s.time_updated,
                  (select count(*) from session_message m
                    where m.session_id = s.id and m.type = 'user')
             from session_v2 s where s.parent_id is null
            order by s.time_updated desc""").fetchall()
    shown = 0
    for sid, title, tc, tu, n in rows:
        if a.text:
            q = f"%{a.text}%"
            hit = db.execute(
                """select 1 from session_message
                    where session_id = ? and type = 'user'
                      and json_extract(data, '$.text') like ? limit 1""", (sid, q)).fetchone()
            if not hit and a.text.lower() not in (title or "").lower():
                continue
        print(f"{sid}  {when(tc)} → {when(tu, '%H:%M')}  {n:>3} messages from the user  {title}")
        shown += 1
    if not shown:
        print("No matching sessions.")


def cmd_search(a):
    db = connect()
    q = a.text.lower()
    where, args = "", []
    if a.session:
        where, args = " and m.session_id = ?", [resolve_session(db, a.session)]
    hits = []
    for sid, seq, text in db.execute(
            "select m.session_id, m.seq, json_extract(m.data, '$.text') from session_message m"
            " where m.type = 'user'" + where, args):
        if text and q in text.lower():
            hits.append((sid, seq, "the user", text))
    for mid, sid, seq, data in db.execute(
            "select m.id, m.session_id, m.seq, m.data from session_message m"
            " where m.type = 'assistant'" + where, args):
        for ptype, p in parts(db, mid, json.loads(data)):
            text = p.get("text") if ptype == "text" else None
            if text and q in text.lower():
                hits.append((sid, seq, "assistant", text))
    hits.sort(key=lambda h: (h[0], h[1]))
    for sid, seq, who, text in hits[: a.limit]:
        i = text.lower().find(q)
        print(f"{sid} seq {seq} [{who}] …{one_line(text[max(0, i - 120): i + 200], 320)}…")
    more = len(hits) - a.limit
    print(f"\n{len(hits)} match(es)" + (f"; {more} more not shown (use --limit)" if more > 0 else "")
          + ". To read one in context: recall.py replay SESSION FROM TO")


def messages(db, sid, lo, hi):
    return db.execute(
        "select id, type, seq, time_created, data from session_message"
        " where session_id = ? and seq between ? and ? and type in ('user','assistant','compaction')"
        " order by seq", (sid, lo, hi)).fetchall()


def parts(db, mid, message):
    """The pieces of one assistant message: text, thinking, tool calls.
    A session made on this machine keeps them in their own table; a session
    imported from another machine carries them inside the message itself."""
    rows = [(t, json.loads(d)) for t, d in db.execute(
        "select type, data from session_part where message_id = ? order by ordinal", (mid,))]
    if rows:
        return rows
    return [(p.get("type"), p) for p in (message.get("content") or []) if isinstance(p, dict)]


def cmd_show(a):
    db = connect()
    sid = resolve_session(db, a.session)
    title = db.execute("select title from session_v2 where id = ?", (sid,)).fetchone()[0]
    print(f"# {sid}  {title}\n")
    for mid, typ, seq, tc, data in messages(db, sid, a.lo, a.hi):
        d = json.loads(data)
        if typ == "user":
            print(f"[{seq}] USER {when(tc, '%H:%M')}: {one_line(d.get('text'), a.chars)}")
        elif typ == "compaction":
            print(f"[{seq}] (context was compacted here)")
        else:
            for ptype, p in parts(db, mid, d):
                if ptype == "text" and (p.get("text") or "").strip():
                    print(f"[{seq}] ASSISTANT {when(tc, '%H:%M')}: {one_line(p['text'], a.chars)}")
                elif ptype == "tool" and a.tools:
                    print(tool_line(p))


def cmd_replay(a):
    db = connect()
    sid = resolve_session(db, a.session)
    rows = messages(db, sid, a.lo, a.hi)
    turns = sum(1 for r in rows if r[1] == "user")
    if (turns > 6 or len(rows) > 60) and not a.force:
        sys.exit(f"That span holds {turns} messages from the user ({len(rows)} rows). A replay is for one "
                 "exchange, a few messages. Narrow the range, or add --force.")
    title = db.execute("select title from session_v2 where id = ?", (sid,)).fetchone()[0]
    print(f"REPLAY  {sid}  “{title}”  seq {a.lo}–{a.hi}")
    print("Read in order, as it happened. Nothing below is summarised.\n")
    for mid, typ, seq, tc, data in rows:
        d = json.loads(data)
        if typ == "user":
            print(f"=== [{seq}] USER  {when(tc, '%H:%M:%S')}\n{d.get('text', '')}\n")
        elif typ == "compaction":
            print(f"=== [{seq}] (context was compacted here)\n")
        else:
            body = []
            for ptype, p in parts(db, mid, d):
                if ptype == "reasoning" and (p.get("text") or "").strip():
                    body.append("(thinking) " + p["text"].strip())
                elif ptype == "tool":
                    body.append(tool_line(p))
                elif ptype == "text" and (p.get("text") or "").strip():
                    body.append(p["text"].strip())
            if body:
                print(f"--- [{seq}] ASSISTANT  {when(tc, '%H:%M:%S')}\n" + "\n".join(body) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sessions"); p.add_argument("text", nargs="?"); p.set_defaults(fn=cmd_sessions)
    p = sub.add_parser("search"); p.add_argument("text"); p.add_argument("--session")
    p.add_argument("--limit", type=int, default=20); p.set_defaults(fn=cmd_search)
    p = sub.add_parser("show"); p.add_argument("session")
    p.add_argument("--from", dest="lo", type=int, default=0)
    p.add_argument("--to", dest="hi", type=int, default=10 ** 9)
    p.add_argument("--chars", type=int, default=600)
    p.add_argument("--tools", action="store_true", help="also list tool calls")
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("replay"); p.add_argument("session")
    p.add_argument("lo", type=int, metavar="FROM"); p.add_argument("hi", type=int, metavar="TO")
    p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_replay)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        pass
    except sqlite3.Error as e:
        sys.exit(f"Could not read the transcript database ({e}). Do not retry in write mode; tell the user.")
