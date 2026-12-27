---
name: Diagrams
description: Draw, check and render diagrams and other pictures as SVG. Use whenever the user asks for a diagram, a flowchart, an architecture or sequence diagram, a timeline, an infographic, a chart as a picture, or any SVG, and whenever you are about to write or change an .svg file. Also use to turn a picture into a PNG for a Word document or a slide deck.
---

# Diagrams

You draw well by hand in SVG. What you cannot do unaided is see the result:
text that is too small, an arrow that stops short of its box, a label sitting
on a line. One script measures the file, and renders it so you can look.

    python ~/.config/opencode/skills/diagrams/scripts/diagram.py check  PICTURE.svg
    python ~/.config/opencode/skills/diagrams/scripts/diagram.py render PICTURE.svg
    python ~/.config/opencode/skills/diagrams/scripts/diagram.py draw   SOURCE.mmd --out PICTURE.svg

Write the commands out in full, as above: they run without a permission prompt
only in exactly this form. Nothing needs installing. Do not try `xmllint`,
`rsvg-convert`, `dot`, `mmdc` or a Python library; they are not on this PC
or will ask the user for permission.

## The loop: write, check, render, look

1. Write the `.svg` with the write tool. If the user gave no place, use
   `~/notes/drafts/`.
2. Run `check`. It reports ERROR, WARN and NOTE lines in plain words with the
   text or box they concern. Fix every ERROR and WARN and run it again.
3. Run `render`. It prints the path of a PNG. Open that PNG with the read
   tool and look at it.
4. Fix what you see and repeat from step 2. Two or three rounds is normal.
5. Tell the user the path of the `.svg`, and say in one line what you checked.

Never report a diagram as done from the source alone. `check` measures; it
cannot tell whether the layout reads well. Only the picture can.

If the read tool does not show you the PNG as an image, say so to the user: "I
checked it by measuring but could not look at it." Do not describe a picture
you have not seen.

A warning can be wrong: a milestone line that is meant to cross a bar, a
watermark that is meant to be faint. Keep the drawing and say which warning
you left and why.

## What to look for in the picture

- Does every arrow start on one box edge and end on another, with a head?
- Can every word be read without zooming? Is any label on top of a line or
  another label?
- Do lines cross boxes they have nothing to do with?
- Is the eye led in one direction: top to bottom, or left to right?
- Is there a large empty area? Then the canvas is too big for the content.
- Would the user understand it without the conversation? It needs a title, and a
  legend if colour or line style means something.

## Rules for SVG you write by hand

These come from what went wrong in your own earlier drawings.

**Frame**
- Start with `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 W H">`.
  Always a `viewBox`. No fixed `width` and `height` unless the user asks.
- First element: a background, `<rect width="100%" height="100%" fill="#FFFFFF"/>`.
  Without it the picture is unreadable in a dark app.
- Write `&amp;` for &, `&lt;` for <. One bare `&` and nothing displays.
- No `<foreignObject>`, no `<script>`, no web fonts, no images from the web.
  Font: `font-family="Helvetica, Arial, sans-serif"`.

**Text**
- Work on a canvas about 1000 wide. Body text 14 or more, small labels 12 or
  more, titles 18 to 22. Never under 12. If it does not fit, make the canvas
  taller or split the diagram; do not shrink the text.
- A wide, short canvas (three times wider than tall) makes all text small on
  a page. Stack the content top to bottom instead.
- Text does not wrap. Break a long label yourself with `<tspan x="…" dy="1.2em">`.
  Width of a line is about 0.55 × font size × number of characters; leave 12
  of padding on each side of a box.
- Dark text on light fills: `#191919` for text, `#5B6470` at the faintest. Grey
  text on a grey or coloured fill is the usual contrast failure.

**Boxes and arrows**
- Put boxes on a grid: same widths in a column, equal gaps, centres aligned.
  Decide the columns and rows first, then compute coordinates from them.
- An arrow ends exactly on the edge of its target box, not near it and not on
  the border of the group around it. Compute the end point from the box's
  x, y, width and height.
- Route with horizontal and vertical segments around boxes, not diagonals
  across the diagram. Leave at least 10 between a line and a box it passes.
- Draw arrowheads as a small `<polygon>` at the tip (about 10 long, 7 wide)
  and stop the line 7 before the tip. `<marker>` arrowheads are missing in
  Word, and in Preview and Quick Look on a Mac; use them only for a picture that
  will only ever be seen in a browser.
- A label on a line gets a white `<rect>` behind it, drawn after the line and
  before the text, so the line does not strike through the words.
- Draw order: background, group frames, lines, boxes, labels.

**Colour**
- Colour means something or it is not there. One accent for the thing that
  matters, neutral for the rest, is usually right.
