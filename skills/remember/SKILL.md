---
name: Remember
description: Write to long-term memory and keep it sound. Use when a research thread is finished, when the user rejects a proposal or corrects you, when a question is left open, when an exchange changed how you work, when an open question gets answered, when a memory turns out to be wrong, or when the user asks what you remember or asks for a memory check.
---

# Remember

A session ends and the next one starts with nothing. What you write here is
all that carries over, so write it when it happens. At the end of a long
session the context has usually been compacted and the detail is gone.

    python ~/.config/opencode/skills/remember/scripts/memory.py --help

Write the command out in full each time, as in the examples: it runs without
a permission prompt only in exactly this form.

## What goes where

| You have | It goes in |
|---|---|
| Findings on a topic, with sources | a note: `~/notes/<topic>.md` |
| That a note exists, and what it covers | index entry, kind `pointer` |
| A proposal that was turned down, and why | index entry, kind `rejection` |
| A question nobody has answered yet | index entry, kind `question` |
| A short durable fact, a working habit, something about yourself | index entry, kind `fragment` |
| An exchange worth re-living, not just knowing | index entry, kind `episode` |
| A rule for every future session | propose it to the user for `AGENTS.md` |

The index (`~/memories/memories.jsonl`) holds short entries. Anything that
needs more than three sentences belongs in a note, with an entry pointing at
it. The script refuses a summary over 400 characters for that reason.

## Writing an entry

    python ~/.config/opencode/skills/remember/scripts/memory.py add --kind rejection --topic local-agent-infra \
      --summary "the user rejected routing sub-agents to a smaller model: a sub-agent that misreads puts the error into the main context. Keep sub-agents on the main model."

    python ~/.config/opencode/skills/remember/scripts/memory.py add --kind pointer --topic billing-migration \
      --note ~/notes/billing-migration.md \
      --summary "Billing migration: repo structure, the three design options, open items. Read in full: DESIGN.md, ROLLOUT.md."

    python ~/.config/opencode/skills/remember/scripts/memory.py add --kind episode --topic working-style --from 734 --to 735 \
      --summary "the user pushed back on my proposal to route sub-agents to a smaller model and I conceded. Replay for how a capability argument beat a throughput one."

The script assigns the id, today's date, and the session and position you are
writing from, so every entry can be traced back into the transcript. Add
`--from` and `--to` when a particular stretch is the source (find the `seq`
numbers with the `recall` skill).

Before adding, check for an entry that already says it:

    python ~/.config/opencode/skills/remember/scripts/memory.py list --topic local-agent-infra

Reuse an existing topic name where one fits; the script tells you when a topic
is new.

### A summary that will still make sense later

You will read this with no memory of today. So:

- Make it stand alone. Name the thing; do not write "the proposal above".
- Say who decided. "the user rejected", "the user asked for", or "I proposed; the user
  accepted". Do not credit the user with a choice that was yours.
- Give the reason with a rejection. A rejection without its reason gets
  re-proposed.
- Use dates, not "today" or "tonight".
- For a fact about a machine, say when it was checked. It will go stale.
- Say how you know: read in full, search excerpt, inferred (the standings in
  `AGENTS.md`). Do not write "verified" for something you saw in a snippet.

### Kinds

- `pointer`: a note exists. `--note` is required and the file must exist, so
  write the note first.
- `rejection`: something decided against, with the reason. Never expires.
- `question`: left open. Close it later with `resolve`.
- `fragment`: a short fact or habit. Topics `working-style` and `persona` are
  shown at every walk; use them for what should be re-read each session.
  When you add or change a `persona` entry, tell the user in that reply, in one
  line: what you wrote and why. These entries are re-read every session, so
  they shape you more than anything else here, and they should see each change
  as it happens.
- `episode`: a span of transcript worth replaying. `--from` and `--to` are
  required. Use it sparingly, for exchanges that changed something.

## Writing a note

One note per topic. Add to the existing note; do not start a second one on the
same subject. Begin every note like this:

    # <Topic>

    Date: 2026-12-24. Last updated: 2026-12-24.
    Sources: listed at the bottom, each with how much of it was read.

End every note with a `## Sources` list, one line per source, each marked
with its standing:

    - RFC 9110 (HTTP Semantics): read in full
    - vendor blog, 2026-08-03 post: read in full
    - the internal design doc: cited by the post above; not opened
    - framework docs: search excerpts only

In the body, keep what the sources say apart from what you conclude. Mark your
own conclusions as inferred and say what they rest on. Copy numbers and quotes
exactly, with where they came from (section, page, line).

After writing or extending a note, make sure a `pointer` entry exists for it.

## When a memory is wrong or out of date

    python ~/.config/opencode/skills/remember/scripts/memory.py correct m-008 --summary "..." --why "the cache-hit figures came from different workloads"
    python ~/.config/opencode/skills/remember/scripts/memory.py resolve m-005 resolved --note ~/notes/billing-migration.md --why "answered in section 4"
    python ~/.config/opencode/skills/remember/scripts/memory.py resolve m-009 superseded --why "replaced by m-031"

`correct` rewrites the summary and records the date and reason on the entry.
`resolve` changes the status. Both keep the entry, so the history of what you
believed stays visible. Do not edit the file by hand and do not delete
entries. For a note, fix the text and add a dated line under a
`## Corrections` heading saying what changed.

Correct a memory as soon as you notice it is wrong, including your own persona
entries if you no longer hold them. An uncorrected error is read as fact by
every later session.

Entries that carry a `corrected` field were changed after the fact; the field
says when, by whom and why.

## The walk, and looking things up

    python ~/.config/opencode/skills/remember/scripts/memory.py walk                 # start of session, and after a compaction
    python ~/.config/opencode/skills/remember/scripts/memory.py list --kind question --status open
    python ~/.config/opencode/skills/remember/scripts/memory.py show m-016 m-021     # full entries, with replay commands

## Memory check

    python ~/.config/opencode/skills/remember/scripts/memory.py audit

Run it at the end of a long session, and when the user asks. It reports broken
structure: missing fields, pointers to notes that do not exist, notes with no
pointer, entries that are too long. It cannot judge truth. For that, re-read
the open questions and the top of each note you touched and ask whether each
still holds.

## Changing AGENTS.md

`AGENTS.md` is sent with every request, and the user owns it. When something
deserves to be standing policy, show them the exact lines you would add and
where, and wait for their yes. Keep it short: a rule there costs context in
every session, so it has to earn its place.
