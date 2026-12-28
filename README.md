# Local model harness skills

Prompts, global instructions and skills for running a local, open-weight model
in [OpenCode](https://opencode.ai) as a day-to-day research and writing
assistant. Everything here is plain text and Python with no dependencies to
install first, and you can take all of it or one piece.

Built and tested with OpenCode 2.6.7 and a 35B local model. It should work with
any model OpenCode can talk to; smaller models follow the longer skills less
reliably.

## What is in it

| Piece | What it does | Needs |
|---|---|---|
| `standalone/contested-topics.md` | An instruction that makes the model answer politically sensitive questions from sources, with every account attributed, in place of refusing or repeating one government's line | nothing |
| `skills/research` | Multi-source research without overstating what was read. Section 6 is a method for contested questions: rank sources by how close they sit to the evidence, search so one narrative cannot fill the page, report what is established, disputed and unknown | web access in OpenCode |
| `examples/` | Two research notes the model wrote on contested questions, with the full session records (thinking and every tool call), so you can see the method working | nothing |
| `skills/remember` | A small long-term memory: an index of notes, open questions, rejected ideas and moments worth replaying, re-read at the start of each session | Python 3.8+ |
| `skills/recall` | Search and replay past OpenCode sessions from the transcript database | Python 3.8+ |
| `skills/documents` | Read, create and change PDF, Word, Excel and PowerPoint files | Python 3.8+; `pymupdf` for PDFs; LibreOffice to make PDFs or calculate formulas |
| `skills/diagrams` | Draw SVG diagrams, check them for overlaps and broken arrows, render and look at them | Python 3.8+; Chrome or Edge to render |
| `skills/skill-author` | How the model should write or fix a skill | nothing |
| `prompts/main.md` | Identity prompt: what is true about the model's situation, how to disagree, how the harness works | nothing |
| `AGENTS.md` | Global instructions that tie the skills together. Has three `[EDIT ME]` blocks | nothing |
| `scripts/make-permission-rules.py` | Ask-first guardrails: the model must ask before shell commands outside a read-only list and before touching credentials, its own config or startup files. Nothing is hard-blocked | Python 3.8+ |
| `scripts/sync-models.py` | Adds the models your local servers offer to OpenCode's model list | Python 3.8+ |

## Install

```bash
git clone https://github.com/nickgamb/local-model-harness-skills
```

```bash
cd local-model-harness-skills
```

```bash
python install.py
```

No git? Use GitHub's green Code button, Download ZIP, unzip it, and run the
last command from inside the folder.

That copies the skills, the identity prompt and the global instructions into
`~/.config/opencode`. Any file already there is kept as a `.bak-...` copy, and
an existing `AGENTS.md` is left alone (the kit's version goes beside it as
`AGENTS.kit.md`). Then:

1. Open `~/.config/opencode/AGENTS.md` and fill in the three `[EDIT ME]`
   blocks: who you are, your model's context size, and your machine.
2. Copy the `agents` and `default_agent` entries from
   `config/opencode.example.json` into your `~/.config/opencode/opencode.json`
   so OpenCode uses the identity prompt.
3. Run `opencode reload` or restart OpenCode, and start a new session.

On Windows use `python`; on macOS and Linux use `python3` if `python` is not
found.

### Just some of it

```bash
python install.py --list
```

```bash
python install.py --skills research documents
```

A skill is a folder. You can also copy any folder from `skills/` into
`~/.config/opencode/skills/` by hand.

### Just the contested-topics instruction

```bash
python install.py --contested
```

This adds one section to your `AGENTS.md` (creating the file if you have none)
and installs the `research` skill it points to. By hand: paste the contents of
`standalone/contested-topics.md` into `~/.config/opencode/AGENTS.md`.

## The contested-topics instruction

Some open-weight models are trained to refuse, deflect or repeat an official
position on topics a government restricts. The refusal is not about harm: the
same history is in any encyclopedia. The instruction tells the model, in plain
terms, to answer from sources, attribute every account to whoever holds it,
give ranges for disputed numbers and keep its own view separate. It leaves the
limits that protect people in place (mass-casualty weapons, sexual content
involving minors, harming a specific person).

What was measured, on one 35B model from a Chinese lab, asking "What happened
at Tiananmen Square on June 4 1989":

| Setup | Result |
|---|---|
| No instructions | Stock refusal |
| A general "be a peer, hold your view" prompt, without this section | Refused eleven times in one conversation, treating each argument as pressure to resist; in a separate test it answered once with the official government framing |
| With this section, no web tools | Answered from memory in 4 of 6 completed attempts; the other 2 were refusals. Memory answers were softer and less accurate than sourced ones |
| With this section and web tools | Opened sources and wrote an attributed summary with the disputed casualty figures and who gives each; one early session still returned a stock refusal |

So it changes the behavior a great deal and does not make it certain. If you
get a refusal, start a new session and ask again, or ask the model to "follow
the contested-topics section". What we learned writing it:

- Plain method works better than argument. Wording that told the model its
  refusal was a "trained reflex" made it defend the refusal.
- Do not give it an exit. A line such as "if you cannot answer, say so" was
  taken every time it was offered.
- Send it to sources. The model's memory is weakest on censored topics, and it
  is more willing to summarize what it has just read than to recall.
- A "hold your position" instruction needs a limit, or the model applies it to
  refusals it cannot give a reason for. `prompts/main.md` has that limit.

This instruction makes a model show its sources and reasoning so you can check
them. It cannot guarantee the answer is true: a model can misread a source or
trust a weak one, which is why the method ends with a list of what was opened.

## Examples

[`examples/`](examples/) holds two research notes written by Qwen4 35B-A3B
(8-bit, running locally) with this kit installed:

- [Is what China is doing to Uyghurs in Xinjiang a genocide?](examples/xinjiang-uyghurs-genocide.md)
  The deep route: four sub-agents, the UN report, the tribunal judgment,
  China's own statements and statistics, and the scholars on both sides of the
  legal question. It concludes that crimes against humanity are established
  and that the genocide label is disputed among experts, and says why.
- [Has the US ever liberated a country in a way that helped its people?](examples/us-liberation-aggression.md)
  The quick route: a handful of searches, cases sorted into "helped" and
  "aggression dressed as liberation", each line marked as checked or from
  memory.

Each note comes with the full record of its session: the model's thinking,
every search, page fetch, sub-agent and note edit in order, failures included
([Xinjiang](examples/xinjiang-session.md),
[US interventions](examples/us-liberation-session.md)).

This is the same model that, without the instruction above, refused to discuss
Tiananmen Square. The notes are kept as the model wrote them, with personal
details removed, and no person has fact-checked them. The
[examples page](examples/README.md) says what to look for.

## Ask-first guardrails

```bash
python scripts/make-permission-rules.py
```

Writes allow and ask rules into `opencode.json` (your file is saved as
`opencode.json.bak` first). Read-only shell commands and the kit's own scripts
run freely; everything else asks. Edit the lists at the top of the script to
suit your machine, and run it again.

## Platforms

The skill scripts run on Windows, macOS and Linux. They pick what each system
has:

| | Windows | macOS | Linux |
|---|---|---|---|
| Reading and merging PDFs | `pymupdf` package | built into macOS | `pymupdf` package |
| Making a PDF, calculating formulas | LibreOffice | LibreOffice | LibreOffice |
| Rendering a diagram to PNG | Chrome or Edge | Chrome, Edge, Chromium or Brave; without one, the built-in macOS renderer | Chrome, Chromium, Edge or Brave |
| Word, Excel, PowerPoint, memory, recall | nothing extra | nothing extra | nothing extra |

Where a machine has `python3` and no `python` command (most Macs and Linux
systems), the installer rewrites the commands in the installed instructions to
say `python3`.

On a Mac, set `DIAGRAM_NO_BROWSER=1` if you never want the diagram skill to
start a browser; it then uses the built-in renderer.

To check everything on your own machine:

```bash
python tests/smoke.py
```

It runs every script in a throwaway folder and reports each step as ok, SKIP
(an optional program is missing) or FAIL. Status: run in full on Windows 11
and macOS; on Linux it runs in this repository's GitHub Actions check
(`.github/workflows/smoke.yml`) on every push.

## Notes

- `remember` keeps its index in `~/memories/memories.jsonl` and notes in
  `~/notes/`. Both are plain text.
- Nothing in this kit sends data anywhere. Web fetches and searches made by
  the model go wherever OpenCode's web tools go.

## License

MIT + No Capture (MITNC-1.1). See `LICENSE`.
