# Annotation Box Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `--annotate` notes appear in a bordered Slate box, set in a tinted band below the terminal with equal gaps above and below it.

**Architecture:** A new `boxes.py` owns everything about how annotations look: sizes, colors, text wrapping, the band, the note box and the modal (moved out of `annotations.py`). `annotations.py` keeps parsing and timing and calls it. Both gaps are part of the SVG, so `player.html` is not touched.

**Tech Stack:** Python 3.11+, `wcwidth` (already a dependency), pytest; Chrome and Firefox for the final look.

**Spec:** `docs/superpowers/specs/2026-12-20-annotation-box-design.md`

## Global Constraints

- Slate: box `#1d2b3e`, text `#e8f0fa`, border `#5b8fc9`.
- Gap 14 px on all four sides of the box; note text 15 px, centered; a one-line note adds exactly 65 px to the SVG.
- Note font: `system-ui,-apple-system,Segoe UI,Roboto,sans-serif` (the player page's). No quotes in it, since it goes in a `style` attribute. No `textLength` on notes.
- With `--footer-colors BG FG`, the border is FG at opacity 0.5. Without it, the `--footer` keystroke row keeps `#303030` / `#f0f0f0`.
- Output must still be read by `svgformat.py` and `combine.py`, and pass `check_self_contained`.
- No changes to `player.html`, the annotation file format, or the set of switches. No new dependencies.
- Work on a branch named `annotation-box`. Do not push. Do not add the untracked `clip2*`, `combined*` and `tdb_debug_cloc*` files.
- Every task ends with `uv run pytest` green.

## Review Focus

- A note in capitals, which are wider than lowercase: it wraps early enough to stay inside the box. (Tasks 1 and 4)
- A note holding one unbroken string wider than the box, such as a path or URL: it is broken across lines, not drawn past the border. (Task 1)
- An SVG whose terminal background is missing or not written as `#rrggbb`: it gets the dark-terminal band, not an error. (Task 1)
- `--footer-colors "#303030" "#f0f0f0"`, the old defaults typed out: they are honored, not mistaken for "not given". (Task 3)
- A second annotation pass with a pause at the exact moment one note replaces another: never both notes, never neither. (Task 2)

---

### Task 1: `boxes.py`: colors, wrapping and the modal

**Files:**
- Create: `src/svg_recorder/boxes.py`
- Modify: `src/svg_recorder/annotations.py` (remove `modal_markup`, `_text_width`, `BACKDROP`; import from `boxes`)
- Create: `tests/test_boxes.py`; move the two `test_a_modal_is_centered…` / `test_a_modal_grows…` tests and `_boxes` there from `tests/test_annotations.py`

**Interfaces:**
- Consumes: `svgformat.fmt`
- Produces:
  - `class BoxColors(NamedTuple)`: `bg: str, fg: str, border: str, border_opacity: float = 1.0`
  - `SLATE: BoxColors`
  - `custom_colors(bg: str, fg: str) -> BoxColors`
  - `cells(text: str) -> int` (today's `_text_width`)
  - `note_width(text: str) -> float`, in px
  - `wrap_text(text: str, limit: float, width: Callable[[str], float]) -> list[str]`
  - `band_style(background: str | None) -> str`
  - `modal_markup(lines: tuple[str, ...], width: float, height: float, colors: BoxColors) -> str`

- [ ] **Step 1: Create the branch**

Run: `git switch -c annotation-box`

- [ ] **Step 2: Write the failing tests in `tests/test_boxes.py`**

```python
def test_colors():
    assert SLATE == ("#1d2b3e", "#e8f0fa", "#5b8fc9", 1.0)
    assert custom_colors("navy", "#fff") == ("navy", "#fff", "#fff", 0.5)

def test_wrap_text_fills_lines_up_to_the_limit():
    assert wrap_text("this note is much wider than twenty columns", 20, cells) == [
        "this note is much", "wider than twenty", "columns"]
    assert wrap_text("a  b", 20, cells) == ["a  b"]           # inner spaces are kept
    assert wrap_text("", 20, cells) == []

def test_wrap_text_breaks_a_word_wider_than_the_limit():
    assert wrap_text("see /usr/share/doc", 6, cells) == ["see", "/usr/s", "hare/d", "oc"]
    assert wrap_text("abc", 0, cells) == ["a", "b", "c"]      # always at least one character

def test_wrap_text_counts_wide_characters_double():
    assert wrap_text("日本語日本語", 4, cells) == ["日本", "語日", "本語"]

def test_note_width_errs_wide():
    assert note_width("hello") == pytest.approx(45)           # 0.6 em each at 15 px
    assert note_width("HELLO") == pytest.approx(60)           # 0.8 em: capitals, and m w @ % &
    assert note_width("日") == pytest.approx(18)              # two 0.6 em cells

@pytest.mark.parametrize("background, style", [
    ("#202124", "fill:#000;fill-opacity:0.38"),               # dark
    ("#000000", "fill:#fff;fill-opacity:0.1"),                # near black: lightened
    ("#f6f8fa", "fill:#000;fill-opacity:0.12"),               # light
    (None, "fill:#000;fill-opacity:0.38"), ("navy", "fill:#000;fill-opacity:0.38"),
])
def test_band_style_follows_the_terminal_background(background, style):
    assert band_style(background) == style
```

In the two moved modal tests pass `SLATE` for the colors, and add to the first:

```python
    assert "fill:#1d2b3e;stroke:#5b8fc9;stroke-width:2" in markup
    assert "stroke-opacity:0.5" in modal_markup(("Hi",), 800, 476, custom_colors("navy", "#fff"))
```

Add a modal test for wide characters: for `modal_markup(("日本語" * 20,), 800, 476, SLATE)`, every wrapped line satisfies `cells(line) * 0.6 * size <= box width`, with `size` read from the markup's `font-size`.

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_boxes.py -q`
Expected: FAIL, no module named `svg_recorder.boxes`

- [ ] **Step 4: Implement `boxes.py`**

- `wrap_text` is greedy over `re.findall(r"\s+|\S+", text.strip())`. A word that does not fit starts a new line, and is then split by characters while it is wider than `limit`. Zero-width characters stay with the character before them.
- `band_style` uses the thresholds in `player.html`: luma `0.2126 r + 0.7152 g + 0.0722 b` over 140 is light, under 20 is near black.
- `modal_markup` keeps its sizing loop, with `wrap_text(line, cols, cells) or [""]` in place of `textwrap.wrap`; colors are escaped with `escape(c, quote=True)` as now. `stroke-opacity` is written only when it is not 1.
- In `annotate_svg`, pass `custom_colors(*colors)` to `modal_markup` for now; Task 2 changes the default.

- [ ] **Step 5: Run everything**

Run: `uv run pytest -q`
Expected: PASS

- [ ] **Step 6: Commit** `boxes.py`, `annotations.py`, both test files, and the spec and plan documents: "Move modal drawing to boxes.py and wrap text by its width"

---

### Task 2: Notes in a box

**Files:**
- Modify: `src/svg_recorder/boxes.py`, `src/svg_recorder/annotations.py` (`annotate_svg`; `CELL`, its `cell` parameter and the `BASELINE` import go away)
- Test: `tests/test_boxes.py`, `tests/test_annotations.py`, `tests/test_combine.py`, and the heights and colors in `tests/test_cli.py`

**Interfaces:**
- Consumes: Task 1
- Produces:
  - `wrap_note(text: str, width: float) -> list[str]`: lines of a note in an SVG `width` px wide, `[]` for a blank one
  - `band_height(rows: int) -> int`: `2*14 + rows*21 + 2*8`
  - `band_markup(top: float, width: float, rows: int, background: str | None) -> str`
  - `note_markup(lines: list[str], rows: int, top: float, width: float, colors: BoxColors) -> str`, where `top` is the top of the band
  - `annotate_svg(svg: str, entries: list[Entry], colors: tuple[str, str] | None = None) -> str`; `None` means `SLATE`

- [ ] **Step 1: Write the failing tests**

`tests/test_annotations.py`, where `svg()` is 160 x 51 px on a black background. This replaces `test_footer_row_is_added_below_the_svg`:

```python
def test_a_note_sits_in_a_box_midway_down_a_band_below_the_svg():
    out = annotate_svg(svg(), [Note(1.1, "Hello")])
    assert 'width="160" height="116" viewBox="0 0 160 116"' in out           # 51 + 65
    assert '<rect x="0" y="51" width="160" height="65" style="fill:#fff;fill-opacity:0.1"/>' in out
    assert ('<rect x="14" y="65" width="132" height="37" rx="8" '
            'style="fill:#1d2b3e;stroke:#5b8fc9;stroke-width:1.5"/>') in out  # 14 px above, 14 below
    assert ('<text x="80" y="83.5" text-anchor="middle" dominant-baseline="central" '
            'style="font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;'
            'font-size:15px;fill:#e8f0fa">Hello</text>') in out
    assert check_self_contained(out) == []
```

New tests, by name and what each asserts:

- `test_a_note_shows_only_until_the_next_one`: notes "Hello" at 1.1 and "welcome" at 5.5 give `shown` of `[(0.0, False), (1.1, True), (5.5, False)]` and `[(0.0, False), (5.5, True)]`.
- `test_a_blank_note_hides_the_box`: `Note(1.0, "Hello"), Note(2.0, "")` gives `[(0.0, False), (1.0, True), (2.0, False)]` for "Hello", and exactly one `rx="8"` in the output.
- `test_only_blank_notes_add_no_band`: `annotate_svg(src, [Note(1.0, "")]) == src`.
- `test_of_two_notes_at_one_time_the_later_wins`: `Note(1.0, "a"), Note(1.0, "b")` draws "b" and not "a".
- `test_the_box_keeps_the_height_of_the_longest_note`: with "short" and "this note is much wider than twenty columns", both boxes have the same `y` and `height`, the SVG height is `51 + band_height(rows)` with `rows` the longest note's line count, and the single line of "short" is at the box's vertical center.
- `test_a_very_narrow_svg_still_gets_a_valid_box`: in a 20 px wide SVG, no `width` or `height` in the output is negative.
- `test_a_pause_where_one_note_replaces_another_keeps_one_showing`: annotate with "a" at 1.0 and "b" at 5.5, then again with `Pause(5.5, 1.0)` and with `Pause(5.4, 1.0)`; each time, the moment "a" hides is the moment "b" shows.
- `test_colors_given_replace_the_slate`: `colors=("navy", "#fff")` gives `fill:navy;stroke:#fff;stroke-opacity:0.5;stroke-width:1.5` for the box and `fill:#fff` for the text; a modal in the same call has `fill:navy`.

In `tests/test_combine.py`, `test_an_annotated_clip_keeps_its_box_when_combined`: combine an annotated SVG with a plain one; the result passes `svg_timing`, is as tall as the annotated one, holds the box `<rect … rx="8" …>` unchanged, and the note's class is hidden again by the end of the first clip.

Existing tests that pin the old footer change to match: one-line note heights are 51 + 65 = 116, stacked passes add 65 each (68, 133, 198 with the keystroke footer), and the CLI's "welcome to this recording" wraps to three lines (`"welcome to"`, `"this"`, `"recording"`), making 51 + 107 = 158. Modal color assertions in `tests/test_annotations.py` become Slate.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest -q`
Expected: FAIL in the tests above; parsing, pause and modal-timing tests still pass

- [ ] **Step 3: Implement the four functions in `boxes.py` and rework the notes part of `annotate_svg`**

- Text gets the SVG width less `2 * (14 + 15)` px; clamp the box width to at least 1 px.
- Draw the band once, untimed. Each non-blank note is a `timed_group` with changes `[(t, True), (next_t, False)]`, where `next_t` is the output time of the next `Note`, blank or not; the last one has no hiding change. Skip a note whose `next_t` equals its `t`, since a class with no visible time must not be passed to `timed_group` as an empty list.
- The background is the `fill` of the first `<rect width="100%" height="100%" fill="…"/>` in the SVG, or `None`.
- Modals still cover and dim the terminal only, not the band.
- Update the `annotate_svg` and module docstrings, which describe a footer.

- [ ] **Step 4: Run everything**

Run: `uv run pytest -q`
Expected: PASS. The CLI still passes the old default colors, so its color assertions hold until Task 3.

- [ ] **Step 5: Commit** "Show annotation notes in a bordered box set off from the terminal"

---

### Task 3: `--footer-colors` and the README

**Files:**
- Modify: `src/svg_recorder/cli.py:54-55,119,222`, `README.md`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `annotate_svg(svg, entries, colors: tuple[str, str] | None)`, `RenderOptions.footer_colors`
- Produces: `args.footer_colors` is `None` unless the switch is given

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("flags, box", [
    ([], "fill:#1d2b3e;stroke:#5b8fc9"),
    (["--footer-colors", "#303030", "#f0f0f0"], "fill:#303030;stroke:#f0f0f0;stroke-opacity:0.5"),
])
def test_annotate_colors(tmp_path, monkeypatch, flags, box):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["-a", str(_notes(tmp_path)), str(_svg_to_annotate(tmp_path)), *flags]) == 0
    assert box in (tmp_path / "demo-annotated.svg").read_text()

def test_the_keystroke_footer_keeps_its_default_colors(tmp_path):
    svg = _svg_to_annotate(tmp_path, extra=["-f"]).read_text()
    assert "#303030" in svg and "#1d2b3e" not in svg
```

In `test_annotate_with_sleeps_and_modals`, the modal text color becomes `#e8f0fa`.

- [ ] **Step 2: Run them to see the default-color case fail**

Run: `uv run pytest tests/test_cli.py -q`
Expected: FAIL in `test_annotate_colors` with no flags

- [ ] **Step 3: Implement**

The argparse default becomes `None`. `options_from_args` falls back to `RenderOptions.footer_colors`; `_annotate` passes a tuple or `None`. New help text: `colors of the --footer row and, if given, of --annotate notes and modals in place of their own`.

- [ ] **Step 4: Update `README.md`**

In "Annotating an SVG", replace what it says about the footer: notes appear in a bordered box in a band below the terminal; the band has the same margin above and below the box, so with `--html` the note sits midway between the terminal and the playback controls; longer notes wrap and the box is as tall as the longest; the box is hidden while there is no note; `--footer-colors` replaces the default colors of notes and modals; annotating again adds a second band. Update the `--footer-colors` line in the Options block.

- [ ] **Step 5: Run everything, then commit** "Give notes and modals their own default colors"

Run: `uv run pytest -q`
Expected: PASS

---

### Task 4: Look at it in real browsers

**Files:** none, unless something looks wrong. Output goes in the scratchpad, not the repository.

- [ ] **Step 1: Render** `tdb_debug_cloc.svg` with `tdb_debug_cloc.txt`, `-o <scratchpad>/tdb.svg --html`, and a second copy whose notes add one all-capitals note long enough to wrap and one 120-character path.

- [ ] **Step 2: Measure in headless Chrome** on the `.html` page, at window widths of 1000 and 500 px, with a script added to a scratch copy of the page that reads `getBoundingClientRect()`:
  - terminal bottom to box top equals box bottom to `#bar` top, within 1 px
  - every note's text lies inside the box, left and right

- [ ] **Step 3: Look at screenshots** from Chrome and Firefox of the page and of the plain SVG, at a time with a note, a time without one, and during a modal. Repeat the Chrome page for a recording with a black background (`tests/benchmark.cast`, if its theme is black) and one with a light background.

- [ ] **Step 4: Play the page** past a note change, and seek backward over one: exactly one note shows at each point.

- [ ] **Step 5: Report** what was measured, with the paths of the rendered page and SVG for the user to judge. Expect further rounds on the look.
