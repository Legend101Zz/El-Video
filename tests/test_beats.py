"""Beat records: speech completeness and assembly.

Beat *derivation* is covered in test_derive_beats.py; this covers the per-beat
fields the agent reads.
"""

from __future__ import annotations

from elvideo.index.beats import build_beats, is_speech_complete, sentence_spans

# "Hello world."  0.0-1.0  |  "This is fine."  1.5-2.8  |  "More text."  3.5-4.5
WORDS = [
    {"t": 0.0, "d": 0.4, "w": "Hello"},
    {"t": 0.5, "d": 0.5, "w": "world."},
    {"t": 1.5, "d": 0.3, "w": "This"},
    {"t": 1.9, "d": 0.2, "w": "is"},
    {"t": 2.2, "d": 0.6, "w": "fine."},
    {"t": 3.5, "d": 0.4, "w": "More"},
    {"t": 4.0, "d": 0.5, "w": "text."},
]


def test_sentence_spans_start_at_the_first_word_and_end_at_the_full_stop():
    got = [(round(a, 4), round(b, 4)) for a, b in sentence_spans(WORDS)]
    assert got == [(0.0, 1.0), (1.5, 2.8), (3.5, 4.5)]


def test_trailing_words_without_a_terminator_still_form_a_span():
    words = WORDS[:-1] + [{"t": 4.0, "d": 0.5, "w": "text"}]
    assert sentence_spans(words)[-1] == (3.5, 4.5)


def test_speech_complete_is_true_for_a_whole_sentence():
    assert is_speech_complete((1.0, 2.8), WORDS) is True


def test_speech_complete_is_false_when_the_last_word_is_clipped():
    """"fine." starts inside the span but ends past it, so it is cut off."""
    assert is_speech_complete((1.0, 2.4), WORDS) is False


def test_speech_complete_is_false_for_a_silent_span():
    assert is_speech_complete((10.0, 12.0), WORDS) is False


def test_build_beats_assigns_ids_and_transcripts():
    beats = build_beats([(0.0, 2.8), (2.8, 4.5)], WORDS)
    assert [b["id"] for b in beats] == ["beat_000", "beat_001"]
    assert beats[0]["transcript"] == "Hello world. This is fine."
    assert beats[1]["transcript"] == "More text."


def test_build_beats_marks_speech_complete():
    beats = build_beats([(0.0, 2.8), (2.8, 4.5)], WORDS)
    assert all(b["speech_complete"] for b in beats)


def test_build_beats_defaults_semantics_when_no_understander_ran():
    """Without Gemini the beat still exists, just without semantics."""
    beats = build_beats([(0.0, 2.8)], WORDS)
    assert beats[0]["summary"] == ""
    assert beats[0]["topics"] == []
    assert beats[0]["interest"] == 0.0
    assert beats[0]["crop_center"] is None


def test_build_beats_merges_understanding_by_index():
    beats = build_beats(
        [(0.0, 2.8), (2.8, 4.5)], WORDS,
        understanding={1: {"summary": "the second one", "interest": 0.7}},
    )
    assert beats[0]["summary"] == ""
    assert beats[1]["summary"] == "the second one"
    assert beats[1]["interest"] == 0.7
