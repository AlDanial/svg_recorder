"""Timed annotations: parse an --annotate file and apply it to an SVG.

An annotation file holds three kinds of entry, each at a time offset:
footer notes, pauses ([sleep S]) and pauses that show a modal title
([modal(S): text]).  Pauses hold the recording still, so every frame and
note after one is moved later by its length.
"""

from __future__ import annotations

import re
import textwrap
from html import escape
from pathlib import Path
from typing import NamedTuple, Union

from wcwidth import wcswidth

from .svgwriter import BASELINE
from .svgformat import HOLD, Change, SvgError, Timing, fmt, split_timing, svg_element, timing_css

CELL = (8, 17)  # the cell size svg_recorder draws with


class Note(NamedTuple):
    """Footer text shown from time t until the next note."""
    t: float
    text: str


class Pause(NamedTuple):
    """Hold the recording still at time t for `seconds`, showing `lines` in a modal if any."""
    t: float
    seconds: float
    lines: tuple[str, ...] = ()


Entry = Union[Note, Pause]


class AnnotationError(ValueError):
    """A line of the annotation file that cannot be read."""

    def __init__(self, line_no: int, reason: str):
        super().__init__(f"line {line_no}: {reason}")
        self.line_no = line_no


_TIME = re.compile(r"(?:(\d+):)?(\d+(?:\.\d*)?)$")
_SECONDS = r"(\d+(?:\.\d*)?|\.\d+)"
_DIRECTIVE = re.compile(r"\[\s*(sleep|modal)\b", re.I)
_SLEEP = re.compile(rf"\[\s*sleep\s+{_SECONDS}\s*\]$", re.I)
_MODAL = re.compile(rf"\[\s*modal\s*\(\s*{_SECONDS}\s*\)\s*:(.*)\]$", re.I)


def parse_time(text: str) -> float | None:
    """Seconds for 'M:S', 'M:S.F' or plain 'S' / 'S.F'; None if text is not a time."""
    m = _TIME.match(text)
    if not m:
        return None
    return int(m.group(1) or 0) * 60 + float(m.group(2))


def _pause(t: float, rest: str, line_no: int) -> Pause | None:
    """The [sleep S] or [modal(S): text] in `rest`, or None if it is a plain note."""
    kind = _DIRECTIVE.match(rest)
    if not kind:
        return None
    name = kind.group(1).lower()
    if name == "sleep":
        m = _SLEEP.match(rest)
        if not m:
            raise AnnotationError(line_no, "expected [sleep SECONDS], such as [sleep 3.1]")
        lines: tuple[str, ...] = ()
    else:
        m = _MODAL.match(rest)
        if not m:
            raise AnnotationError(line_no, "expected [modal(SECONDS): TEXT], such as [modal(2.5): The Title]")
        lines = tuple(part.strip() for part in m.group(2).split("\\n"))
        if not any(lines):
            raise AnnotationError(line_no, "a modal needs text to show")
    seconds = float(m.group(1))
    if seconds <= 0:
        raise AnnotationError(line_no, f"{name} needs a number of seconds greater than 0")
    return Pause(t, seconds, lines)


def parse_annotations(text: str) -> list[Entry]:
    """The entries of an annotation file, in time order.

    Each line is a time offset followed by one of:
      text                   shown in the footer from then until the next note;
                             no text at all blanks the footer
      [sleep S]              hold the recording still for S seconds
      [modal(S): text]       hold it still for S seconds with `text` in a modal;
                             a literal \\n in the text starts a new line
    Blank lines and lines whose first non-blank character is '#' are skipped.
    Entries at the same time keep the order of their lines.
    """
    entries: list[Entry] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        stamp, _, rest = line.replace("\t", " ").partition(" ")
        t = parse_time(stamp)
        if t is None:
            raise AnnotationError(line_no, f"expected a time such as 1:03 or 2:59.5, not {stamp!r}")
        rest = rest.strip()
        entries.append(_pause(t, rest, line_no) or Note(t, rest))
    entries.sort(key=lambda entry: entry.t)  # stable: of two notes at one time the later line wins
    return entries


def load_annotations(path: str | Path) -> list[Entry]:
    return parse_annotations(Path(path).read_text(encoding="utf-8"))


_STYLE = re.compile(r"<style>(.*?)</style>", re.S)

BACKDROP = "fill:#000;fill-opacity:0.45"


def _text_width(line: str) -> int:
    """Terminal cells the line takes up (wide characters count twice)."""
    width = wcswidth(line)
    return width if width >= 0 else len(line)


def modal_markup(lines: tuple[str, ...], width: float, height: float,
                 colors: tuple[str, str]) -> str:
    """A rounded box in the middle of a width x height area, with the area dimmed behind it.

    The box takes about a fifth of each dimension and grows to fit its text,
    which is set large and wraps to stay within the area; the text shrinks if
    it would otherwise not fit.
    """
    bg, fg = (escape(c, quote=True) for c in colors)
    size = max(12, min(48, round(height * 0.06)))
    while True:
        advance, line_h = 0.6 * size, round(1.3 * size)
        pad_x, pad_y = size, round(0.75 * size)
        cols = max(1, int((0.9 * width - 2 * pad_x) / advance))
        wrapped = [piece for line in lines for piece in (textwrap.wrap(line, cols) or [""])]
        text_w = max(_text_width(line) for line in wrapped) * advance
        box_w = min(max(0.2 * width, text_w + 2 * pad_x), 0.95 * width)
        box_h = max(0.2 * height, len(wrapped) * line_h + 2 * pad_y)
        if box_h <= 0.9 * height or size <= 10:
            break
        size -= 2
    x, y = (width - box_w) / 2, (height - box_h) / 2
    top = y + (box_h - len(wrapped) * line_h) / 2
    out = [f'<rect width="{fmt(width)}" height="{fmt(height)}" style="{BACKDROP}"/>',
           f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(box_w)}" height="{fmt(box_h)}" '
           f'rx="{round(size / 2)}" style="fill:{bg};stroke:{fg};stroke-width:2"/>']
    for i, line in enumerate(wrapped):
        if line:
            out.append(f'<text x="{fmt(width / 2)}" y="{fmt(top + (i + 0.5) * line_h)}" '
                       f'text-anchor="middle" dominant-baseline="central" '
                       f'style="font-size:{size}px;font-weight:bold;fill:{fg}">'
                       f'{escape(line, quote=False)}</text>')
    return "".join(out)


