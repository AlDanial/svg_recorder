import re
from dataclasses import replace

import pytest

from svg_recorder.annotations import (AnnotationError, Note, Pause, SvgError, annotate_svg,
                                      load_annotations, parse_annotations, parse_time)
from svg_recorder.asciicast import Header
from svg_recorder.boxes import band_height
from svg_recorder.palette import KITTY_DEFAULT
from svg_recorder.render import RenderOptions, render_events
from svg_recorder.svgwriter import check_self_contained
from svg_recorder.svgformat import svg_timing

HEADER = Header(20, 3, 0, KITTY_DEFAULT)                      # 160 x 51 px
EVENTS = [(0.0, "o", b"hello"), (8.0, "o", b"\r\nbye")]       # loops every 10 s


def svg(**opts):
    return render_events(HEADER, EVENTS, RenderOptions(**opts))


def length(out):
    """(seconds, loops) of an SVG."""
    timing = svg_timing(out)
    return timing.duration, timing.loop


def group_of(out, text):
    """The timed class of the group that draws `text`."""
    return re.findall(r'<g class="(t\d+)">', out[:out.index(f">{text}</text>")])[-1]


def shown(out, name):
    """When class `name` turns visible (True) or hidden (False), in seconds."""
    return [(round(t, 2), v) for t, v in svg_timing(out).classes[name]]


def test_parse_time_accepts_minutes_seconds_and_fractions():
    assert parse_time("0:00") == 0.0
    assert parse_time("1:03") == 63.0
    assert parse_time("2:59.5") == 179.5
    assert parse_time("0:01.1") == pytest.approx(1.1)
    assert parse_time("0.00") == 0.0                          # plain seconds
    assert parse_time("12.5") == 12.5
    for bad in ("", "abc", "1:", ":5", "1:2:3", "-1", "1:x", "Hello"):
        assert parse_time(bad) is None, bad


def test_parse_annotations_reads_time_then_text():
    notes = parse_annotations("0:01.1  Hello\n0:05.5\twelcome to this  recording\n\n# comment\n0:09\n")
    assert notes == [(pytest.approx(1.1), "Hello"), (5.5, "welcome to this  recording"), (9.0, "")]


def test_parse_annotations_sorts_by_time():
    assert parse_annotations("0:05 b\n0:01 a\n0:05 c\n") == [(1.0, "a"), (5.0, "b"), (5.0, "c")]


def test_parse_annotations_reports_the_bad_line():
    with pytest.raises(AnnotationError) as info:
        parse_annotations("0:01 fine\nHello there\n")
    assert info.value.line_no == 2 and "line 2" in str(info.value) and "'Hello'" in str(info.value)


