"""How annotations look: their colors, sizes and text wrapping.

Nothing in an SVG can measure text, so text is wrapped by an estimate of its
width that errs on the wide side.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from html import escape
from typing import NamedTuple

from wcwidth import wcswidth, wcwidth

from .svgformat import fmt

# A note's box sits in a band below the terminal, GAP px from each edge of it.
GAP = 14
NOTE_SIZE = 15             # the font size of a note, px
NOTE_LINE = 21             # px from one line of a note to the next
NOTE_PAD = (15, 8)         # px between the box's border and its text, across and down
NOTE_RADIUS = 8
NOTE_BORDER = 1.5
# The player page's font.  It goes in a style attribute, so no quotes.
NOTE_FONT = "system-ui,-apple-system,Segoe UI,Roboto,sans-serif"

BACKDROP = "fill:#000;fill-opacity:0.45"


class BoxColors(NamedTuple):
    """The colors of a note's box or a modal, each any CSS color."""
    bg: str
    fg: str
    border: str
    border_opacity: float = 1.0


SLATE = BoxColors("#1d2b3e", "#e8f0fa", "#5b8fc9")


def custom_colors(bg: str, fg: str) -> BoxColors:
    """Box colors for a background and text color, with a border between the two."""
    return BoxColors(bg, fg, fg, 0.5)


def _box(x: float, y: float, width: float, height: float, radius: float, border: float,
         colors: BoxColors) -> str:
    bg, stroke = escape(colors.bg, quote=True), escape(colors.border, quote=True)
    opacity = "" if colors.border_opacity == 1 else f"stroke-opacity:{fmt(colors.border_opacity)};"
    return (f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(width)}" height="{fmt(height)}" '
            f'rx="{fmt(radius)}" style="fill:{bg};stroke:{stroke};{opacity}stroke-width:{fmt(border)}"/>')


def cells(text: str) -> int:
    """Terminal cells the text takes up (wide characters count twice)."""
    width = wcswidth(text)
    return width if width >= 0 else len(text)


def note_width(text: str) -> float:
    """The width of a note's text in px, on the wide side.

    The sans-serif font differs between systems; 0.6 em a character is more
    than any of the usual ones needs for lowercase text, and 0.8 em for capitals.
    """
    ems = 0.0
    for char in text:
        if char.isupper() or char in "mw@%&":
            ems += 0.8
        else:
            ems += 0.6 * abs(wcwidth(char))  # -1, for a control character, counts as one cell
    return ems * NOTE_SIZE


def wrap_text(text: str, limit: float, width: Callable[[str], float]) -> list[str]:
    """`text` in lines whose `width` is at most `limit`, broken at spaces.

    A word wider than `limit` is broken anywhere, with at least one character
    to a line.  Spaces inside a line are kept as they are.
    """
    lines: list[str] = []
    line = space = ""
    for word in re.findall(r"\s+|\S+", text.strip()):
        if word.isspace():
            space = word
            continue
        if line and width(line + space + word) <= limit:
            line += space + word
            continue
        if line:
            lines.append(line)
        line = ""
        for char in word:
            # A combining mark has no width and stays with its letter.
            if line and width(char) > 0 and width(line + char) > limit:
                lines.append(line)
                line = ""
            line += char
    return lines + [line] if line else lines


def wrap_note(text: str, width: float) -> list[str]:
    """The lines of a note in the box of an SVG `width` px wide; none for a blank note."""
    return wrap_text(text, width - 2 * (GAP + NOTE_PAD[0]), note_width)


def band_height(rows: int) -> int:
    """The height of a band whose box holds `rows` lines."""
    return 2 * GAP + rows * NOTE_LINE + 2 * NOTE_PAD[1]


def band_markup(top: float, width: float, rows: int, background: str | None) -> str:
    """The band at `top`, for a box of `rows` lines, on a terminal of `background` color."""
    return (f'<rect x="0" y="{fmt(top)}" width="{fmt(width)}" height="{band_height(rows)}" '
            f'style="{band_style(background)}"/>')


def note_markup(lines: list[str], rows: int, top: float, width: float, colors: BoxColors) -> str:
    """The box of a band at `top` with the note `lines` centered in it."""
    box_h = band_height(rows) - 2 * GAP
    first = top + GAP + (box_h - len(lines) * NOTE_LINE) / 2
    fg = escape(colors.fg, quote=True)
    return _box(GAP, top + GAP, max(1, width - 2 * GAP), box_h, NOTE_RADIUS, NOTE_BORDER, colors) + "".join(
        f'<text x="{fmt(width / 2)}" y="{fmt(first + (i + 0.5) * NOTE_LINE)}" text-anchor="middle" '
        f'dominant-baseline="central" style="font-family:{NOTE_FONT};font-size:{NOTE_SIZE}px;fill:{fg}">'
        f'{escape(line, quote=False)}</text>'
        for i, line in enumerate(lines))


def band_style(background: str | None) -> str:
    """The fill that sets the band around a note's box off from the terminal.

    It tints the terminal background the way the player page does: darker, or
    lighter if the background is too near black for darker to show.  A
    background not written in hex (#rgb, #rgba, #rrggbb or #rrggbbaa) is
    taken to be dark.
    """
    digits = background[1:] if background and re.fullmatch(r"#[0-9a-fA-F]{3,8}", background) else ""
    if len(digits) in (3, 4):
        digits = "".join(d * 2 for d in digits[:3])
    if len(digits) in (6, 8):
        r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if luma > 140:
            return "fill:#000;fill-opacity:0.12"
        if luma < 20:
            return "fill:#fff;fill-opacity:0.1"
    return "fill:#000;fill-opacity:0.38"


def modal_markup(lines: tuple[str, ...], width: float, height: float, colors: BoxColors) -> str:
    """A rounded box in the middle of a width x height area, with the area dimmed behind it.

    The box takes about a fifth of each dimension and grows to fit its text,
    which is set large and wraps to stay within the area; the text shrinks if
    it would otherwise not fit.
    """
    fg = escape(colors.fg, quote=True)
    size = max(12, min(48, round(height * 0.06)))
    while True:
        advance, line_h = 0.6 * size, round(1.3 * size)
        pad_x, pad_y = size, round(0.75 * size)
        cols = max(1, int((0.9 * width - 2 * pad_x) / advance))
        wrapped = [piece for line in lines for piece in (wrap_text(line, cols, cells) or [""])]
        text_w = max(cells(line) for line in wrapped) * advance
        box_w = min(max(0.2 * width, text_w + 2 * pad_x), 0.95 * width)
        box_h = max(0.2 * height, len(wrapped) * line_h + 2 * pad_y)
        if box_h <= 0.9 * height or size <= 10:
            break
        size -= 2
    x, y = (width - box_w) / 2, (height - box_h) / 2
    top = y + (box_h - len(wrapped) * line_h) / 2
    out = [f'<rect width="{fmt(width)}" height="{fmt(height)}" style="{BACKDROP}"/>',
           _box(x, y, box_w, box_h, round(size / 2), 2, colors)]
    for i, line in enumerate(wrapped):
        if line:
            out.append(f'<text x="{fmt(width / 2)}" y="{fmt(top + (i + 0.5) * line_h)}" '
                       f'text-anchor="middle" dominant-baseline="central" '
                       f'style="font-size:{size}px;font-weight:bold;fill:{fg}">'
                       f'{escape(line, quote=False)}</text>')
    return "".join(out)
