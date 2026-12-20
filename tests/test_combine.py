import re
from dataclasses import replace

import pytest

from svg_recorder.annotations import Note, Pause, annotate_svg
from svg_recorder.asciicast import Header
from svg_recorder.combine import combine, read_clip
from svg_recorder.palette import KITTY_DEFAULT
from svg_recorder.render import RenderOptions, render_events
from svg_recorder.svgformat import HOLD, SvgError, svg_timing
from svg_recorder.svgwriter import check_self_contained

OTHER = replace(KITTY_DEFAULT, fg="#123456", bg="#654321")


def clip_a(**opts):     # 20 x 3 cells (160 x 51 px); second frame at 2 s; 4 s long
    events = [(0.0, "o", b"aaa"), (2.0, "o", b"\r\nA2")]
    return render_events(Header(20, 3, 0, KITTY_DEFAULT), events, RenderOptions(**opts))


def clip_b(**opts):     # 30 x 4 cells (240 x 68 px), another palette; second frame at 1 s; 3 s long
    events = [(0.0, "o", b"\x1b[31mbbb"), (1.0, "o", b"\r\nB2")]
    return render_events(Header(30, 4, 0, OTHER), events, RenderOptions(**opts))


def shown(svg):
    """{name: [(seconds, visible), ...]} for every timed class."""
    return {name: [(round(t, 2), v) for t, v in changes]
            for name, changes in svg_timing(svg).classes.items()}


def group_of(svg, text, last=False):
    """The timed class of the innermost group that draws `text` (its last copy if `last`)."""
    at = (svg.rindex if last else svg.index)(f">{text}</text>")
    return re.findall(r'<g class="(t\d+)[^"]*">', svg[:at])[-1]


def turns(svg):
    """The classes of the top-level clip groups, in order."""
    body = svg[svg.index("</style>"):]
    depth, out = 0, []
    for m in re.finditer(r'<g\b([^>]*)>|</g>', body):
        if m.group(0) == "</g>":
            depth -= 1
            continue
        if depth == 0:
            out.append(re.search(r'class="([^"]*)"', m.group(1)).group(1))
        depth += 1
    return out


def test_read_clip_lengths():
    assert read_clip(clip_a()).length == 4.0
    assert read_clip(clip_a(loop=False)).length == 4.0          # play-once SVGs state their length too
    still = '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="17" viewBox="0 0 8 17"><rect/></svg>'
    assert read_clip(still).length == HOLD


def test_clips_play_in_turn_on_a_canvas_as_large_as_the_largest():
    out = combine([read_clip(clip_a()), read_clip(clip_b())])
    assert '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="68" viewBox="0 0 240 68"' in out
    assert svg_timing(out).duration == 7.0 and svg_timing(out).loop
    times = shown(out)
    first, second = (name.split()[0] for name in turns(out))
    assert times[first] == [(0.0, True), (4.0, False)]
    assert times[second] == [(0.0, False), (4.0, True)]
    assert times[group_of(out, "A2")] == [(0.0, False), (2.0, True), (4.0, False)]   # hidden after its turn
    assert times[group_of(out, "B2")] == [(0.0, False), (5.0, True)]                 # the last stays
    assert check_self_contained(out) == []


def test_play_once_output():
    out = combine([read_clip(clip_a()), read_clip(clip_b(loop=False))], loop=False)
    assert svg_timing(out).duration == 7.0 and not svg_timing(out).loop
    assert "forwards" in out and "infinite" not in out
    assert shown(out)[group_of(out, "A2")] == [(0.0, False), (2.0, True), (4.0, False)]


def test_each_clip_keeps_its_own_colours_and_background():
    out = combine([read_clip(clip_a()), read_clip(clip_b())])
    assert re.search(r"text\{[^}]*\}", out).group(0).count("fill") == 0   # no global text colour
    first, second = turns(out)
    for names, palette in ((first, KITTY_DEFAULT), (second, OTHER)):
        colour = names.split()[1]
        assert f".{colour}{{fill:{palette.fg}}}" in out
    assert f'<rect width="100%" height="100%" fill="{KITTY_DEFAULT.bg}"/>' in out
    assert f'<rect width="100%" height="100%" fill="{OTHER.bg}"/>' in out


