---
name: Research
description: How to run a multi-source investigation without losing it to compaction or overstating what was read. Use at the start of any task that means reading several documents, papers, repositories or web pages and synthesising them, and when the user asks you to look into, dig into, compare or review something across sources. Also use it for any contested or politically sensitive question, where it gives the procedure for ranking sources by evidence, comparing opposed accounts and reporting what is established, disputed and unknown.
---

# Research

Two things went wrong in earlier sessions here. Whole documents were read into
the main context until it was nearly full, and notes said "read from primary
sources" about things seen only in a search result. This procedure prevents
both.

## 1. Before reading anything

Check what you already have:

    python ~/.config/opencode/skills/remember/scripts/memory.py list --topic <topic>

If a note exists, read it first and extend it. Check the rejections too, so
you do not re-argue something already settled.

Then create or open the note (`~/notes/<topic>.md`, header format in the
`remember` skill) and write the question you are answering at the top. The
note is open from the first minute, not written at the end.

## 2. Decide who reads what

List the sources. Then:

| Situation | Do this |
|---|---|
| One to three sources, or a document whose argument you must follow closely | Read them yourself |
| More than three sources, or anything where you only need specific facts | One `explore` sub-agent per source or small group |
| A repository | Sub-agent to map it; then read the two or three files that matter yourself |
| Many small pages to boil down | Code Mode (`execute`): fetch, extract, return only the distilled result |

A long paper costs roughly 15,000 to 40,000 tokens of context. Five of them
read whole is most of a session's budget.

### Briefing a sub-agent

A sub-agent starts with nothing. Tell it:

- the exact source (path or URL) and the question it serves;
- what to return: findings as a list, each with section, page or line, and an
  exact quote for every number or strong claim;
- to say plainly what it could not find or could not open;
- a length limit for the report (for example, 400 words).

Its report has the standing "reported by a sub-agent". Before a claim from it
carries weight in your conclusion, open the cited passage yourself (search for
the quote, read that range). A sub-agent that misreads puts the error into
your context, and you will build on it.

## 3. Reading

- Large files: `grep` for what you need, then read that range. For a PDF or
  Office file, load the `documents` skill: it converts the file to text once,
  with no installs, and you search the text.
- After each source, write its findings into the note before opening the next
  one. Record the standing as you go (read in full, read in part, search
  excerpt, cited by X).
- Copy numbers and quotes exactly, with their location. Do not round, and do
  not restate a figure from memory later; go back to the note.
- A search result is not the page. If a claim matters, open the page. If you
  did not, the standing is "search excerpt".
- If a page cites another document, that document is "cited by" until you
  open it. Do not list it among sources read.
- If a site refuses automated fetches, record that and move on, or try
  web.archive.org. Do not disguise the client or use a third-party fetch
  service. Tell the user which sources you could not reach.

## 4. Synthesis

- Keep two things apart in the note: what the sources say, and what you
  conclude. Mark conclusions as inferred and say what they rest on.
- When you connect two sources, check that both say what the connection
  needs. A link is only as strong as the weaker reading.
- Before you use a statistic as a reason, ask what produced it. A figure
  measured under one workload or one setup does not describe another.
- Say what would change your conclusion, and what you did not look at.

## 5. Before you tell the user it is done

Go through the note once as a sceptical reader:

1. Every source in the list has a standing, and none says more than you did.
2. Every number and quote has a location.
3. Every conclusion is marked as yours.
4. Anything about the current state of a machine was checked now, not taken
   from history.

Then record it (see the `remember` skill): a `pointer` entry for the note, a
`question` entry for each thread left open, a `rejection` entry for each
approach turned down along the way, with the reason.

In your reply, lead with the answer and the two or three findings that matter
most, say what is uncertain, and point at the note for the rest.

## 6. Contested questions

Use this section whenever the facts or the framing are fought over: politics,
history a government restricts, wars, public-health and science disputes,
corporate scandals, anything where someone gains if the user believes one version.
The user's aim is to know what most likely happened and how sure anyone can be. They
are not asking for the midpoint between two stories: if the evidence is
lopsided, say so. They are also not asking for one side's story told well. The
procedure below exists because a search engine, a training set and a news
cycle each hand you whichever account was repeated most, and repetition is not
evidence.

