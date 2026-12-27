---
name: Session recall
description: Read past OpenCode sessions from the transcript database. Use when the user refers to an earlier conversation ("last time", "we talked about", "what did I say about"), when you need the exact words or the order of events, when you do not recognise a session or a note, or to replay an exchange in full.
---

# Session recall

Every session on this PC is stored in full in
`~/.local/share/opencode/opencode.db`: the user's messages, your replies, your
reasoning and every tool call. Notes and the memory index are summaries of it.
When they and the transcript disagree, the transcript is right.

Use the script. It opens the database read-only, so it cannot damage anything.
Write the command out in full each time, as below: it runs without a
permission prompt only in exactly this form.

    python ~/.config/opencode/skills/recall/scripts/recall.py --help

## Find

    python ~/.config/opencode/skills/recall/scripts/recall.py sessions                  # all sessions, newest first
    python ~/.config/opencode/skills/recall/scripts/recall.py sessions "billing"        # sessions where the user's words or the title match
    python ~/.config/opencode/skills/recall/scripts/recall.py search "never auto-inject"            # where a phrase was said
    python ~/.config/opencode/skills/recall/scripts/recall.py search "cache hit" --session last     # within one session

`search` matches the user's messages and your replies, and prints the session, the
position (`seq`) and the surrounding words. Search for words that would have
been said, not for a description of the topic. If nothing matches, try a
different word before concluding it was never said.

A session can be named by its full id, a unique prefix, `last` (the most
recent) or `previous` (the one before it). In a new session, `last` is the
session you are in.

## Read

    python ~/.config/opencode/skills/recall/scripts/recall.py show previous                     # text only, one line per message
    python ~/.config/opencode/skills/recall/scripts/recall.py show previous --from 700 --to 760 # a stretch of it
    python ~/.config/opencode/skills/recall/scripts/recall.py show previous --tools             # also list tool calls

`show` is the overview: enough to find where something happened. Each line
starts with its `seq`.

## Replay

    python ~/.config/opencode/skills/recall/scripts/recall.py replay previous 734 735

`replay` prints one exchange complete and in order: the user's message, your
reasoning, your tool calls, your reply. Use it when the way something unfolded
matters more than the conclusion: the shape of a pushback, what changed your
mind, the order of a concession. Read it through as it happened; do not skim
it for facts.

Keep a replay to one exchange, a few messages. The script refuses a span with
more than six of the user's messages unless you add `--force`, because a long
replay floods the context, which is the failure the long-session rules exist
to prevent. To cover more ground, `show` first and replay only the turn that
matters.

Entries of kind `episode` in the memory index carry a ready-made replay
command. The first one is the exchange where the user pushed back on routing
sub-agents to a smaller model.

## Order of looking

1. The memory walk or `memory.py list --topic T` (see the `remember` skill):
   is there already a note or an entry?
2. The note, if one exists.
3. `search`, then `show` or `replay`, when you need the actual words, or when
   a note's claim needs checking.

Skipping to step 3 for something a note already answers costs context for
nothing. Skipping step 3 when a note looks wrong repeats the error.

## What a transcript can and cannot tell you

- It is the record of what was said and done at that time. Facts about the
  state of a machine in an old transcript may no longer hold; check the state.
- Your own earlier statements are not evidence that they were true. If a past
  reply says "verified", look at the tool calls around it to see what was read.
- A compaction (`(context was compacted here)`) means everything after that
  point was written from a summary of what came before.

## Cautions

- Read-only, always. Never write to the database, and never move or delete the
  `-wal` and `-shm` files beside it. If the script reports a database error,
  stop and tell the user.
- The database holds everything the user has said to any session. Quote the
  minimum you need. Do not paste long stretches of transcript into a reply.
- Tool output is stored too. If a replay shows a secret, do not repeat it;
  tell the user it is there.
- This reads a past session. To continue one, the user switches to it in the app,
  which sends its real history to the model.

## Raw queries (only when the script cannot answer)

`sqlite3` is not installed on this PC. Open the file read-only from Python
(`sqlite3.connect("file:...?mode=ro", uri=True)`); that command needs the user's approval.

| Table | Contents |
|---|---|
| `session_v2` | one row per session: `id`, `title`, `directory`, `parent_id` (set for sub-agent sessions), `time_created`, `time_updated` (milliseconds) |
| `session_message` | one row per message: `session_id`, `seq` (order), `type` (`user`, `assistant`, `compaction`, `system`, `idle`, `model-switched`), `data` (JSON; a user message's words are in `data.text`) |
| `session_part` | the pieces of an assistant message: `message_id`, `ordinal`, `type` (`text`, `reasoning`, `tool`), `data` (JSON: `text`, or for a tool `name` and `state.input`) Empty for a session imported from another machine (the three from the Mac): there the same pieces sit in the message's own `data`, under `content`. `recall.py` reads both. |

Layout checked on 2026-12-24 against OpenCode 2.6.7. If a query fails after an
OpenCode update, the layout may have changed: inspect it with `.schema` before
assuming the data is gone.
