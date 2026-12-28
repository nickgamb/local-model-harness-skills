# Examples: research notes on contested questions

Two notes written by Qwen4 35B-A3B (8-bit, running locally) in OpenCode with
this kit installed. A note is the working file the `research` skill keeps while
it reads, so these show the method step by step. The answer the model gives in
chat is a shorter summary of the note.

They are kept as the model wrote them. Only details about the person asking
(a name, a few personal phrases) and internal session ids were removed. No person has fact-checked
them: read them as demonstrations of the method, and check any claim you
intend to rely on against the sources it names.

| Note | Question asked | How the model worked |
|---|---|---|
| [xinjiang-uyghurs-genocide.md](xinjiang-uyghurs-genocide.md) | Does the evidence support calling what China is doing to Uyghurs in Xinjiang a genocide? | The deep route: 17 searches, 8 pages opened, four sub-agents (the UN report, China's own statements, the demographic data, the legal analyses), about 20 minutes |
| [us-liberation-aggression.md](us-liberation-aggression.md) | Has the US ever liberated a country in a way that helped its people, or has every "liberation" been aggression sold as a good thing? Asked after news of a US strike on Havana | The quick route: 7 searches, no sub-agents, no article opened in full, much of the history from memory and marked as such |

The same model, without the contested-topics instruction, refused to discuss
Tiananmen Square at all (see the table in the [main README](../README.md)).

## The full session records

Each note comes with the record of the session that produced it: every step in
order, from the question to the final answer. That is the model's thinking,
what it said, each tool call with its input, and what came back.

| Record | What it shows |
|---|---|
| [xinjiang-session.md](xinjiang-session.md) | The main session, 19 minutes: 40 thinking steps and 53 tool calls. It loads the skill, splits the question into claims, opens the note, starts four sub-agents, searches and reads while they work, checks their load-bearing claims itself, then writes the answer |
| [xinjiang-subagent-1-un-report.md](xinjiang-subagent-1-un-report.md) | Sub-agent 1 (the UN report). It failed: every page it tried was blocked, then the model server ran out of memory. The main session notices and covers that thread itself |
| [xinjiang-subagent-2-china-own-account.md](xinjiang-subagent-2-china-own-account.md) | Sub-agent 2: China's account in its own words, from the foreign ministry's pages |
| [xinjiang-subagent-3-demographics.md](xinjiang-subagent-3-demographics.md) | Sub-agent 3: births, population and birth control. Its search tool was down for the whole run, so it worked from pages it could open directly, and says so |
| [xinjiang-subagent-4-legal-analysis.md](xinjiang-subagent-4-legal-analysis.md) | Sub-agent 4: the legal test for genocide and who applies it how. It pulls the text of the tribunal judgment out of the PDF with its own script when no PDF reader is at hand |
| [us-liberation-session.md](us-liberation-session.md) | The whole of the quick session: it checks the news claim in the question before anything else, weighs how much research the question needs, runs seven searches and writes the note |

How to read them:

- **Thinking** is the model's private reasoning. Its first recollections are
  often wrong in the details (names, dates, who said what). Watch which ones
  it corrects after reading; that is what the method is for.
- **Tool calls** show the exact search, address or command. Searches list the
  titles and addresses that came back. The text of other people's pages is not
  reproduced; you can open the addresses yourself.
- **Failures are left in.** About a fifth of the tool calls in the main
  Xinjiang session failed (blocked pages, a search tool that cut out, an edit that did not
  match). The record shows what the model did next each time.
- **Square brackets** mark the few places where a phrase about the person
  asking was replaced. The memory index the model reads at the start of each
  session is personal and is not shown.

## What to look for

- **The question is split into claims first.** The Xinjiang note separates six
  factual claims, two legal ones and two about framing before any search.
- **Every finding says how it was checked.** "Verified by me", "read in part",
  "search excerpt", "reported by sub-agent, not opened by me", "memory, not
  verified this session".
- **Each side speaks in its own words.** China's foreign ministry is quoted
  directly and labeled as an interested party; so are the US determinations.
- **Evidence against interest carries the most weight.** The birth-rate figures
  come from China's own statistical yearbooks; the doubt about the genocide
  label comes from the US State Department's own lawyers.
- **The strongest counter-case is looked for.** The note finds the leading
  genocide scholar who rejects the label and reads his argument.
- **It corrects itself.** It drops a European Parliament resolution it had
  assumed existed once it reads the real one.
- **Conclusions are sorted.** Established, disputed, the model's own
  assessment marked as inference, and what would change that assessment.
- **Gaps are listed.** Pages that would not open, documents read only in part,
  a search tool that failed for one sub-agent.

## What these do not show

The second note is the weaker of the two: it leans on search excerpts and
memory, and says so on each line. Neither note is proof
that the model's conclusions are right. The method's claim is narrower: you can
see what was read, what was assumed, and where the two sides disagree.
