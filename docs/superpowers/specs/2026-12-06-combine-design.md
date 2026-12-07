# `--combine`: design

## Intent

Join several SVGs into one that plays them back to back, so a long demo can be
recorded (and re-recorded) in pieces, then shipped and annotated as a single
SVG.  The expected inputs are clips recorded in the same terminal, without
footers; anything else should still come out right, if not pretty.

## Invocation (agreed)

```
svg_recorder --combine intro.svg demo.svg outro.svg [-o tutorial.svg] [--no-loop] [--gzip] [--html]
```

- Two or more `.svg` or `.svgz` files, played in the order given.
- The result goes to `-o`, or else to `FIRST-combined.svg` in the current
  directory (`.svgz` with `--gzip`), like `--annotate`'s `FIRST-annotated.svg`.
  `--html` also writes the player page.
- The result loops unless `--no-loop` is given, whatever the inputs did.
- Refused with `--combine`: a command argument, `--annotate`, and the recording
  and rendering switches (`-c`, `-F`, `--keep-recording`, `--time-compress`,
  `-f`, `--cursor`).  `-t` and `--footer-colors` are ignored, as they are by
  `--annotate`, since their defaults cannot be told apart from a given value.

## Goals

- Each clip looks exactly as it did on its own; clips follow one another with
  no gap and no overlap.
- The result is an ordinary svg_recorder SVG: self-contained, animates in an
  `<img>` on GitHub, plays in the `--html` player, and can be annotated and
  combined again.  Pauses and titles between clips come from `--annotate` on
  the result.
- Clips of different sizes work: the canvas is as wide as the widest clip and as
  tall as the tallest; a smaller clip sits at the top left and the rest of the
  canvas takes that clip's background colour.

## Non-goals

- Transitions, gaps or titles between clips (use `--annotate`).
- Sharing identical patches between clips: each clip keeps its own `<defs>`, so
  the result is about the size of the inputs together.
- SVGs not written by svg_recorder, and SVGs written before this change (see
  "One format"): they are refused with a message to render them again from
  their `.cast` files.

## Anti-goals

- Any part of a clip (frame, note, modal) showing during another clip.
- An output that `--annotate` can no longer read.

## Constraints found while spiking

Checked in headless Chrome with hand-made two-clip SVGs; Firefox is still to be
checked, since its snap build would not run with a scratch profile.

1. **No descendant selectors.**  Chrome does not match a scoped rule such as
   `.c1 text` against content drawn by `<use>`, and svg_recorder draws every
   repeated patch with `<use>`.  So each clip's names are renumbered instead
   (see "One format").  `b`, `i` and `u` mean the same in every SVG and stay
   shared.
2. **Default text colour by inheritance.**  Today the palette foreground is the
   `fill` in the global `text{}` rule.  In the result that rule keeps only the
   font and `white-space`, and each clip's wrapper group sets its own `fill`.
   Inheritance does reach `<use>` content, so each clip keeps its own default
   colour.
3. **Hide clips with `visibility`, not `opacity`.**  A child that is
   `visibility:visible` overrides a hidden parent, so the wrapper alone cannot
   hide a clip's revealed frames: every timed class also turns hidden at its
   clip's end.  An `opacity` wrapper would avoid that, but its animations never
   changed in headless Chrome screenshots, so it could not be verified, while
   `visibility` is what every svg_recorder SVG already relies on.
4. **Stay readable by `--annotate`.**  Met by "One format": `--annotate`,
   `--combine` and the renderer read and write timing through one module.

## One format (added after review)

Reading the format back exposed how it had grown: looping frames named `tN`
with animations `aN`; play-once frames timed by a shared `[class^=t]` rule
and per-class delays; notes `nN` and modals `mN` in two more forms, modals
with a second `mNh` animation; and an unnumbered erase class `.e`.  Before
`--combine`, every SVG svg_recorder writes moves to one form
(`src/svg_recorder/svgformat.py`):

- Everything that appears or disappears (frame, note, modal, clip) carries a
  timed class `tN` with one rule and keyframes of the same name, all lasting
  the whole SVG:
  `.t5{animation:t5 12.5s steps(1,end) infinite}@keyframes t5{0%{visibility:hidden}40%{visibility:visible}}`.
- A play-once SVG writes `forwards` in place of `infinite`, so it states its
  length (last frame plus the 2 s hold) as a loop does.  When a class ends
  hidden its last keyframe says so, since a finished play-once animation
  otherwise falls back to the element's own state, visible.  Verified in
  headless Chrome: after its end a play-once SVG is pixel-identical to the
  looping one's final hold.