- For categories, use these in this order and no others: `#257DE0` blue,
  `#F47230` orange, `#00B894` teal, `#F2A600` amber, `#EE7FAC` pink,
  `#008A17` green, `#6A4CE2` violet, `#EC4647` red. Fills: the same colour at
  about 13% on white, with the full colour as the outline.
- Never rely on colour alone: add a label, a line style or a legend.

## When to use `draw` instead of drawing by hand

`draw` places boxes and routes arrows for you. Arrows never pass through a
box, heads are polygons, and labels get their own background.

Use it when the diagram is a graph and placing it by hand would be slow or
tangled: more than about ten boxes, many arrows between layers, or when
`check` reports many line crossings on your hand drawing. Draw by hand when
the picture is a designed layout: an infographic, a timeline, a chart, a
layered architecture with icons, anything where position itself carries
meaning.

The source is a subset of Mermaid. Flowchart:

    ---
    title: How a tool call is approved
    ---
    flowchart TD
      start([Tool call]) --> rule{Matching rule?}
      rule -->|allow| run[Run the tool]
      rule -->|ask| prompt[Show the prompt<br/>once, always, reject]
      prompt -->|reject| stop[Tell the model]:::red
      subgraph store [Storage]
        db[(Database)]
        files[/Files/]
      end
      run -.->|writes| db & files

- First line `flowchart TD` (top down) or `flowchart LR` (left to right).
  Prefer `TD`; `LR` with several groups comes out wide and small.
- Shapes: `[box]` `(rounded)` `([pill])` `{decision}` `[(database)]`
  `((circle))` `{{hexagon}}` `[/slanted/]` `[[subroutine]]`.
- Arrows: `-->` `---` `-.->` dotted `==>` thick `<-->` both ways; a label as
  `-->|text|`. `a & b --> c` fans in.
- `subgraph id [Title]` … `end`, nested if needed, with `direction LR` or
  `direction TB` inside.
- Colour a node with `:::blue` (or orange, teal, amber, pink, green, violet,
  red, `off` for switched off, `accent` for the one that matters).
- A long label: `<br/>` where it should break.

Sequence diagram:

    sequenceDiagram
      actor U as User
      participant S as Server
      U->>S: asks
      S-->>U: answers
      Note over U,S: text
      alt ready
        S->>S: thinks
      else not ready
        S-->>U: wait
      end

`->>` solid, `-->>` dashed reply, `-x` lost, `+`/`-` after the arrow or
`activate`/`deactivate` for activity bars, `loop`, `alt`/`else`, `opt`, `par`.

`draw` runs `check` on its own output and prints the result. Render and look
all the same. If the placement reads badly, change the order in which nodes
first appear in the source, or the grouping, and draw again. The source file
is the original: keep it next to the `.svg` and give the user both paths.

Other Mermaid kinds (state, class, gantt, pie, mindmap) are not laid out. A
state diagram is a flowchart with labelled arrows. Draw the others by hand.

## Charts

A chart of data is drawn by hand as SVG with the same loop. Before drawing:

- One measure per chart. Two measures with different units (speed and a
  quality score) are two charts side by side, never one axis and never two
  axes.
- Bars start at zero. Sort bars by value unless the order means something.
- Label values directly on or beside the marks when there are few; then the
  grid can go. Axis and labels in ink (`#191919`, `#5B6470`), not in the
  series colour.
- Series colours from the list above, in that order. More than eight series:
  group the rest as "Other" or make several small charts.
- State the unit in the title or the axis, and the source under the chart.

For a chart inside a spreadsheet that the user can edit, use the `documents`
skill (`make.py xlsx --chart`), not SVG.

## A diagram for Word, a deck or a message

Word and PowerPoint files take PNG, not SVG.

    python ~/.config/opencode/skills/diagrams/scripts/diagram.py render PICTURE.svg --out PICTURE.png --width 1600

Then place it with `![What it shows](PICTURE.png)` in the Markdown that
`make.py` turns into the document or deck. Without `--out` the PNG goes to
the temp directory, which is right for looking and wrong for keeping. `--out`
will not replace an existing file; pick another name, or add `--force`, which
asks the user first.

## When the user only wants it in the chat

If they ask for a quick sketch and the app they are in shows Mermaid, a fenced
`mermaid` block is enough and needs no file. If you are not sure it will show
as a picture, make the SVG and give the path. On the phone, a path is not a
picture: say where the file is and offer the PNG.

## What this cannot do

- Edit a PNG, a JPEG or a photo, or generate an image from a description.
- Lay out anything but flowcharts and sequence diagrams automatically.
- Make an animated or interactive picture. SVG animation is not rendered by
  `render` and is not checked.
- Tell you that a diagram is true. Check the content against the source it
  describes before the looks.
