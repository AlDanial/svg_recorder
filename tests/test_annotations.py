import re

import pytest

from svg_recorder.annotations import (AnnotationError, Note, Pause, SvgError, annotate_svg,
                                      load_annotations, loop_duration, parse_annotations, parse_time)
from svg_recorder.asciicast import Header
from svg_recorder.palette import KITTY_DEFAULT
from svg_recorder.render import RenderOptions, render_events
from svg_recorder.svgwriter import check_self_contained

HEADER = Header(20, 3, 0, KITTY_DEFAULT)                      # 160 x 51 px
EVENTS = [(0.0, "o", b"hello"), (8.0, "o", b"\r\nbye")]       # loops every 10 s


def svg(**opts):
    return render_events(HEADER, EVENTS, RenderOptions(**opts))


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


def test_footer_row_is_added_below_the_svg():
    out = annotate_svg(svg(), [Note(1.1, "Hello")])
    assert 'width="160" height="68" viewBox="0 0 160 68"' in out      # 51 + one 17 px row
    assert '<rect x="0" y="51" width="160" height="17" style="fill:#303030"/>' in out
    assert '<text x="0" y="64" textLength="40" style="fill:#f0f0f0">Hello</text>' in out
    assert out.endswith("</svg>") and out.count("<svg") == 1 and out.count("</style>") == 1
    assert check_self_contained(out) == []


def test_notes_appear_at_their_times_in_a_looping_svg():
    src = svg()
    assert loop_duration(src) == 10.0
    out = annotate_svg(src, [Note(1.1, "Hello"), Note(5.5, "welcome")])
    assert ".n1{animation:n1 10s steps(1,end) infinite}@keyframes n1{0%{visibility:hidden}11%{visibility:visible}}" in out
    assert "@keyframes n2{0%{visibility:hidden}55%{visibility:visible}}" in out
    # Each note repaints the footer, so the later one covers the earlier one.
    first, second = out.index('<g class="n1">'), out.index('<g class="n2">')
    assert first < second
    assert out[first:second].count("<rect") == 1 and ">Hello</text>" in out[first:second]
    # Before the first note the footer is the bare background.
    assert out.index('y="51" width="160" height="17"') < first


def test_notes_use_delays_in_a_play_once_svg():
    src = svg(loop=False)
    assert loop_duration(src) is None
    out = annotate_svg(src, [Note(1.5, "Hello"), Note(25.0, "after the end is fine here")])
    assert ".n1{visibility:hidden;animation:n1 1ms steps(1,start) 1.5s forwards}@keyframes n1{to{visibility:visible}}" in out
    assert "steps(1,start) 25s forwards" in out


def test_a_note_at_time_zero_is_visible_from_the_start():
    out = annotate_svg(svg(), [Note(0.0, "intro")])
    assert ">intro</text>" in out and "n1" not in out


def test_a_note_without_text_blanks_the_footer():
    out = annotate_svg(svg(), [Note(1.0, "Hello"), Note(2.0, "")])
    assert re.search(r'<g class="n2"><rect [^>]*/></g></svg>$', out)


def test_notes_past_the_end_of_the_loop_are_left_out():
    out = annotate_svg(svg(), [Note(1.0, "seen"), Note(10.0, "never"), Note(12.0, "nor this")])
    assert "seen" in out and "never" not in out and "nor this" not in out


def test_long_notes_wrap_onto_more_footer_rows():
    out = annotate_svg(svg(), [Note(1.0, "short"), Note(2.0, "this note is much wider than twenty columns")])
    assert 'height="102"' in out                                       # 51 + three rows
    assert 'y="51" width="160" height="51"' in out
    lines = re.findall(r'<text x="0" y="(\d+)" textLength="(\d+)" style[^>]*>([^<]*)</text>', out)
    assert lines == [("64", "40", "short"), ("64", "136", "this note is much"),
                     ("81", "136", "wider than twenty"), ("98", "56", "columns")]


def test_text_and_colors_are_escaped():
    out = annotate_svg(svg(), [Note(1.0, "a <b> & `c`")], colors=('red"x', "#fff"))
    assert ">a &lt;b&gt; &amp; `c`</text>" in out
    assert 'style="fill:red&quot;x"' in out


