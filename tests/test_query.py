"""`elvideo query` searches the beat index.

The pre-beat version read index["shots"] and beat["tags"], neither of which
exists in a beat index, so it raised KeyError on any current index.
"""

from __future__ import annotations

import json

import pytest

from elvideo.cli import main

INDEX = {
    "source": "in.mp4", "duration": 20.0, "fps": 25.0, "provider": "none",
    "beats": [
        {"id": "beat_000", "t_start": 0.0, "t_end": 8.0,
         "transcript": "this is the new Volkswagen Tiguan",
         "summary": "host introduces the car", "visual": "man beside an SUV",
         "topics": ["intro"], "speech_complete": True, "interest": 0.6, "quality": 0.9},
        {"id": "beat_001", "t_start": 8.0, "t_end": 20.0,
         "transcript": "it starts from around twenty two thousand",
         "summary": "price reveal", "visual": "front of the car",
         "topics": ["pricing"], "speech_complete": True, "interest": 0.9, "quality": 0.8},
    ],
    "words": [],
}


@pytest.fixture
def index_path(tmp_path):
    p = tmp_path / "beat_index.json"
    p.write_text(json.dumps(INDEX))
    return p


def test_query_matches_transcript(index_path, capsys):
    rc = main(["query", str(index_path), "Tiguan"])
    hits = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert [h["id"] for h in hits] == ["beat_000"]


def test_query_matches_topics(index_path, capsys):
    main(["query", str(index_path), "pricing"])
    hits = json.loads(capsys.readouterr().out)
    assert [h["id"] for h in hits] == ["beat_001"]


def test_query_matches_the_gemini_summary(index_path, capsys):
    main(["query", str(index_path), "price reveal"])
    hits = json.loads(capsys.readouterr().out)
    assert [h["id"] for h in hits] == ["beat_001"]


def test_query_matches_the_visual_description(index_path, capsys):
    main(["query", str(index_path), "beside an SUV"])
    hits = json.loads(capsys.readouterr().out)
    assert [h["id"] for h in hits] == ["beat_000"]


def test_query_with_no_match_returns_an_empty_list(index_path, capsys):
    main(["query", str(index_path), "helicopter"])
    assert json.loads(capsys.readouterr().out) == []
