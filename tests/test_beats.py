"""Beat construction: scene cuts snapped to sentence boundaries.

Regression origin: on a real 7-minute review, 105 of 116 scene-cut boundaries
(91%) landed mid-sentence. Because `reorder` reorders these units, reordering
talking-head footage garbled the speech almost every time. Beats snap to
sentence ends so every unit is a whole thought.
"""

from __future__ import annotations

from elvideo.index.beats import build_beats, is_speech_complete, snap_boundaries

# "Hello world. This is fine. More text."
WORDS = [
    {"t": 0.0, "d": 0.4, "w": "Hello"},
    {"t": 0.5, "d": 0.5, "w": "world."},     # sentence ends at 1.0
    {"t": 1.5, "d": 0.3, "w": "This"},
    {"t": 1.9, "d": 0.2, "w": "is"},
    {"t": 2.2, "d": 0.6, "w": "fine."},      # sentence ends at 2.8
    {"t": 3.5, "d": 0.4, "w": "More"},
    {"t": 4.0, "d": 0.5, "w": "text."},      # sentence ends at 4.5
]


def test_boundary_snaps_forward_to_the_nearest_sentence_end():
    """A cut at 2.0s sits mid-sentence; 2.8s is the nearest sentence end."""
    snapped = snap_boundaries([(0.0, 2.0), (2.0, 4.5)], WORDS, tolerance_s=1.0)
    assert snapped == [(0.0, 2.8), (2.8, 4.5)]


def test_boundary_snaps_backward_when_that_is_nearer():
    snapped = snap_boundaries([(0.0, 1.2), (1.2, 4.5)], WORDS, tolerance_s=1.0)
    assert snapped == [(0.0, 1.0), (1.0, 4.5)]


def test_boundary_already_on_a_sentence_end_is_unchanged():
    snapped = snap_boundaries([(0.0, 2.8), (2.8, 4.5)], WORDS, tolerance_s=1.0)
    assert snapped == [(0.0, 2.8), (2.8, 4.5)]


def test_boundary_with_no_sentence_end_in_tolerance_is_left_alone():
    """Silent b-roll keeps its scene cut rather than being dragged across."""
    snapped = snap_boundaries([(0.0, 2.0), (2.0, 4.5)], WORDS, tolerance_s=0.1)
    assert snapped == [(0.0, 2.0), (2.0, 4.5)]


def test_outer_boundaries_are_never_moved():
    snapped = snap_boundaries([(0.0, 2.0), (2.0, 4.5)], WORDS, tolerance_s=5.0)
    assert snapped[0][0] == 0.0
    assert snapped[-1][1] == 4.5


def test_spans_collapsing_to_zero_length_are_dropped():
    snapped = snap_boundaries([(0.0, 2.6), (2.6, 2.9), (2.9, 4.5)], WORDS, tolerance_s=0.5)
    assert all(end > start for start, end in snapped)


def test_no_words_leaves_every_boundary_untouched():
    spans = [(0.0, 2.0), (2.0, 4.5)]
    assert snap_boundaries(spans, [], tolerance_s=2.0) == spans


def test_speech_complete_is_true_for_a_whole_sentence():
    assert is_speech_complete((1.0, 2.8), WORDS) is True


def test_speech_complete_is_false_when_the_span_ends_mid_sentence():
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