def test_no_name_is_shared_between_clips():
    events = [(0.0, "o", b"xy"), (1.0, "o", b"\x1b[Hab"), (2.0, "o", b"\x1b[Hxy"), (3.0, "o", b"\x1b[Hab")]
    repeats = render_events(Header(10, 2, 0, KITTY_DEFAULT), events, RenderOptions())
    assert "<use " in repeats                                   # repeated patches are shared by <use>
    out = combine([read_clip(repeats), read_clip(repeats)])
    body = out[out.index("</style>"):]
    second = body.index(f'<g class="{turns(out)[1]}">')
    names = [set(re.findall(r'\b[fgpt]\d+\b', " ".join(re.findall(r'(?:class|id|href)="([^"]*)"', part))))
             for part in (body[:second], body[second:])]
    assert names[0] and names[1] and not names[0] & names[1]
    ids = re.findall(r'id="(p\d+)"', out)
    assert len(ids) == len(set(ids)) and set(re.findall(r'href="#(p\d+)"', out)) <= set(ids)
    for name in re.findall(r'class="([^"]*)"', out):
        for token in name.split():
            assert token in "biu" or f".{token}{{" in out, token   # every class is defined


def test_text_that_looks_like_a_name_is_left_alone():
    events = [(0.0, "o", b'class="t1" id="p0" f0'), (1.0, "o", b"!")]
    clip = render_events(Header(40, 2, 0, KITTY_DEFAULT), events, RenderOptions())
    out = combine([read_clip(clip_a()), read_clip(clip)])
    assert '>class="t1" id="p0" f0</text>' in out


def test_a_combined_svg_can_be_annotated_and_combined_again():
    out = combine([read_clip(clip_a()), read_clip(clip_b())])
    noted = annotate_svg(out, [Note(1.0, "hello"), Pause(4.0, 1.0, ("Part two",))])
    assert svg_timing(noted).duration == 8.0
    times = shown(noted)
    assert times[group_of(noted, "Part two")] == [(0.0, False), (4.0, True), (5.0, False)]
    assert times[group_of(noted, "B2")] == [(0.0, False), (6.0, True)]       # moved by the pause
    again = combine([read_clip(noted), read_clip(clip_a(loop=False))])
    assert svg_timing(again).duration == 12.0
    times = shown(again)
    assert times[group_of(again, "B2")] == [(0.0, False), (6.0, True), (8.0, False)]
    assert times[group_of(again, "hello")] == [(0.0, False), (1.0, True), (8.0, False)]
    assert times[group_of(again, "A2")] == [(0.0, False), (2.0, True), (4.0, False)]
    assert times[group_of(again, "A2", last=True)] == [(0.0, False), (10.0, True)]
    assert len(turns(again)) == 2


def test_an_annotated_clip_keeps_its_box_when_combined():
    noted = annotate_svg(clip_a(), [Note(1.0, "hello")])                     # 160 x 116 px, 4 s
    out = combine([read_clip(noted), read_clip(clip_a())])
    assert 'height="116"' in out[:out.index(">")]
    [box] = re.findall(r'<rect [^>]*rx="8"[^>]*/>', noted)
    assert re.findall(r'<rect [^>]*rx="8"[^>]*/>', out) == [box]
    assert shown(out)[group_of(out, "hello")] == [(0.0, False), (1.0, True), (4.0, False)]


def test_svgs_it_cannot_read_are_refused():
    with pytest.raises(SvgError, match="render it again"):
        read_clip(clip_a().replace(".t1{animation:t1 4s", ".t1{animation:a1 4s"))
    with pytest.raises(SvgError, match="does not write"):
        read_clip(clip_a().replace("<style>", "<style>.zz{fill:red}"))
    with pytest.raises(SvgError):
        read_clip("<svg><rect/></svg>")
