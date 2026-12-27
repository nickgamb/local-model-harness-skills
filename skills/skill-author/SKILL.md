---
name: Skill author
description: How to write a new skill or improve an existing one in this OpenCode setup. Use when the user asks for a skill, when you notice you have done the same multi-step procedure by hand more than twice, or when an existing skill led you wrong and should be fixed.
---

# Writing a skill

A skill is a folder with a `SKILL.md` and, when useful, scripts beside it.
OpenCode shows you only its name and description until you load it, so a
skill costs almost nothing until it is needed. That makes it the right home
for procedures; `AGENTS.md` is for what must be in every request.

Skills live in `~/.config/opencode/skills/<id>/SKILL.md`. The folder name is
the id: lowercase words joined by hyphens. Edits there ask the user for approval.
Tell them in a sentence what you are adding and why before you write.

## When a skill is worth writing

- You repeated a procedure by hand and got a step wrong, or will need it again.
- A task needs knowledge that is not obvious and took effort to work out.
- A command is fiddly enough that a script would be safer than retyping it.

Not worth it: a single fact (that is a memory entry), a preference of the user's
(propose it for `AGENTS.md`), or a one-off.

Before writing, check the existing skills. Extending one is usually better
than adding a near-duplicate.

## The description decides whether it gets used

    ---
    name: Short display name
    description: What it does, then when to use it, in the words the request would use.
    ---

You will see only this line when deciding whether to load the skill. Name the
situations and the words the user would actually say ("a .pdf", "last time",
"look into"). A description of what the skill contains, with no "use when",
does not trigger.

## The body

Write for yourself in a later session with no memory of today.

- Start with what the skill is for and what goes wrong without it.
- Give commands in full, ready to run, with real paths.
- Explain why a step exists. A rule with its reason gets applied sensibly to
  cases you did not foresee; a bare rule gets followed blindly or dropped.
- Say what the skill cannot do and what to tell the user then.
- Keep it under about 150 lines. Put long reference material in a separate
  file beside `SKILL.md` and say when to read it.
- Plain sentences. No capital-letter warnings; if something matters, say why.

## Scripts

Put them in `<skill>/scripts/`. Prefer a script when the procedure has exact
steps, parses a format, or writes to a file that must stay valid.

- Use only Python's standard library and tools already on this PC, so the
  skill keeps working without anything installed. If it truly needs more, ask
  the user first.
- Make the script print what it did and fail with a message that says what to
  do next.
- Never have a script print a credential file or its contents.
- A new script will ask the user for approval each time it runs. If it is
  read-only and they want it to run freely, they can add it to the allow-list in
  `opencode.json`. Ask them; do not edit that file yourself.

## Test before you rely on it

1. Run each command in the skill exactly as written.
2. Try the case that should fail and read the error message.
3. Read the description cold and ask whether you would have loaded the skill
   for the request that prompted it.

Then record it: a `fragment` entry in the memory index (see the `remember`
skill) saying the skill exists and why it was written. A new session sees the
skill in its list immediately; a running session sees it after a config reload.

## Fixing a skill that led you wrong

Change the text that misled you, and say in one line at the point of the fix
what was wrong before. Do not add a growing list of warnings at the bottom.
