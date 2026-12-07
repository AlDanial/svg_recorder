import pytest

from svg_recorder.svgformat import SvgError, Timing, normalize, split_timing, svg_timing, timed_rule, timing_css


def test_a_timed_rule_names_its_class_animation_and_keyframes_alike():
    assert timed_rule("t5", [(2.0, True)], 5.0, True) == (
        ".t5{animation:t5 5s steps(1,end) infinite}"
        "@keyframes t5{0%{visibility:hidden}40%{visibility:visible}}")
    assert timed_rule("t5", [(2.0, True)], 5.0, False).startswith(".t5{animation:t5 5s steps(1,end) forwards}")


def test_a_rule_that_starts_visible_or_ends_hidden_says_so():
    assert timed_rule("t1", [(0.0, True), (1.0, False)], 4.0, True).endswith(
        "@keyframes t1{0%{visibility:visible}25%{visibility:hidden}100%{visibility:hidden}}")
    assert timed_rule("t1", [(1.0, True), (4.0, False)], 4.0, False).endswith(
        "25%{visibility:visible}100%{visibility:hidden}}")


def test_normalize_sorts_and_drops_changes_that_change_nothing():
    assert normalize([(3.0, True), (1.0, True), (2.0, False), (2.0, True), (5.0, True)]) == [(1.0, True)]
    assert normalize([(0.0, False), (1.0, True), (1.0, False), (2.0, True)]) == [(0.0, False), (2.0, True)]


def test_split_timing_reads_back_what_timed_rule_writes():
    for loop in (True, False):
        timing = Timing(12.5, loop, {"t1": [(0.0, False), (2.5, True)],
                                     "t7": [(0.0, False), (5.0, True), (7.5, False)]})
        css = "text{fill:#fff}" + timing_css(timing) + ".f0{fill:#f00}"
        back, rest = split_timing(css)
        assert rest == "text{fill:#fff}.f0{fill:#f00}"
        assert (back.duration, back.loop) == (12.5, loop)
        assert back.classes == timing.classes


def test_svg_timing_of_an_svg_that_never_changes():
    assert svg_timing('<svg><style>text{fill:#fff}</style></svg>') == Timing()
    assert svg_timing('<svg><rect/></svg>') == Timing()


@pytest.mark.parametrize("css", [
    "[class^=t]{visibility:hidden;animation:s 1ms steps(1,start) forwards}@keyframes s{to{visibility:visible}}",
    ".t1{animation-delay:1.25s}",
    ".t1{animation:a1 5s steps(1,end) infinite}@keyframes a1{0%{visibility:hidden}20%{visibility:visible}}",
    ".e{fill:#000}",
])
def test_the_older_formats_are_refused_with_a_way_out(css):
    with pytest.raises(SvgError, match="render it again from its .cast file"):
        split_timing(css)


def test_timed_rules_of_different_lengths_are_refused():
    css = timed_rule("t1", [(1.0, True)], 5.0, True) + timed_rule("t2", [(1.0, True)], 6.0, True)
    with pytest.raises(SvgError, match="disagree"):
        split_timing(css)
