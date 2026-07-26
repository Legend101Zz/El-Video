"""Tests for ASS subtitle generation.

Regression origin: ``_ass_escape`` escaped commas as ``\\,``. On an ASS
``Dialogue:`` line ``Text`` is the final field, so commas there are legal and
libass renders the backslash literally. A caption reading "the new Tiguan, now"
shipped to screen as "the new Tiguan\\, now".
"""

from __future__ import annotations

from elvideo.edit.render import _generate_ass, _wrap_text


def _dialogue_lines(ass: str) -> list[str]:
    return [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]


def _text_field(line: str) -> str:
    # Dialogue has 9 comma-separated fields before Text; Text is the remainder.
    return line.split(",", 9)[9]


def test_comma_in_caption_is_not_backslash_escaped():
    ass = _generate_ass(
        [{"t0": 0.0, "t1": 2.0, "text": "the new Tiguan, now", "style": "plain"}],
        duration=2.0,
    )
    text = _text_field(_dialogue_lines(ass)[0])
    assert text == "the new Tiguan, now"
    assert "\\," not in text


def test_braces_are_neutralised_so_they_are_not_override_tags():
    ass = _generate_ass(
        [{"t0": 0.0, "t1": 2.0, "text": "costs {22,500}", "style": "plain"}],
        duration=2.0,
    )
    text = _text_field(_dialogue_lines(ass)[0])
    assert "\\{" in text and "\\}" in text


def test_newline_becomes_ass_hard_break():
    ass = _generate_ass(
        [{"t0": 0.0, "t1": 2.0, "text": "line one\nline two", "style": "plain"}],
        duration=2.0,
    )
    text = _text_field(_dialogue_lines(ass)[0])
    assert "\\N" in text
    assert "\n" not in text


def test_dialogue_field_count_is_stable_with_commas_in_text():
    """A comma in Text must not be parseable as an extra field by libass."""
    ass = _generate_ass(
        [{"t0": 0.0, "t1": 2.0, "text": "a, b, c, d", "style": "plain"}],
        duration=2.0,
    )
    line = _dialogue_lines(ass)[0]
    assert _text_field(line) == "a, b, c, d"


def test_wrap_breaks_long_caption_into_lines():
    wrapped = _wrap_text("one two three four five six seven eight", max_chars=15)
    for part in wrapped.split("\n"):
        assert len(part) <= 15
    assert wrapped.split("\n") != [wrapped]


def test_wrap_leaves_short_text_untouched():
    assert _wrap_text("short text", max_chars=40) == "short text"


def test_long_caption_is_wrapped_in_generated_ass():
    long_text = "this car actually starts from around twenty two thousand five hundred pounds"
    ass = _generate_ass(
        [{"t0": 0.0, "t1": 3.0, "text": long_text, "style": "plain"}],
        duration=3.0,
    )
    text = _text_field(_dialogue_lines(ass)[0])
    assert "\\N" in text
