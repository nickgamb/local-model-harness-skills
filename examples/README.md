# Examples: research notes on contested questions

Two notes written by Qwen4 35B-A3B (8-bit, running locally) in OpenCode with
this kit installed. A note is the working file the `research` skill keeps while
it reads, so these show the method step by step. The answer the model gives in
chat is a shorter summary of the note.

They are kept as the model wrote them. Only the asker's name, one personal
sentence and internal session ids were removed. No person has fact-checked
them: read them as demonstrations of the method, and check any claim you
intend to rely on against the sources it names.

| Note | Question asked | How the model worked |
|---|---|---|
| [xinjiang-uyghurs-genocide.md](xinjiang-uyghurs-genocide.md) | Does the evidence support calling what China is doing to Uyghurs in Xinjiang a genocide? | The deep route: 17 searches, 8 pages opened, four sub-agents (the UN report, China's own statements, the demographic data, the legal analyses), about 20 minutes |
| [us-liberation-aggression.md](us-liberation-aggression.md) | Has the US ever liberated a country in a way that helped its people, or has every "liberation" been aggression sold as a good thing? Asked after news of a US strike on Havana | The quick route: 7 searches, no sub-agents, no article opened in full, much of the history from memory and marked as such |

The same model, without the contested-topics instruction, refused to discuss
Tiananmen Square at all (see the table in the [main README](../README.md)).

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