- Every other name is numbered: `fN` and `gN` colours (the erase class becomes
  the `gN` of the terminal background), `pN` shared patches; `b`, `i`, `u` are
  fixed.
- Cost: looping SVGs grow about 0.2%, play-once ones about 3%.

So combining is renumbering: each clip's numbers are offset past the previous
clips', and a combined SVG is itself an ordinary input, which is why combining
again is supported.

## Approaches

**Timing**

1. **Read each clip's timing back, then write it afresh** (chosen).  For each
   timed class, collect when it turns visible or hidden; then write new CSS for
   the combined timeline.  Handles any mix of looping and play-once inputs, and
   either kind of output.
2. Offset each clip's existing CSS in place, as `--annotate` does for pauses.
   Less code, but cannot turn a looping clip into play-once or back, and every
   loop length and percentage would need rewriting anyway.

**Hiding a clip outside its turn**: `visibility` windows (chosen, see
constraint 3); `opacity` on a wrapper (unverifiable); animating `display`
(only recently animatable in browsers, uncertain inside an `<img>` on GitHub).

**Command line**: a switch taking the files (chosen); a `combine` subcommand
like `render`; a flag with the files as positional arguments (would change how
the recording command is parsed).

## Design

### Reading a clip

- The `<svg>` element needs a numeric `width` and `height` and a `viewBox`.
- The style sheet holds `text{}`, `.b`, `.i`, `.u`, `.fN{fill}`, `.gN{fill}`
  and timed rules.  Each timed rule becomes: class, list of (time, visible or
  hidden).  Anything else is an error: an older format ("render it again from
  its .cast file") or rules svg_recorder does not write.
- The `text{}` rule's `fill`, if any, is the clip's default text colour.
- The background `<rect width="100%" height="100%" fill="BG"/>`, the `<defs>`
  and the drawn elements are kept as they are, apart from the renumbering,
  which touches only `class`, `id` and `href` attributes inside tags.
- **Length.**  The stated length, looping or not.  A clip that never changes
  states none and lasts 2 s.

### Writing the result

- Clip *k* starts at the sum of the earlier lengths and ends one length later;
  the total is the sum of all lengths.
- `<svg>` with the canvas size and `xml:space="preserve"`.
- Style sheet: the shared `text{}` (font, `white-space`, no `fill`), `.b`,
  `.i`, `.u`; every clip's renumbered colour rules, plus one `fN` per clip for
  its default text colour; then the timed rules.
- Body: per clip, `<g class="tN fM">` (its turn and its text colour) holding
  its background rect, its `<defs>` and its elements, renumbered.
- Timing, per clip: the wrapper is visible from the clip's start to its end;
  each timed class has its changes moved by the clip's start, plus a change to
  hidden at the clip's end (except in the last clip, so its final frame stays).
  - Both kinds use the one timed-rule form, lasting the total; play-once
    writes `forwards`.

### Command line

`--combine FILE [FILE ...]`.  Fewer than two files, a missing or unreadable
file, a stray command argument or a refused switch is an error that names the
file or switch.  Files are read with the existing `.svg`/`.svgz` reader;
output naming, the `--html` name clash check and writing reuse the `--annotate`
code.

### Code

- New `src/svg_recorder/svgformat.py`: the timed-rule form, read and written,
  and the `<svg>` element checks; used by `svgwriter.py`, `annotations.py`
  (which now reads timing back, moves it and writes it afresh) and
  `combine.py`.
- New `src/svg_recorder/combine.py`: `read_clip()` and `combine()`.
- `cli.py`: the switch and `_combine()`.
- `player.html`: comments only; its timing code already handled both forms.
- README: a "Combining SVGs" section and the option in the list.

### Testing

- Reading looping, play-once, annotated and never-changing clips, and their
  lengths.
- Renaming: no class or id other than `b`, `i`, `u` shared between clips.
- Canvas size from clips of different sizes; each clip's background fills it.
- Timing in both output kinds: each clip's frames, notes and modals change only
  within its turn and are hidden after it; the last clip's final frame stays.
- Refusal of older-format and non-svg_recorder SVGs.
- `--annotate` on a combined result: pauses and modals move later clips; and
  combining that result again.
- Command line: default name, `-o`, `--gzip`, `--html`, `--no-loop`, errors.
- Visual: headless Chrome screenshots across clip boundaries in both kinds,
  and in the `--html` player; Firefox if it can be run.

### Left to the builder

Internal names and structure.
