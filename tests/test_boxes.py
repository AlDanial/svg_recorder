import re

import pytest

from svg_recorder.boxes import (SLATE, band_height, band_style, cells, custom_colors, modal_markup,
                                note_width, wrap_note, wrap_text)


def test_colors():
    assert SLATE == ("#1d2b3e", "#e8f0fa", "#5b8fc9", 1.0)
    assert custom_colors("navy", "#fff") == ("navy", "#fff", "#fff", 0.5)


# ----- wrapping -----------------------------------------------------------------

def test_wrap_text_fills_lines_up_to_the_limit():
    assert wrap_text("this note is much wider than twenty columns", 20, cells) == [
        "this note is much", "wider than twenty", "columns"]
    assert wrap_text("a  b", 20, cells) == ["a  b"]           # inner spaces are kept
    assert wrap_text("", 20, cells) == []


def test_wrap_text_breaks_a_word_wider_than_the_limit():
    assert wrap_text("see /usr/share/doc", 6, cells) == ["see", "/usr/s", "hare/d", "oc"]
    assert wrap_text("abc", 0, cells) == ["a", "b", "c"]      # always at least one character


def test_wrap_text_goes_on_after_a_broken_word():
    assert wrap_text("abcdefgh ij kl", 6, cells) == ["abcdef", "gh ij", "kl"]


def test_wrap_text_counts_wide_characters_double():
    assert wrap_text("日本語日本語", 4, cells) == ["日本", "語日", "本語"]


def test_wrap_text_keeps_an_accent_with_its_letter():
    assert wrap_text("e\u0301e\u0301e\u0301", 2, cells) == ["e\u0301e\u0301", "e\u0301"]


def test_note_width_errs_wide():
    assert note_width("hello") == pytest.approx(45)           # 0.6 em each at 15 px
    assert note_width("HELLO") == pytest.approx(60)           # 0.8 em: capitals, and m w @ % &
    assert note_width("mw@%&") == pytest.approx(60)
    assert note_width("日") == pytest.approx(18)              # two 0.6 em cells


# ----- the band -----------------------------------------------------------------

@pytest.mark.parametrize("background, style", [
    ("#202124", "fill:#000;fill-opacity:0.38"),               # dark
    ("#000000", "fill:#fff;fill-opacity:0.1"),                # near black: lightened
    ("#f6f8fa", "fill:#000;fill-opacity:0.12"),               # light
    (None, "fill:#000;fill-opacity:0.38"), ("navy", "fill:#000;fill-opacity:0.38"),
    ("#000", "fill:#fff;fill-opacity:0.1"), ("#FFF", "fill:#000;fill-opacity:0.12"),   # short forms
    ("#000000ff", "fill:#fff;fill-opacity:0.1"), ("#fffa", "fill:#000;fill-opacity:0.12"),  # with alpha
])
def test_band_style_follows_the_terminal_background(background, style):
    assert band_style(background) == style


# ----- modals -------------------------------------------------------------------

def _boxes(markup):
    return [tuple(float(v) for v in m) for m in
            re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx', markup)]


def test_a_modal_is_centered_and_about_a_fifth_of_the_area():
    markup = modal_markup(("Hi",), 800, 476, SLATE)
    [(x, y, w, h)] = _boxes(markup)
    assert (w, h) == (160, pytest.approx(95.2))               # 20% of each side
    assert x + w / 2 == 400 and y + h / 2 == pytest.approx(238)
    assert "font-size:29px;font-weight:bold" in markup


def test_a_modal_grows_with_its_text_and_wraps_to_fit():
    markup = modal_markup(("this is line 1", "this is line 2"), 800, 476, SLATE)
    [(x, y, w, h)] = _boxes(markup)
    assert w > 160 and re.findall(r">([^<]+)</text>", markup) == ["this is line 1", "this is line 2"]
    long = modal_markup(("word " * 80,), 800, 476, SLATE)
    [(x, y, w, h)] = _boxes(long)
    assert w <= 0.95 * 800 and h <= 0.9 * 476 and long.count("<text") > 2
    wide = modal_markup(("日本語",), 800, 476, SLATE)
    narrow = modal_markup(("abc",), 800, 476, SLATE)
    assert _boxes(wide)[0][2] >= _boxes(narrow)[0][2]         # wide characters count twice


def test_wide_characters_in_a_modal_stay_inside_its_box():
    markup = modal_markup(("日本語" * 20,), 800, 476, SLATE)
    [(x, y, w, h)] = _boxes(markup)
    size = int(re.search(r"font-size:(\d+)px", markup).group(1))
    lines = re.findall(r">([^<]+)</text>", markup)
    assert "".join(lines) == "日本語" * 20
    assert all(cells(line) * 0.6 * size <= w for line in lines)


def test_modal_colors():
    assert "fill:#1d2b3e;stroke:#5b8fc9;stroke-width:2" in modal_markup(("Hi",), 800, 476, SLATE)
    custom = modal_markup(("Hi",), 800, 476, custom_colors('na"vy', "#fff"))
    assert "fill:na&quot;vy;stroke:#fff;stroke-opacity:0.5;stroke-width:2" in custom
    assert "font-weight:bold;fill:#fff" in custom


# ----- notes --------------------------------------------------------------------

def test_wrap_note_leaves_room_for_the_gaps_and_padding():
    assert wrap_note("welcome to this recording", 160) == ["welcome to", "this", "recording"]
    assert wrap_note("WELCOME to this recording", 160) == ["WELCOME", "to this", "recording"]
    assert wrap_note("  ", 160) == []


def test_band_height():
    assert band_height(1) == 65 and band_height(3) == 107