def annotate_svg(svg: str, entries: list[Entry], colors: tuple[str, str] = ("#303030", "#f0f0f0"),
                 cell: tuple[int, int] = CELL) -> str:
    """A copy of `svg` with the annotation entries applied.

    Notes go in a footer below the SVG, as many rows tall as the longest note
    needs once wrapped to its width; with no notes no footer is added.  Each
    pause holds the recording still: frames and entries after it, in time or
    in file order at the same time, move later by its length, and the SVG
    grows to match.  A modal is drawn over the SVG for its pause.  Entry times
    are times in `svg` as it is.  In a looping SVG an entry at or past the
    loop's end would never be seen and is left out; a play-once SVG grows to
    reach it.
    """
    tag_match, width, height, end = svg_element(svg)
    tag = tag_match.group(0)
    inner = svg[tag_match.end():end]
    style = _STYLE.search(inner)
    timing, static_css = split_timing(style.group(1)) if style else (Timing(), "")

    duration = timing.duration
    entries = sorted(entries, key=lambda entry: entry.t)
    if duration is not None and timing.loop:
        entries = [e for e in entries if e.t < duration]

    # Output time of each entry, and the pauses as (input time, seconds).
    timed: list[tuple[float, Entry]] = []
    pauses: list[tuple[float, float]] = []
    added = 0.0
    for entry in entries:
        timed.append((entry.t + added, entry))
        if isinstance(entry, Pause):
            pauses.append((entry.t, entry.seconds))
            added += entry.seconds

    if pauses and timing.classes:
        # Times are read back from rounded percentages; a frame within `eps`
        # of a pause is the one shown during it, not one after it.
        eps = 0.001 + (duration or 0.0) * 1e-5

        def shift(t: float) -> float:
            return t + sum(seconds for at, seconds in pauses if t > at + eps)

        timing.classes = {name: [(shift(t), v) for t, v in changes]
                          for name, changes in timing.classes.items()}

    parts: list[str] = []
    serial = max([int(name[1:]) for name in timing.classes] + [0])

    def timed_group(changes: list[Change], body: str) -> str:
        nonlocal serial
        if changes == [(0.0, True)] or not changes:
            return body
        serial += 1
        name = f"t{serial}"
        timing.classes[name] = changes
        return f'<g class="{name}">{body}</g>'

    cw, ch = cell
    notes = [(t, e) for t, e in timed if isinstance(e, Note)]
    foot_h = 0
    if notes:
        cols = max(1, int(width) // cw)
        wrapped = [(max(t, 0.0), textwrap.wrap(note.text, cols)) for t, note in notes]
        foot_h = max(len(lines) for _, lines in wrapped + [(0, [""])]) * ch
        bg, fg = (escape(c, quote=True) for c in colors)
        back = f'<rect x="0" y="{fmt(height)}" width="{fmt(width)}" height="{foot_h}" style="fill:{bg}"/>'
        parts.append(back)
        for t, lines in wrapped:
            body = back + "".join(
                f'<text x="0" y="{fmt(height + i * ch + BASELINE)}" textLength="{len(line) * cw}" '
                f'style="fill:{fg}">{escape(line, quote=False)}</text>'
                for i, line in enumerate(lines))
            parts.append(timed_group([(t, True)], body))

    for t, pause in timed:
        if isinstance(pause, Pause) and pause.lines:
            parts.append(timed_group([(t, True), (t + pause.seconds, False)],
                                     modal_markup(pause.lines, width, height, colors)))

    # The new length: a loop grows by its pauses; a play-once SVG, or one that
    # never changed, also grows to show its last entry before a final hold.
    new_duration = (duration or 0.0) + added
    if duration is None or not timing.loop:
        last = max([t + (e.seconds if isinstance(e, Pause) else 0.0) for t, e in timed] + [0.0])
        if last >= new_duration:
            new_duration = last + HOLD
    timing.duration = new_duration
    css = static_css + timing_css(timing) if timing.classes else static_css

    if foot_h:
        new_height = fmt(height + foot_h)
        tag = re.sub(r'(\sheight=")[\d.]+(")', rf"\g<1>{new_height}\g<2>", tag, count=1)
        tag = re.sub(r'(\sviewBox=")[^"]*(")', rf"\g<1>0 0 {fmt(width)} {new_height}\g<2>", tag, count=1)
    if style:
        inner = inner[:style.start(1)] + css + inner[style.end(1):]
    elif css:
        inner = f"<style>{css}</style>" + inner
    return svg[:tag_match.start()] + tag + inner + "".join(parts) + svg[end:]
