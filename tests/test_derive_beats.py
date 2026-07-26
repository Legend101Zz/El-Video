"""Beats are derived FROM sentences, not by snapping scene cuts to them.

Measured on the real 7-minute review: 117 scene cuts against 23 sentences,
median shot 2.68s against median sentence 8.62s. Only 25 of 116 cuts had a
sentence end within 1.5s, so snapping cuts to sentences left 92/111 beats still
mid-sentence -- barely better than the 99/117 it started with.

There are ~5x more cuts than sentences, so the containment runs the other way:
a sentence spans several cuts. Beats therefore come from the transcript, and
scene cuts only subdivide stretches where nobody is talking.
"""

from __future__ import annotations

from itertools import pairwise

from elvideo.index.beats import derive_beats, is_speech_complete

# "Hello world."  0.0-1.0   |  "This is fine."  1.5-2.8  |  "More text."  3.5-4.5
WORDS = [
    {"t": 0.0, "d": 0.4, "w": "Hello"},
    {"t": 0.5, "d": 0.5, "w": "world."},
    {"t": 1.5, "d": 0.3, "w": "This"},
    {"t": 1.9, "d": 0.2, "w": "is"},
    {"t": 2.2, "d": 0.6, "w": "fine."},
    {"t": 3.5, "d": 0.4, "w": "More"},
    {"t": 4.0, "d": 0.5, "w": "text."},
]
SCENE_CUTS = [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0)]


def test_each_sentence_becomes_one_beat():
    beats = derive_beats(SCENE_CUTS, WORDS, duration=6.0)
    assert len(beats) == 4          # three sentences + one trailing silent stretch


def test_every_spoken_beat_is_speech_complete():
    beats = derive_beats(SCENE_CUTS, WORDS, duration=6.0)
    spoken = [b for b in beats if b[0] < 4.5]
    assert all(is_speech_complete(b, WORDS) for b in spoken)


def test_beats_are_contiguous_with_no_holes():
    beats = derive_beats(SCENE_CUTS, WORDS, duration=6.0)
    for (_, end), (start, _) in pairwise(beats):
        assert end == start


def test_beats_cover_the_whole_video():
    beats = derive_beats(SCENE_CUTS, WORDS, duration=6.0)
    assert beats[0][0] == 0.0
    assert beats[-1][1] == 6.0


def test_a_short_gap_is_absorbed_rather_than_becoming_its_own_beat():
    """The 0.5s pause after "world." is a breath, not an edit point."""
    beats = derive_beats(SCENE_CUTS, WORDS, duration=6.0, min_silent_beat_s=1.0)
    assert (1.0, 1.5) not in beats


def test_a_long_silence_becomes_its_own_beat():
    beats = derive_beats(SCENE_CUTS, WORDS, duration=6.0, min_silent_beat_s=1.0)
    assert beats[-1] == (4.5, 6.0)


def test_a_long_silence_is_subdivided_by_scene_cuts():
    """Silent b-roll still gets visual granularity to choose from."""
    cuts = [(0.0, 4.5), (4.5, 5.2), (5.2, 6.0)]
    beats = derive_beats(cuts, WORDS, duration=6.0, min_silent_beat_s=0.5)
    assert (4.5, 5.2) in beats
    assert (5.2, 6.0) in beats


def test_silent_footage_falls_back_entirely_to_scene_cuts():
    """Food and property footage has no dialogue to derive beats from."""
    assert derive_beats(SCENE_CUTS, [], duration=6.0) == SCENE_CUTS


def test_trailing_words_with_no_terminator_still_form_a_beat():
    words = WORDS[:-1] + [{"t": 4.0, "d": 0.5, "w": "text"}]   # no full stop
    beats = derive_beats(SCENE_CUTS, words, duration=6.0)
    assert beats[-1][1] == 6.0
    assert any(b[0] == 3.5 for b in beats)


def test_speech_starting_late_gets_a_leading_beat():
    words = [{"t": 4.0, "d": 0.3, "w": "Late."}]
    beats = derive_beats(SCENE_CUTS, words, duration=6.0, min_silent_beat_s=1.0)
    assert beats[0][0] == 0.0
    assert beats[0][1] <= 4.0
