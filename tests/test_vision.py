"""VideoUnderstander providers.

The Gemini call itself needs credentials and is not exercised here. What IS
exercised is the parsing of its structured response into beat semantics, which
is where malformed or hallucinated values would otherwise reach the index --
an out-of-range interest score or a crop_center outside the frame would
produce a broken reframe with no error.
"""

from __future__ import annotations

import pytest

from elvideo.index.vision import NullUnderstander, get_understander, parse_understanding


def test_null_understander_returns_no_semantics():
    """The offline path: beats still exist, just without Gemini's opinion."""
    assert NullUnderstander().understand("in.mp4", [(0.0, 1.0), (1.0, 2.0)]) == {}


def test_parse_maps_beat_index_to_semantics():
    payload = {"beats": [
        {"index": 0, "summary": "host introduces the car", "visual": "man beside SUV",
         "topics": ["intro"], "interest": 0.7, "crop_center": [0.5, 0.4]},
        {"index": 1, "summary": "price reveal", "visual": "front of car",
         "topics": ["pricing"], "interest": 0.9, "crop_center": [0.5, 0.5]},
    ]}
    parsed = parse_understanding(payload, n_beats=2)
    assert parsed[0]["summary"] == "host introduces the car"
    assert parsed[1]["topics"] == ["pricing"]
    assert parsed[1]["interest"] == 0.9


def test_parse_drops_beats_outside_the_known_range():
    """A hallucinated index must not silently create a beat."""
    payload = {"beats": [
        {"index": 0, "summary": "real"},
        {"index": 7, "summary": "hallucinated"},
    ]}
    parsed = parse_understanding(payload, n_beats=2)
    assert set(parsed) == {0}


def test_parse_clamps_interest_into_range():
    payload = {"beats": [
        {"index": 0, "interest": 4.2},
        {"index": 1, "interest": -1.0},
    ]}
    parsed = parse_understanding(payload, n_beats=2)
    assert parsed[0]["interest"] == 1.0
    assert parsed[1]["interest"] == 0.0


def test_parse_rejects_a_crop_center_outside_the_frame():
    payload = {"beats": [{"index": 0, "crop_center": [1.8, 0.5]}]}
    parsed = parse_understanding(payload, n_beats=1)
    assert parsed[0]["crop_center"] is None


def test_parse_rejects_a_malformed_crop_center():
    payload = {"beats": [{"index": 0, "crop_center": "middle"}]}
    parsed = parse_understanding(payload, n_beats=1)
    assert parsed[0]["crop_center"] is None


def test_parse_fills_defaults_for_missing_fields():
    parsed = parse_understanding({"beats": [{"index": 0}]}, n_beats=1)
    assert parsed[0]["summary"] == ""
    assert parsed[0]["visual"] == ""
    assert parsed[0]["topics"] == []
    assert parsed[0]["interest"] == 0.0


def test_parse_tolerates_a_response_with_no_beats_key():
    assert parse_understanding({}, n_beats=3) == {}


def test_parse_coerces_topics_to_a_list_of_strings():
    parsed = parse_understanding(
        {"beats": [{"index": 0, "topics": "pricing"}]}, n_beats=1
    )
    assert parsed[0]["topics"] == ["pricing"]


def test_get_understander_returns_null_by_name():
    assert isinstance(get_understander("none"), NullUnderstander)


def test_get_understander_rejects_an_unknown_name():
    with pytest.raises(ValueError, match="unknown understander"):
        get_understander("nope")