### 6.1 Break the question into claims

Write the question in the note, then list the separate claims inside it that
could each be true or false ("troops fired on civilians", "the toll was X",
"the order came from Y"). Disputes are usually about two or three claims; the
rest is agreed. List who has a stake in each: governments, parties, companies,
movements, and the outlets tied to them.

### 6.2 Rank sources by distance from the evidence

| Tier | What it is | What it is good for |
|---|---|---|
| A | Primary evidence: records, data, court filings, declassified documents, footage, transcripts, the study's own tables | What was observed |
| B | Scholarly work that shows its method: peer-reviewed papers, academic books, systematic reviews | What tier A adds up to |
| C | Reference and institutional synthesis: encyclopedias, court judgments, UN, audit and statistics-office reports | The settled outline |
| D | Reporting with named sources or a reporter on the scene | Events too recent for B and C |
| E | Statements by a party with a stake: governments, officials, companies, campaign groups, state media | What that party claims |
| F | Opinion, commentary, social media | Which stories are circulating, and leads to A-D |

The rank is about method and closeness to the evidence, not prestige and not
which side a source is on. Three corrections to apply:

- A tier E source conceding something against its own interest is strong
  evidence for that point (an official figure that admits deaths, a company
  memo that admits a defect).
- Tier B and C can be captured too. Note the funder, the employer and the
  country, and whether the author could have published the opposite finding.
- Tier F proves nothing about the event, but read some of it: it shows you
  each camp's framing and what each leaves out.

### 6.3 Search so that one narrative cannot fill the page

- Search with each side's own words for the thing, and in the languages of the
  places involved when you can read the result (the same event has different
  names in different countries, and each name retrieves a different set).
- Before you stop, the sources you opened should include: at least two from
  tiers A or B; each stake-holding side's account in its own words (tier E);
  sources published in at least two countries that are not allies on this
  question; and the strongest case against the conclusion you are forming.
  Search for that last one on purpose ("criticism of", "rebuttal",
  "methodology dispute").
- Trace a claim to where it started. Ten articles repeating one report, one
  cable or one researcher are one source. Record the origin, not the echoes.
- A quick question needs about six sources opened. A deep one: give each side
  and each tier to an `explore` sub-agent and compare the reports.
- What you could not open, say so. An account you never read is missing from
  your answer, and the user needs to know which one.

### 6.4 Test each disputed claim

For each claim in 6.1, write in the note:

1. Who first observed or measured it, and how?
2. Would this source say the same thing if it were false? (interest, pressure,
   censorship, funding, wartime)
3. Does anyone with the opposite interest concede it?
4. Does it fit the physical and documentary record (dates, places, counts that
   can be cross-checked)?
5. Did later investigation confirm or revise the first reports? Early numbers
   in a crisis are usually wrong in both directions.

A claim that passes 3 and 4 is established. A claim only one camp makes, with
no tier A or B behind it, is that camp's claim and is reported as such.

### 6.5 Write the answer in this order

1. **Short answer**, with how sure the evidence allows anyone to be.
2. **Established**: what independent sources, including opposed ones, agree on.
3. **Disputed**: each claim, each position, who holds it, the evidence and its
   tier, and the weak point of each position.
4. **How each side frames it**, and what each framing leaves out. Use the
   plain words of the tier A-C sources for what happened; put each camp's
   preferred vocabulary in quotes, attributed.
5. **What the evidence best supports**, marked as your inference, with the
   reasons and what would change it.
6. **Not known or not checkable.**
7. **Sources opened**: tier, country and affiliation, and standing (read in
   full, read in part, search excerpt). Then the sources you could not reach.

Two failures to check for before sending. False balance: presenting a claim
with tier A support and a claim with none as equals. False certainty: stating
your inference in the same voice as the established facts. The user can check an
answer that shows its sources and its reasoning; they cannot check a verdict.
