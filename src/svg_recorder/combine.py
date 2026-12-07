"""Join SVGs written by svg_recorder into one that plays them in turn.

Each input becomes one clip: its names are renumbered so that no two clips
share one, its timed classes move to the clip's turn and turn hidden when the
turn ends, and its content goes in a group that is visible only during its
turn.  The result is in the same format as any other svg_recorder SVG, so it
can be annotated or combined again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .svgformat import HOLD, Change, SvgError, Timing, fmt, split_timing, svg_element, timing_css

_STYLE = re.compile(r"<style>(.*?)</style>", re.S)
# Text content is escaped, so "<" and ">" only begin and end tags.
_TAG = re.compile(r"<[a-zA-Z/][^<>]*>")
_NAMED_ATTR = re.compile(r'(\s(?:class|id|href)=")([^"]*)(")')
_NAME = re.compile(r"\b([fgpt])(\d+)\b")
_TEXT_RULE = re.compile(r"text\{([^}]*)\}")
_COLOUR_RULE = re.compile(r"\.([fg]\d+)\{fill:([^;}]+)\}")
_SHARED_RULE = re.compile(r"\.[biu]\{[^}]*\}")
KINDS = "fgpt"


@dataclass
class Clip:
    """One SVG, read back to be combined with others."""
    width: float
    height: float
    text_style: str           # the text{} declarations other than fill
    fill: str | None          # the default text colour, if the text{} rule sets one
    shared_css: str           # the .b, .i and .u rules
    colours: dict[str, str]   # colour class -> colour
    timing: Timing
    body: str                 # everything drawn, after the style sheet
    counts: dict[str, int] = field(default_factory=dict)  # names used, per kind

    @property
    def length(self) -> float:
        """Seconds the clip plays for; one that never changes is held for HOLD."""
        return self.timing.duration if self.timing.duration is not None else HOLD


def _attr_names(body: str) -> list[str]:
    """Every fN, gN, pN and tN named in the class, id and href attributes of `body`."""
    return [f"{kind}{n}" for tag in _TAG.findall(body)
            for _, value, _ in _NAMED_ATTR.findall(tag) for kind, n in _NAME.findall(value)]


def read_clip(svg: str) -> Clip:
    """An SVG written by svg_recorder, ready to be combined."""
    tag, width, height, end = svg_element(svg)
    inner = svg[tag.end():end]
    style = _STYLE.search(inner)
    css = style.group(1) if style else ""
    body = inner[:style.start()] + inner[style.end():] if style else inner
    timing, rest = split_timing(css)

    text_style, fill = "", None
    m = _TEXT_RULE.search(rest)
    if m:
        declarations = [d for d in m.group(1).split(";") if d]
        fill = next((d[5:] for d in declarations if d.startswith("fill:")), None)
        text_style = ";".join(d for d in declarations if not d.startswith("fill:"))
        rest = rest[:m.start()] + rest[m.end():]
    shared_css = "".join(_SHARED_RULE.findall(rest))
    colours = dict(_COLOUR_RULE.findall(rest))
    leftover = _COLOUR_RULE.sub("", _SHARED_RULE.sub("", rest)).strip()
    if leftover:
        raise SvgError("its style sheet holds rules that svg_recorder does not write")

    counts = dict.fromkeys(KINDS, 0)
    for name in [*_attr_names(body), *colours, *timing.classes]:
        counts[name[0]] = max(counts[name[0]], int(name[1:]) + 1)
    return Clip(width, height, text_style, fill, shared_css, colours, timing, body, counts)


def combine(clips: list[Clip], loop: bool = True) -> str:
    """One SVG that plays `clips` in turn, as large as the largest of them.

    A clip smaller than the canvas sits at its top left; its own background
    fills the rest.  The last clip's final frame stays to the end.
    """
    if not clips:
        raise ValueError("nothing to combine")
    width = max(clip.width for clip in clips)
    height = max(clip.height for clip in clips)
    total = sum(clip.length for clip in clips)
    used = dict.fromkeys(KINDS, 0)
    colours: dict[str, str] = {}
    classes: dict[str, list[Change]] = {}
    groups: list[str] = []
    start = 0.0

    def new_name(kind: str) -> str:
        used[kind] += 1
        return f"{kind}{used[kind] - 1}"

    for i, clip in enumerate(clips):
        offset = dict(used)
        for kind in KINDS:
            used[kind] += clip.counts[kind]

        def rename(text: str) -> str:
            return _NAME.sub(lambda m: f"{m.group(1)}{int(m.group(2)) + offset[m.group(1)]}", text)

        def rename_tag(m: re.Match) -> str:
            return _NAMED_ATTR.sub(lambda a: a.group(1) + rename(a.group(2)) + a.group(3), m.group(0))

        stop = start + clip.length
        last = i == len(clips) - 1
        for name, colour in clip.colours.items():
            colours[rename(name)] = colour
        for name, changes in clip.timing.classes.items():
            moved = [(start + t, visible) for t, visible in changes]
            classes[rename(name)] = moved + ([] if last else [(stop, False)])

        turn = new_name("t")
        classes[turn] = [(start, True)] + ([] if last else [(stop, False)])
        names = [turn]
        if clip.fill:  # the clip's default text colour, inherited by its text
            names.append(new_name("f"))
            colours[names[-1]] = clip.fill
        groups.append(f'<g class="{" ".join(names)}">{_TAG.sub(rename_tag, clip.body)}</g>')
        start = stop

    first = clips[0]
    css = (f"text{{{first.text_style}}}" + first.shared_css
           + "".join(f".{name}{{fill:{colour}}}" for name, colour in colours.items())
           + timing_css(Timing(total, loop, classes)))
    w, h = fmt(width), fmt(height)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'xml:space="preserve"><style>{css}</style>{"".join(groups)}</svg>')
