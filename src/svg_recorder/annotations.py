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
from typing import Callable, NamedTuple, Union

from wcwidth import wcswidth

from .svgwriter import BASELINE, fmt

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


class SvgError(ValueError):
    """An SVG that annotations cannot be added to."""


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


_SVG_TAG = re.compile(r"<svg\b[^>]*>")
_LOOP = re.compile(r"animation:[anm]\d+ ([\d.]+)s steps\(1,end\) infinite")
_SERIAL = re.compile(r"\.[nm](\d+)\{")
_STYLE = re.compile(r"(<style>)(.*?)(</style>)", re.S)
# The timed parts of a style sheet that svg_recorder writes:
_PERCENT = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)%\{")                          # looping keyframe
_LOOP_LEN = re.compile(r"(animation:\w+ )(\d+(?:\.\d+)?)(s steps\(1,end\) infinite)")
_DELAY = re.compile(r"(animation-delay:)(\d+(?:\.\d+)?)(s)")                     # play-once frame
_START = re.compile(r"(steps\(1,start\) )(\d+(?:\.\d+)?)(s forwards)")           # play-once note

BACKDROP = "fill:#000;fill-opacity:0.45"


def loop_duration(svg: str) -> float | None:
    """The length of a looping animation in seconds, or None if it plays once."""
    m = _LOOP.search(svg)
    return float(m.group(1)) if m else None


def _number_attr(tag: str, name: str) -> float:
    m = re.search(rf'\s{name}="([\d.]+)"', tag)
    if not m:
        raise SvgError(f"the <svg> element has no numeric {name}")
    return float(m.group(1))


def _retime_css(css: str, shift: Callable[[float], float],
                duration: float | None, new_duration: float | None) -> str:
    """Move every time in a style sheet through `shift`, and stretch a loop to new_duration."""
    def sub(pattern: re.Pattern, f: Callable[[float], float], text: str) -> str:
        return pattern.sub(lambda m: m.group(1) + fmt(f(float(m.group(2)))) + m.group(3), text)

    if duration is not None and new_duration is not None:
        css = _PERCENT.sub(lambda m: fmt(100.0 * shift(float(m.group(1)) * duration / 100.0)
                                         / new_duration) + "%{", css)
        css = sub(_LOOP_LEN, lambda _: new_duration, css)
    else:
        css = sub(_DELAY, shift, css)
        css = sub(_START, shift, css)
    return css


def _timing_css(name: str, start: float, stop: float | None, duration: float | None) -> str:
    """Show elements of class `name` from `start` until `stop`, or to the end if stop is None."""
    if duration is not None:
        frames = "0%{visibility:hidden}" if start > 0 else ""
        frames += f"{fmt(100.0 * start / duration)}%{{visibility:visible}}"
        if stop is not None:
            frames += f"{fmt(100.0 * stop / duration)}%{{visibility:hidden}}"
        return (f".{name}{{animation:{name} {fmt(duration)}s steps(1,end) infinite}}"
                f"@keyframes {name}{{{frames}}}")
    # steps(1,start) for the reason given in SvgWriter.to_string.  Of two
    # animations that have both run, the later one in the list wins.
    show = f"{name} 1ms steps(1,start) {fmt(start)}s forwards"
    css = f"@keyframes {name}{{to{{visibility:visible}}}}"
    if stop is None:
        return f".{name}{{visibility:hidden;animation:{show}}}" + css
    hide = f"{name}h 1ms steps(1,start) {fmt(stop)}s forwards"
    return (f".{name}{{visibility:hidden;animation:{show},{hide}}}" + css
            + f"@keyframes {name}h{{to{{visibility:hidden}}}}")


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
    in file order at the same time, move later by its length, and a looping
    SVG's loop grows to match.  A modal is drawn over the SVG for its pause.
    Entry times are times in `svg` as it is.  In a looping SVG an entry at or
    past the loop's end would never be seen and is left out.
    """
    tag_match = _SVG_TAG.search(svg)
    end = svg.rfind("</svg>")
    if not tag_match or end < 0:
        raise SvgError("no <svg> element found")
    tag = tag_match.group(0)
    width, height = _number_attr(tag, "width"), _number_attr(tag, "height")
    if not re.search(r'\sviewBox="[^"]*"', tag):
        raise SvgError("the <svg> element has no viewBox")

    duration = loop_duration(svg)
    entries = sorted(entries, key=lambda entry: entry.t)
    if duration is not None:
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
    new_duration = duration + added if duration is not None else None

    inner = svg[tag_match.end():end]
    if pauses:
        # Frame times are read back from rounded percentages or delays; a frame
        # within `eps` of a pause is the one shown during it, not one after it.
        eps = 0.001 + (duration or 0.0) * 1e-5

        def shift(t: float) -> float:
            return t + sum(seconds for at, seconds in pauses if t > at + eps)

        inner = _STYLE.sub(lambda m: m.group(1) + _retime_css(m.group(2), shift, duration, new_duration)
                           + m.group(3), inner)

    css: list[str] = []
    parts: list[str] = []
    serial = max([int(n) for n in _SERIAL.findall(svg)] + [0])

    def timed_group(start: float, stop: float | None, body: str) -> str:
        nonlocal serial
        if start <= 0 and stop is None:
            return body
        serial += 1
        name = f"{'m' if stop is not None else 'n'}{serial}"
        css.append(_timing_css(name, start, stop, new_duration))
        return f'<g class="{name}">{body}</g>'

    cw, ch = cell
    notes = [(t, e) for t, e in timed if isinstance(e, Note)]
    foot_h = 0
    if notes:
        cols = max(1, int(width) // cw)
        wrapped = [(t, textwrap.wrap(note.text, cols)) for t, note in notes]
        foot_h = max(len(lines) for _, lines in wrapped + [(0, [""])]) * ch
        bg, fg = (escape(c, quote=True) for c in colors)
        back = f'<rect x="0" y="{fmt(height)}" width="{fmt(width)}" height="{foot_h}" style="fill:{bg}"/>'
        parts.append(back)
        for t, lines in wrapped:
            body = back + "".join(
                f'<text x="0" y="{fmt(height + i * ch + BASELINE)}" textLength="{len(line) * cw}" '
                f'style="fill:{fg}">{escape(line, quote=False)}</text>'
                for i, line in enumerate(lines))
            parts.append(timed_group(t, None, body))

    for t, pause in timed:
        if isinstance(pause, Pause) and pause.lines:
            parts.append(timed_group(t, t + pause.seconds, modal_markup(pause.lines, width, height, colors)))

    if foot_h:
        new_height = fmt(height + foot_h)
        tag = re.sub(r'(\sheight=")[\d.]+(")', rf"\g<1>{new_height}\g<2>", tag, count=1)
        tag = re.sub(r'(\sviewBox=")[^"]*(")', rf"\g<1>0 0 {fmt(width)} {new_height}\g<2>", tag, count=1)
    if "</style>" in inner:
        head, _, rest = inner.partition("</style>")
        inner = head + "".join(css) + "</style>" + rest
    elif css:
        inner = f"<style>{''.join(css)}</style>" + inner
    return svg[:tag_match.start()] + tag + inner + "".join(parts) + svg[end:]