def test_annotating_twice_stacks_a_second_footer():
    once = annotate_svg(svg(footer=True), [Note(1.0, "first")])            # key footer already there: 68 px
    assert 'height="85"' in once
    twice = annotate_svg(once, [Note(2.0, "second"), Note(3.0, "third")])
    assert 'height="102" viewBox="0 0 160 102"' in twice
    assert twice.count(".n1{") == 1 and ".n2{" in twice and ".n3{" in twice
    assert '<g class="n1"><rect x="0" y="68"' in twice and '<g class="n2"><rect x="0" y="85"' in twice
    assert twice.count("</style>") == 1


def test_an_svg_without_a_style_element_gets_one():
    plain = '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="17" viewBox="0 0 80 17"><rect/></svg>'
    out = annotate_svg(plain, [Note(1.0, "x")])
    assert out.startswith('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="34" viewBox="0 0 80 34"><style>.n1{')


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

def keyframe_times(out, name):
    """The times in seconds at which animation `name` changes visibility in a looping SVG."""
    duration = float(re.search(rf"animation:{name} ([\d.]+)s", out).group(1))
    body = re.search(rf"@keyframes {name}\{{(.*?)\}}\}}", out).group(1)
    return [(round(float(p) * duration / 100, 2), v)
            for p, v in re.findall(r"([\d.]+)%\{visibility:(\w+)", body)]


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
    assert keyframe_times(src, "a1") == [(0.0, "hidden"), (8.0, "visible")]
    out = annotate_svg(src, [Pause(5.0, 2.0)])
    assert keyframe_times(out, "a1") == [(0.0, "hidden"), (10.0, "visible")]
    assert loop_duration(out) == 12.0
    assert 'height="51"' in out and out.count("<g") == src.count("<g")   # no notes: no footer, nothing drawn


def test_a_frame_at_the_sleep_time_is_the_one_held():
    out = annotate_svg(svg(), [Pause(8.0, 2.0)])
    assert keyframe_times(out, "a1") == [(0.0, "hidden"), (8.0, "visible")]
    assert loop_duration(out) == 12.0


def test_a_sleep_moves_later_frames_in_a_play_once_svg():
    src = svg(loop=False)
    assert ".t1{animation-delay:8s}" in src
    assert ".t1{animation-delay:10.5s}" in annotate_svg(src, [Pause(1.0, 0.5), Pause(5.0, 2.0)])
    assert ".t1{animation-delay:8s}" in annotate_svg(src, [Pause(8.0, 2.0)])


def test_sleeps_only_rewrite_the_style_sheet():
    events = [(0.0, "o", b"50%{ animation-delay:5s"), (8.0, "o", b"!")]
    wide = Header(40, 3, 0, KITTY_DEFAULT)
    out = annotate_svg(render_events(wide, events, RenderOptions(loop=False)), [Pause(1.0, 2.0)])
    assert ">50%{ animation-delay:5s</text>" in out and ".t1{animation-delay:10s}" in out


def test_notes_after_a_pause_move_later_and_same_time_entries_keep_file_order():
    entries = parse_annotations("0:05 before\n0:05 [sleep 2]\n0:05 after\n0:06 later\n")
    out = annotate_svg(svg(), entries)
    assert keyframe_times(out, "n1") == [(0.0, "hidden"), (5.0, "visible")]
    assert keyframe_times(out, "n2") == [(0.0, "hidden"), (7.0, "visible")]
    assert keyframe_times(out, "n3") == [(0.0, "hidden"), (8.0, "visible")]


def test_a_modal_shows_for_its_pause_in_a_looping_svg():
    out = annotate_svg(svg(), [Pause(4.0, 2.0, ("The Title",))])
    assert loop_duration(out) == 12.0
    assert keyframe_times(out, "m1") == [(0.0, "hidden"), (4.0, "visible"), (6.0, "hidden")]
    assert keyframe_times(out, "a1") == [(0.0, "hidden"), (10.0, "visible")]
    group = re.search(r'<g class="m1">(.*?)</g>', out).group(1)
    assert group.startswith('<rect width="160" height="51" style="fill:#000;fill-opacity:0.45"/>')
    assert 'rx="' in group and "stroke:#f0f0f0" in group and "fill:#303030" in group
    assert ">The Title</text>" in group and 'text-anchor="middle"' in group
    assert 'height="51"' in out                               # drawn over the SVG, not below it
    assert check_self_contained(out) == []


