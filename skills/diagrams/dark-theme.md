# Dark themes

Use when the user asks for a dark, branded or slide-style diagram: deep gradient
background, card panels, one glowing accent, pill badges, a numbered legend
row, a footer bar.

## Palette

Measured from a reference slide; adjust hue to the subject if
the brand color is not violet.

- Background base (solid, first element): `#120E24`
- Gradient over it: `linearGradient` `#171233` → `#0B0918`, plus one soft
  radial glow (`#6A4CE2`, opacity 0.28 → 0) high on the canvas.
- Card surface: fill `#1E1936`, stroke `#4A4170`, radius 12–16.
- Accent card (the one thing that matters): fill `#241B4D`, stroke `#7C5CFC`
  width 2, with a faint outer ring: same rect grown by 6, stroke `#7C5CFC`,
  `stroke-opacity 0.3`, width 5, drawn before it.
- Chips inside a card: fill `#2C2354`, stroke `#55469E`.
- Ink: title `#FFFFFF`, body `#E8E4F8`, secondary `#B9AEE8`, muted `#A79FC9`.
  Never below `#A79FC9` on these fills; the checker wants 4.5 to 1.
- Category accents, same roles as the light palette: violet `#7C5CFC`,
  blue `#5BA3F5`, teal `#00B894`, amber `#F2A600`, orange `#F47230`.
  On dark, accents go on strokes and glyphs, not text fills.

## Rules that differ from the light theme

- First element is a **solid** dark rect (`#120E24` or similar), then the
  gradient rect over it. The gradient alone reads as transparent to the
  checker, and text contrast is measured against the solid one.
- A label that needs a background rect takes the **local panel colour**, not
  white. Better: keep labels off lines entirely and let the arrows run
  through empty gutters.
- Badge pills sit on a card edge, half in half out: a rounded rect
  (`rx = h/2`) with bold 12 text, dark ink (`#191919`) on amber, very dark
  tint on teal.
- Numbered circles: fill `#241B4D`, stroke `#7C5CFC`, white bold number.
- Footer bar: full-width rounded rect `#1A1530` / `#3A3358`, small-caps
  label in the accent (`letter-spacing 1`), body text under it, one outlined
  pill on the right for the standing constraint.
- Font sizes: the checker scales to 900 px wide, so on a 1000-wide canvas
  keep every font at 12 or more; on a 1500-wide canvas the floor rises to
  17. Design at 1000 wide unless the user wants a widescreen slide.

## Recipe order

1. Solid base rect, gradient rect, glow rect.
2. Title (bold, 26–32) and one muted subtitle line.
3. Group frames (dashed `#3A3358`, `stroke-dasharray 6 6`) for the columns
   that are categories; a glowing accent card for the centre.
4. Arrows and lines; polygon arrowheads in `#8A93A3` or the accent.
5. Cards, chips, glyphs. Icons: a 36–44 rounded tile in a tinted fill with
   the accent stroke, a simple white glyph inside (person, check, lines,
   chip, cylinder). No external images.
6. Numbered legend row, then the footer bar.

## After drawing

Run `check` and `render` as usual. Expect the checker to be happy: the
palette above clears 4.5 to 1 everywhere. Then look at the PNG and check the
glow does not wash out text and the pills do not cover card titles.