# Annotation box: design

Status: approved 2026-12-20, with the Slate colors.  Items marked *(call)* were
proposed by the author of this document and approved with it.

## Intent

Notes added with `--annotate` sit directly under the terminal's last row, in the
terminal's font and starting at its left edge, so they read as one more line of
terminal output.  Make them distinct: set off from the terminal by a vertical
gap, in a bordered box, with their own text and background colors.  On an
`--html` page the box sits midway between the terminal and the playback
controls.  The look may take a few rounds to settle, so its sizes and colors
belong in named constants in one place.

## Approaches

- **A. Backdrop (chosen).**  The box sits in a tinted band that belongs to the
  SVG.  One solid panel, the same on any page.
- **B. Detached.**  The gaps are transparent and the page shows through.
  Stronger separation, but the look depends on the page, and the player page and
  `--combine` would both need work.

## Layout

```
 terminal (with its --footer keystroke row, if any)
 ---------------------------------------------------  band starts
   14 px gap
   [ rounded, bordered box, 14 px in from each side ]
   14 px gap
 ---------------------------------------------------  SVG ends; player controls follow
```

- Both gaps are inside the SVG, so they stay equal when the player page scales
  it, and `player.html` does not change.  A plain SVG shows the same margin
  below the box.
- A one-line note makes the SVG 65 px taller; today it is 17 px.  *(call)*
- The box is as tall as the longest note needs, for the whole recording, so it
  never changes size.  Shorter notes are centered in it.  *(call)*
- While there is no note to show, the box is hidden and only the band is seen.
  If no note has any text, no band is added.  *(call)*
- `--html` without notes looks as it does today.  *(call)*

## Look

- Text: the sans-serif system font the player page uses, 15 px, centered.
  *(call)*
- Colors: Slate, picked from four rendered mockups.

  | Scheme | Box | Text | Border |
  |---|---|---|---|
  | **Slate (chosen)** | `#1d2b3e` | `#e8f0fa` | `#5b8fc9` |
  | Paper | `#fdf3d3` | `#3b2f14` | `#d8a93c` |
  | Violet | `#2b2545` | `#eeeafd` | `#8f7fe0` |
  | Teal | `#10312f` | `#dcf6f0` | `#3fa796` |

- Band: the terminal background, darkened.  A near-black background is
  lightened instead, since darkening it would not show.  The player page picks
  its own background by the same rule.
- Modals take the same default colors, so all annotations match.  Their size,
  position and font stay as they are.  *(call)*
- `--footer-colors BG FG` still overrides the keystroke row, notes and modals.
  The border is then FG at half strength.  Without the switch, the keystroke row
  keeps its present colors.  *(call)*

## Constraints

- Nothing in the SVG can measure text, and the sans-serif font differs between
  systems.  Wrap by an estimated width that errs wide, counting wide (CJK)
  characters double.  Modals wrap by character count and have the same CJK
  flaw, so both use one wrapping function.
- No `textLength` on notes: it would stretch a proportional font.
- Each note is visible only until the next one, instead of being painted over by
  it, so that the edges of stacked boxes do not build up.  Of two notes at the
  same time the later line still wins.
- The output stays in the format `svgformat.py` reads back, so it can still be
  annotated again (which adds a second band below the first) and combined.

## Not included

- No change to the annotation file format, and no new switches.
- No highlighting of regions of terminal text; that is separate, later work.

## Done when

- `uv run pytest` passes, with tests for the equal gaps, the box and its
  colors with and without `--footer-colors`, hidden and replaced notes,
  wrapping, the band on dark, black and light terminals, a second annotation
  pass, and combining an annotated SVG.
- The `tdb_debug_cloc` sample has been looked at in Chrome and Firefox, as a
  plain SVG and as an `--html` page, with equal gaps measured on the page.
- The README describes the box and the colors.
