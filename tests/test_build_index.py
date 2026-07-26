"""Assembling the beat index from provider output."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from elvideo.index.build import assemble_index

REPO = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((REPO / "schemas" / "beat_index.schema.json").read_text())

WORDS = [
    {"t": 0.0, "d": 0.4, "w": "Hello"},
    {"t": 0.5, "d": 0.5, "w": "world."},
    {"t": 1.5, "d": 0.3, "w": "More"},
    {"t": 1.9, "d": 0.4, "w": "text."},
]


def test_assembled_index_validates_against_the_schema():
    index = assemble_index(
        source="in.mp4", duration=2.5, fps=25.0,
        spans=[(0.0, 1.0), (1.0, 2.5)], words=WORDS,
        understanding={}, quality_scores={}, provider="none",
    )
    jsonschema.validate(index, SCHEMA)


def test_assembled_index_carries_provider_and_beats():
    index = assemble_index(
        source="in.mp4", duration=2.5, fps=25.0,
        spans=[(0.0, 1.0), (1.0, 2.5)], words=WORDS,
        understanding={0: {"summary": "greeting", "topics": ["intro"],
                           "interest": 0.5, "visual": "a face",
                           "crop_center": [0.5, 0.4]}},
        quality_scores={0: 0.8}, provider="vertex/gemini-3-pro",
    )
    assert index["provider"] == "vertex/gemini-3-pro"
    assert index["beats"][0]["summary"] == "greeting"
    assert index["beats"][0]["quality"] == 0.8
    assert index["beats"][1]["summary"] == ""


def test_assembled_index_keeps_the_flat_word_list():
    index = assemble_index(
        source="in.mp4", duration=2.5, fps=25.0,
        spans=[(0.0, 2.5)], words=WORDS,
        understanding={}, quality_scores={}, provider="none",
    )
    assert index["words"] == WORDS


def test_assemble_rejects_spans_that_run_past_the_duration():
    with pytest.raises(ValueError, match="beyond the video duration"):
        assemble_index(
            source="in.mp4", duration=2.0, fps=25.0,
            spans=[(0.0, 5.0)], words=WORDS,
            understanding={}, quality_scores={}, provider="none",
        )
