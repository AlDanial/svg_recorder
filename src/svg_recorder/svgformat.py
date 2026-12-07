"""The SVG format svg_recorder writes, and reading it back.

Everything that appears or disappears during playback carries a timed class,
tN.  Each has one rule and keyframes of the same name, and every one lasts the
whole SVG:

    .t5{animation:t5 12.5s steps(1,end) infinite}
    @keyframes t5{0%{visibility:hidden}40%{visibility:visible}}

A play-once SVG writes `forwards` in place of `infinite`.  Each keyframe holds
its state until the next one.  Other names in an SVG are numbered too: fN and
gN for colours, pN for shared patches; b, i and u are the same in every SVG.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HOLD = 2.0  # seconds the last frame stays before a loop restarts

Change = tuple[float, bool]  # (seconds from the start, visible from then on)


def fmt(x: float) -> str:
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return s if s else "0"


class SvgError(ValueError):
    """An SVG that svg_recorder cannot read back."""


_NUM = r"\d+(?:\.\d+)?"
_RULE = re.compile(rf"\.(t\d+)\{{animation:\1 ({_NUM})s steps\(1,end\) (infinite|forwards)\}}"
                   rf"@keyframes \1\{{((?:{_NUM}%\{{visibility:(?:visible|hidden)\}})+)\}}")
_KEY = re.compile(rf"({_NUM})%\{{visibility:(visible|hidden)\}}")
_STYLE = re.compile(r"<style>(.*?)</style>", re.S)
_SVG_TAG = re.compile(r"<svg\b[^>]*>")


@dataclass
class Timing:
    """The timed classes of an SVG.  duration is None when nothing changes."""
    duration: float | None = None
    loop: bool = True
    classes: dict[str, list[Change]] = field(default_factory=dict)


def normalize(changes: list[Change]) -> list[Change]:
    """Changes in time order, without ones that leave the state as it was.

    Of two changes at the same time, the later one in the list wins.
    """
    by_time: dict[float, bool] = {}
    for t, visible in sorted(changes, key=lambda c: c[0]):
        by_time[round(t, 6)] = visible
    out: list[Change] = []
    for t, visible in by_time.items():
        if not out or out[-1][1] != visible:
            out.append((t, visible))
    return out


def timed_rule(name: str, changes: list[Change], duration: float, loop: bool) -> str:
    """CSS showing class `name` as `changes` say, hidden before the first one."""
    changes = normalize(changes)
    frames = "" if changes and changes[0][0] <= 0 else "0%{visibility:hidden}"
    for t, visible in changes:
        frames += f"{fmt(100.0 * t / duration)}%{{visibility:{'visible' if visible else 'hidden'}}}"
    if changes and not changes[-1][1] and changes[-1][0] < duration:
        # A play-once SVG ends on the 100% keyframe; left out, that would be
        # the element's own state, visible.
        frames += "100%{visibility:hidden}"
    end = "infinite" if loop else "forwards"
    return (f".{name}{{animation:{name} {fmt(duration)}s steps(1,end) {end}}}"
            f"@keyframes {name}{{{frames}}}")


def timing_css(timing: Timing) -> str:
    if timing.duration is None:
        return ""
    return "".join(timed_rule(name, changes, timing.duration, timing.loop)
                   for name, changes in timing.classes.items())


def split_timing(css: str) -> tuple[Timing, str]:
    """The timed rules of a style sheet, and the sheet without them."""
    timing = Timing()
    durations: set[float] = set()
    loops: set[bool] = set()

    def take(m: re.Match) -> str:
        duration = float(m.group(2))
        durations.add(duration)
        loops.add(m.group(3) == "infinite")
        timing.classes[m.group(1)] = normalize(
            [(float(p) * duration / 100.0, v == "visible") for p, v in _KEY.findall(m.group(4))])
        return ""

    rest = _RULE.sub(take, css)
    if "animation" in rest or "@keyframes" in rest or ".e{" in rest:
        raise SvgError("its animation is not in the form this svg_recorder writes; "
                       "if an older svg_recorder made it, render it again from its .cast file")
    if len(durations) > 1 or len(loops) > 1:
        raise SvgError("its timed classes disagree on the length of the animation")
    if durations:
        timing.duration, timing.loop = durations.pop(), loops.pop()
    return timing, rest


def _number_attr(tag: str, name: str) -> float:
    m = re.search(rf'\s{name}="([\d.]+)"', tag)
    if not m:
        raise SvgError(f"the <svg> element has no numeric {name}")
    return float(m.group(1))


def svg_element(svg: str) -> tuple[re.Match, float, float, int]:
    """The <svg> start tag, its width and height, and where its content ends."""
    tag = _SVG_TAG.search(svg)
    end = svg.rfind("</svg>")
    if not tag or end < 0:
        raise SvgError("no <svg> element found")
    width, height = _number_attr(tag.group(0), "width"), _number_attr(tag.group(0), "height")
    if not re.search(r'\sviewBox="[^"]*"', tag.group(0)):
        raise SvgError("the <svg> element has no viewBox")
    return tag, width, height, end


def svg_timing(svg: str) -> Timing:
    """The timing of an SVG written by svg_recorder."""
    m = _STYLE.search(svg)
    return split_timing(m.group(1))[0] if m else Timing()
