"""Transcriber providers.

faster-whisper stays local: it produced correct word-level timestamps for a
7-minute video in 3m43s, costs nothing, and needs no network. It sits behind a
protocol so Google Chirp can replace it without touching the index builder.
"""

from __future__ import annotations

import pytest

from elvideo.index.asr import NullTranscriber, Word, get_transcriber


def test_null_transcriber_returns_no_words():
    assert NullTranscriber().transcribe("in.mp4") == []


def test_get_transcriber_returns_null_by_name():
    assert isinstance(get_transcriber("none"), NullTranscriber)


def test_get_transcriber_rejects_an_unknown_name():
    with pytest.raises(ValueError, match="unknown transcriber"):
        get_transcriber("nope")


def test_word_serialises_to_the_index_shape():
    assert Word(t=1.0, d=0.25, w="hello").as_dict() == {"t": 1.0, "d": 0.25, "w": "hello"}


def test_words_to_dicts_rounds_for_stable_json():
    from elvideo.index.asr import words_to_dicts

    got = words_to_dicts([Word(t=1.000004, d=0.2500009, w="hi")])
    assert got == [{"t": 1.0, "d": 0.25, "w": "hi"}]