def test_load_annotations(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("0:02 héllo\n", encoding="utf-8")
    assert load_annotations(p) == [(2.0, "héllo")]


def box_of(out, text):
    """(y, height) of the box around the note that draws `text`, and the y of the text."""
    group = re.findall(r'<rect x="14"[^>]*rx="8"[^>]*/>(?:<text[^>]*>[^<]*</text>)+', out)
    [group] = [g for g in group if f">{text}</text>" in g]
    y, height = re.search(r' y="([\d.]+)" width="[\d.]+" height="([\d.]+)"', group).groups()
    return float(y), float(height), float(re.search(r'<text [^>]*y="([\d.]+)"', group).group(1))


def test_a_note_sits_in_a_box_midway_down_a_band_below_the_svg():
    out = annotate_svg(svg(), [Note(1.1, "Hello")])
    assert 'width="160" height="116" viewBox="0 0 160 116"' in out           # 51 + 65
    assert '<rect x="0" y="51" width="160" height="65" style="fill:#fff;fill-opacity:0.1"/>' in out
    assert ('<rect x="14" y="65" width="132" height="37" rx="8" '
            'style="fill:#1d2b3e;stroke:#5b8fc9;stroke-width:1.5"/>') in out  # 14 px above, 14 below
    assert ('<text x="80" y="83.5" text-anchor="middle" dominant-baseline="central" '
            'style="font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;'
            'font-size:15px;fill:#e8f0fa">Hello</text>') in out
    assert out.endswith("</svg>") and out.count("<svg") == 1 and out.count("</style>") == 1
    assert check_self_contained(out) == []


def test_the_band_follows_the_terminal_background():
    light = replace(KITTY_DEFAULT, fg="#111111", bg="#f6f8fa")
    src = render_events(Header(20, 3, 0, light), EVENTS, RenderOptions())
    assert 'height="65" style="fill:#000;fill-opacity:0.12"/>' in annotate_svg(src, [Note(1.0, "x")])


def test_a_note_shows_only_until_the_next_one():
    src = svg()
    assert length(src) == (10.0, True)
    out = annotate_svg(src, [Note(1.1, "Hello"), Note(5.5, "welcome")])
    hello, welcome = group_of(out, "Hello"), group_of(out, "welcome")
    assert (hello, welcome) == ("t2", "t3")                    # numbered after the frame's t1
    assert (".t2{animation:t2 10s steps(1,end) infinite}@keyframes t2{0%{visibility:hidden}"
            "11%{visibility:visible}55%{visibility:hidden}100%{visibility:hidden}}") in out
    assert shown(out, hello) == [(0.0, False), (1.1, True), (5.5, False)]
    assert shown(out, welcome) == [(0.0, False), (5.5, True)]


def test_a_blank_note_hides_the_box():
    out = annotate_svg(svg(), [Note(1.0, "Hello"), Note(2.0, "")])
    assert shown(out, group_of(out, "Hello")) == [(0.0, False), (1.0, True), (2.0, False)]
    assert out.count('rx="8"') == 1


def test_only_blank_notes_add_no_band():
    src = svg()
    assert annotate_svg(src, [Note(1.0, "")]) == src


def test_of_two_notes_at_one_time_the_later_wins():
    out = annotate_svg(svg(), [Note(1.0, "first"), Note(1.0, "second")])
    assert ">first</text>" not in out
    assert shown(out, group_of(out, "second")) == [(0.0, False), (1.0, True)]


def test_a_note_never_shown_adds_no_band():
    src = svg()
    assert annotate_svg(src, [Note(1.0, "replaced at once"), Note(1.0, "")]) == src


def test_a_note_never_shown_does_not_size_the_box():
    out = annotate_svg(svg(), [Note(1.0, "a long note that would take several lines"), Note(1.0, "x")])
    assert 'height="116"' in out and ">a long" not in out


def test_a_modal_in_a_later_pass_covers_only_the_terminal():
    once = annotate_svg(svg(), [Note(1.0, "note")])                       # band from 51 to 116 px
    twice = annotate_svg(once, [Pause(2.0, 1.0, ("Title",))])
    assert '<rect width="160" height="51" style="fill:#000;fill-opacity:0.45"/>' in twice
    [(y, h)] = [(float(y), float(h)) for y, h in
                re.findall(r'<rect x="[\d.]+" y="([\d.]+)" width="[\d.]+" height="([\d.]+)" rx="(?!8")', twice)]
    assert y + h / 2 == pytest.approx(25.5)                               # centered on the terminal


def test_a_pause_where_one_note_replaces_another_keeps_one_showing():
    once = annotate_svg(svg(), [Note(1.0, "one"), Note(5.5, "two")])
    for at in (5.4, 5.5):
        twice = annotate_svg(once, [Pause(at, 1.0)])
        one, two = shown(twice, group_of(twice, "one")), shown(twice, group_of(twice, "two"))
        assert one[-1][1] is False and two[-1] == (one[-1][0], True), at


def test_notes_in_a_play_once_svg_and_past_its_end():
    src = svg(loop=False)
    assert length(src) == (10.0, False)
    out = annotate_svg(src, [Note(1.5, "Hello"), Note(25.0, "after the end")])
    assert length(out) == (27.0, False)                        # grows to show it, then holds 2 s
    assert shown(out, group_of(out, "Hello")) == [(0.0, False), (1.5, True), (25.0, False)]
    assert shown(out, group_of(out, "after the")) == [(0.0, False), (25.0, True)]    # wraps: "after the" "end"
    assert shown(out, "t1") == [(0.0, False), (8.0, True)]     # the frame keeps its time
    assert "forwards" in out and "infinite" not in out


def test_a_note_at_time_zero_is_visible_from_the_start():
    out = annotate_svg(svg(), [Note(0.0, "intro")])
    assert ">intro</text>" in out and '<g class="t2"' not in out


def test_notes_past_the_end_of_the_loop_are_left_out():
    out = annotate_svg(svg(), [Note(1.0, "seen"), Note(10.0, "never"), Note(12.0, "nor this")])
    assert "seen" in out and "never" not in out and "nor this" not in out


def test_the_box_keeps_the_height_of_the_longest_note():
    out = annotate_svg(svg(), [Note(1.0, "short"), Note(2.0, "this note is much wider than twenty columns")])
    lines = re.findall(r'<text x="80" y="[\d.]+" text-anchor[^>]*>([^<]*)</text>', out)
    assert lines == ["short", "this note", "is much", "wider than", "twenty", "columns"]
    assert f'height="{51 + band_height(5)}"' in out            # five lines in the longest
    y, height, text_y = box_of(out, "short")
    assert box_of(out, "columns")[:2] == (y, height) == (65, band_height(5) - 28)
    assert text_y == y + height / 2                            # a shorter note is centered


def test_a_very_narrow_svg_still_gets_a_valid_box():
    narrow = '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="17" viewBox="0 0 20 17"></svg>'
    out = annotate_svg(narrow, [Note(1.0, "hi")])
    assert ">h</text>" in out and ">i</text>" in out
    assert not re.search(r'="-', out)


def test_colors_given_replace_the_slate():
    out = annotate_svg(svg(), [Note(1.0, "Hello"), Pause(2.0, 1.0, ("Title",))], colors=("navy", "#fff"))
    assert 'rx="8" style="fill:navy;stroke:#fff;stroke-opacity:0.5;stroke-width:1.5"/>' in out
    assert 'font-size:15px;fill:#fff">Hello</text>' in out
    assert out.count("fill:navy;stroke:#fff") == 2             # the modal too
    assert "#1d2b3e" not in out and "#e8f0fa" not in out


def test_text_and_colors_are_escaped():
    out = annotate_svg(svg(), [Note(1.0, "a <b> & `c`")], colors=('red"x', "#fff"))
    assert ">a &lt;b&gt; &amp; `c`</text>" in out
    assert 'style="fill:red&quot;x;stroke:#fff;' in out


def test_annotating_twice_stacks_a_second_band():
    once = annotate_svg(svg(footer=True), [Note(1.0, "first")])            # key footer already there: 68 px
    assert 'height="133"' in once
    twice = annotate_svg(once, [Note(2.0, "second"), Note(3.0, "third")])
    assert 'height="198" viewBox="0 0 160 198"' in twice
    first, second, third = (group_of(twice, text) for text in ("first", "second", "third"))
    assert len({first, second, third}) == 3
    assert f'<g class="{first}"><rect x="14" y="82"' in twice and f'<g class="{second}"><rect x="14" y="147"' in twice
    assert twice.count("</style>") == 1


def test_an_svg_without_a_style_element_gets_one():
    plain = '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="17" viewBox="0 0 80 17"><rect/></svg>'
    out = annotate_svg(plain, [Note(1.0, "x")])
    assert out.startswith('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="82" viewBox="0 0 80 82"><style>.t1{')


def test_text_that_is_not_a_sized_svg_is_rejected():
    for bad in ("hello", "<svg><rect/></svg>", '<svg width="100%" height="5" viewBox="0 0 1 1"></svg>',
                '<svg width="10" height="5"></svg>'):
        with pytest.raises(SvgError):
            annotate_svg(bad, [Note(1.0, "x")])


def test_parse_annotations_ignores_indentation_blank_lines_and_comments():
    text = ("# a comment\n"
            "   0:01 indented with spaces\n"
            "\n"
            "   \t \n"
            "\t0:02\tindented with a tab\n"
            "   # an indented comment\n"
            "\t#0:03 commented out\n"
            "0:04 a # inside the text is kept\n")
    assert parse_annotations(text) == [(1.0, "indented with spaces"), (2.0, "indented with a tab"),
                                       (4.0, "a # inside the text is kept")]


# ----- pauses: [sleep S] and [modal(S): text] -----------------------------------

def test_parse_sleep_and_modal_entries():
    text = ("2:35 [sleep 3.1]\n"
            "1:17 [modal(2.5):  The Title]\n"
            "0:01 [Sleep .5]\n"
            "0:02 [sleeping] is just a note\n"
            "0:03 [modal( 1 ): line 1\\nline 2 ]\n"
            "0:04 [modal(2): see [docs]]\n")
    assert parse_annotations(text) == [
        Pause(1.0, 0.5), Note(2.0, "[sleeping] is just a note"),
        Pause(3.0, 1.0, ("line 1", "line 2")), Pause(4.0, 2.0, ("see [docs]",)),
        Pause(77.0, 2.5, ("The Title",)), Pause(155.0, 3.1)]


@pytest.mark.parametrize("entry, message", [
    ("[sleep]", "[sleep SECONDS]"), ("[sleep x]", "[sleep SECONDS]"), ("[sleep 2] extra", "[sleep SECONDS]"),
    ("[sleep 0]", "greater than 0"), ("[modal 2: x]", "[modal(SECONDS): TEXT]"),
    ("[modal(2)]", "[modal(SECONDS): TEXT]"), ("[modal(2):  ]", "needs text"),
    ("[modal(2): \\n ]", "needs text"), ("[modal(0): x]", "greater than 0"),
])
def test_parse_rejects_malformed_pauses(entry, message):
    with pytest.raises(AnnotationError) as info:
        parse_annotations(f"0:01 fine\n0:02 {entry}\n")
    assert info.value.line_no == 2 and message in str(info.value)


def test_a_sleep_moves_later_frames_and_stretches_the_loop():
    src = svg()                                               # 10 s loop, second frame at 8 s
    assert shown(src, "t1") == [(0.0, False), (8.0, True)]
    out = annotate_svg(src, [Pause(5.0, 2.0)])
    assert shown(out, "t1") == [(0.0, False), (10.0, True)]
    assert length(out) == (12.0, True)
    assert 'height="51"' in out and out.count("<g") == src.count("<g")   # no notes: no band, nothing drawn


def test_a_frame_at_the_sleep_time_is_the_one_held():
    out = annotate_svg(svg(), [Pause(8.0, 2.0)])
    assert shown(out, "t1") == [(0.0, False), (8.0, True)]
    assert length(out) == (12.0, True)


def test_a_sleep_moves_later_frames_in_a_play_once_svg():
    src = svg(loop=False)
    out = annotate_svg(src, [Pause(1.0, 0.5), Pause(5.0, 2.0)])
    assert shown(out, "t1") == [(0.0, False), (10.5, True)] and length(out) == (12.5, False)
    assert shown(annotate_svg(src, [Pause(8.0, 2.0)]), "t1") == [(0.0, False), (8.0, True)]


def test_sleeps_only_rewrite_the_style_sheet():
    events = [(0.0, "o", b".t1{animation:t1 9s} 50%{"), (8.0, "o", b"!")]
    wide = Header(40, 3, 0, KITTY_DEFAULT)
    out = annotate_svg(render_events(wide, events, RenderOptions()), [Pause(1.0, 2.0)])
    assert ">.t1{animation:t1 9s} 50%{</text>" in out and shown(out, "t1") == [(0.0, False), (10.0, True)]


def test_notes_after_a_pause_move_later_and_same_time_entries_keep_file_order():
    entries = parse_annotations("0:05 before\n0:05 [sleep 2]\n0:05 after\n0:06 later\n")
    out = annotate_svg(svg(), entries)
    assert shown(out, group_of(out, "before")) == [(0.0, False), (5.0, True), (7.0, False)]
    assert shown(out, group_of(out, "after")) == [(0.0, False), (7.0, True), (8.0, False)]
    assert shown(out, group_of(out, "later")) == [(0.0, False), (8.0, True)]


def test_a_modal_shows_for_its_pause_in_a_looping_svg():
    out = annotate_svg(svg(), [Pause(4.0, 2.0, ("The Title",))])
    assert length(out) == (12.0, True)
    modal = group_of(out, "The Title")
    assert shown(out, modal) == [(0.0, False), (4.0, True), (6.0, False)]
    assert shown(out, "t1") == [(0.0, False), (10.0, True)]
    group = re.search(rf'<g class="{modal}">(.*?)</g>', out).group(1)
    assert group.startswith('<rect width="160" height="51" style="fill:#000;fill-opacity:0.45"/>')
    assert 'rx="' in group and "stroke:#5b8fc9" in group and "fill:#1d2b3e" in group
    assert ">The Title</text>" in group and 'text-anchor="middle"' in group
    assert 'height="51"' in out                               # drawn over the SVG, not below it
    assert check_self_contained(out) == []


def test_a_modal_at_the_start_is_visible_at_once():
    out = annotate_svg(svg(), [Pause(0.0, 1.5, ("hi",))])
    assert shown(out, group_of(out, "hi")) == [(0.0, True), (1.5, False)]


def test_a_modal_in_a_play_once_svg_shows_then_hides():
    out = annotate_svg(svg(loop=False), [Pause(4.0, 2.0, ("hi",))])
    assert length(out) == (12.0, False)
    # It ends hidden, so its last keyframe says so; otherwise a play-once SVG
    # would end on the element's own state, which is visible.
    assert ".t2{animation:t2 12s steps(1,end) forwards}@keyframes t2{0%{visibility:hidden}" \
           "33.333%{visibility:visible}50%{visibility:hidden}100%{visibility:hidden}}" in out
    assert shown(out, "t1") == [(0.0, False), (10.0, True)]


def test_pauses_past_the_end_of_the_loop_are_left_out():
    src = svg()
    assert annotate_svg(src, [Pause(10.0, 2.0), Pause(11.0, 1.0, ("x",))]) == src


def test_annotating_an_annotated_svg_moves_its_notes_and_modals_too():
    once = annotate_svg(svg(), [Note(1.0, "note"), Pause(2.0, 2.0, ("modal",))])   # loop: 12 s
    for loop in (True, False):
        once = annotate_svg(svg(loop=loop), [Note(1.0, "note"), Pause(2.0, 2.0, ("modal",))])
        twice = annotate_svg(once, [Pause(0.5, 1.0)])
        assert length(once) == (12.0, loop) and length(twice) == (13.0, loop)
        assert shown(twice, group_of(twice, "note")) == [(0.0, False), (2.0, True)]
        assert shown(twice, group_of(twice, "modal")) == [(0.0, False), (3.0, True), (5.0, False)]
        assert shown(twice, "t1") == [(0.0, False), (11.0, True)]