def test_a_modal_at_the_start_is_visible_at_once():
    out = annotate_svg(svg(), [Pause(0.0, 1.5, ("hi",))])
    assert keyframe_times(out, "m1") == [(0.0, "visible"), (1.5, "hidden")]


def test_a_modal_in_a_play_once_svg_shows_then_hides():
    out = annotate_svg(svg(loop=False), [Pause(4.0, 2.0, ("hi",))])
    assert (".m1{visibility:hidden;animation:m1 1ms steps(1,start) 4s forwards,"
            "m1h 1ms steps(1,start) 6s forwards}") in out
    assert "@keyframes m1{to{visibility:visible}}@keyframes m1h{to{visibility:hidden}}" in out
    assert ".t1{animation-delay:10s}" in out


def test_pauses_past_the_end_of_the_loop_are_left_out():
    src = svg()
    assert annotate_svg(src, [Pause(10.0, 2.0), Pause(11.0, 1.0, ("x",))]) == src


def test_annotating_an_annotated_svg_moves_its_notes_and_modals_too():
    once = annotate_svg(svg(), [Note(1.0, "note"), Pause(2.0, 2.0, ("modal",))])   # loop: 12 s
    twice = annotate_svg(once, [Pause(0.5, 1.0)])                                   # loop: 13 s
    assert loop_duration(twice) == 13.0
    assert keyframe_times(twice, "n1") == [(0.0, "hidden"), (2.0, "visible")]
    assert keyframe_times(twice, "m2") == [(0.0, "hidden"), (3.0, "visible"), (5.0, "hidden")]
    assert keyframe_times(twice, "a1") == [(0.0, "hidden"), (11.0, "visible")]
    once = annotate_svg(svg(loop=False), [Note(1.0, "note"), Pause(2.0, 2.0, ("modal",))])
    twice = annotate_svg(once, [Pause(0.5, 1.0)])
    assert "steps(1,start) 2s forwards}" in twice                                   # the note
    assert "m2 1ms steps(1,start) 3s forwards,m2h 1ms steps(1,start) 5s forwards" in twice


def _boxes(markup):
    return [tuple(float(v) for v in m) for m in
            re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx', markup)]


def test_a_modal_is_centered_and_about_a_fifth_of_the_area():
    from svg_recorder.annotations import modal_markup
    markup = modal_markup(("Hi",), 800, 476, ("#303030", "#f0f0f0"))
    [(x, y, w, h)] = _boxes(markup)
    assert (w, h) == (160, pytest.approx(95.2))               # 20% of each side
    assert x + w / 2 == 400 and y + h / 2 == pytest.approx(238)
    assert "font-size:29px;font-weight:bold" in markup


def test_a_modal_grows_with_its_text_and_wraps_to_fit():
    from svg_recorder.annotations import modal_markup
    markup = modal_markup(("this is line 1", "this is line 2"), 800, 476, ("#303030", "#f0f0f0"))
    [(x, y, w, h)] = _boxes(markup)
    assert w > 160 and re.findall(r">([^<]+)</text>", markup) == ["this is line 1", "this is line 2"]
    long = modal_markup(("word " * 80,), 800, 476, ("#303030", "#f0f0f0"))
    [(x, y, w, h)] = _boxes(long)
    assert w <= 0.95 * 800 and h <= 0.9 * 476 and long.count("<text") > 2
    wide = modal_markup(("日本語",), 800, 476, ("#303030", "#f0f0f0"))
    narrow = modal_markup(("abc",), 800, 476, ("#303030", "#f0f0f0"))
    assert _boxes(wide)[0][2] >= _boxes(narrow)[0][2]         # wide characters count twice
