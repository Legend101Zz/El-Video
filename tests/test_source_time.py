"""Captions and overlays are pinned in SOURCE time and relocated by the renderer.

Regression origin: ``cut``/``keep`` were source-time while ``caption``/
``overlay_text`` were output-time, with nothing reconciling the two. An agent
that cut 15s out of the middle and then captioned "at 41s" put the caption
15s away from the words it quoted — and ``fact-safe`` still passed, because the
words existed *somewhere* in the transcript.

Under source time the agent never does timeline arithmetic, so the drift is not
expressible.
"""

from __future__ import annotations

import pytest

from elvideo.edit.render import PlanError, resolve, source_to_output_ranges
from elvideo.edit.schema import EditPlan

FAKE_INDEX = {
    "duration": 20.0,
    "beats": [
        {"id": "beat_000", "t_start": 0.0, "t_end": 8.0},
        {"id": "beat_001", "t_start": 8.0, "t_end": 14.0},
        {"id": "beat_002", "t_start": 14.0, "t_end": 20.0},
    ],
    "words": [
        {"t": 1.0, "d": 0.2, "w": "hello"},
        {"t": 5.0, "d": 0.2, "w": "middle"},
        {"t": 15.0, "d": 0.2, "w": "end"},
    ],
}


def _spans(entries: list[dict]) -> list[tuple[float, float]]:
    return [(e["t0"], e["t1"]) for e in entries]


def test_caption_after_a_cut_shifts_earlier_by_the_cut_duration():
    """Cutting 2s out before the caption moves it 2s earlier in the output."""
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [2.0, 4.0]},
            {"op": "caption", "t": [5.0, 7.0], "text": "middle", "style": "plain"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _spans(tl.captions) == [(3.0, 5.0)]


def test_caption_before_a_cut_is_unmoved():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [10.0, 12.0]},
            {"op": "caption", "t": [1.0, 2.0], "text": "hello", "style": "plain"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _spans(tl.captions) == [(1.0, 2.0)]


def test_caption_spanning_a_cut_is_split_into_two_output_ranges():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [2.0, 4.0]},
            {"op": "caption", "t": [1.0, 6.0], "text": "hello", "style": "plain"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _spans(tl.captions) == [(1.0, 2.0), (2.0, 4.0)]


def test_caption_entirely_inside_a_cut_is_dropped():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [2.0, 8.0]},
            {"op": "caption", "t": [3.0, 5.0], "text": "gone", "style": "plain"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.captions == []


def test_caption_keeps_its_source_span_for_the_sync_validator():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [2.0, 4.0]},
            {"op": "caption", "t": [5.0, 7.0], "text": "middle", "style": "plain"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.captions[0]["source"] == (5.0, 7.0)


def test_overlay_is_relocated_the_same_way():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [2.0, 4.0]},
            {"op": "overlay_text", "t": [5.0, 7.0], "text": "CTA", "position": "top"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _spans(tl.overlays) == [(3.0, 5.0)]


def test_reorder_moves_a_caption_with_its_beat():
    """A caption pinned to source 15-16s follows beat_002 to the front."""
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "reorder", "order": ["beat_002", "beat_000", "beat_001"]},
            {"op": "caption", "t": [15.0, 16.0], "text": "end", "style": "plain"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    # beat_002 is now first, so source 15.0 lands 1.0s into the output.
    assert _spans(tl.captions) == [(1.0, 2.0)]


def test_source_to_output_ranges_is_usable_directly():
    plan = EditPlan.model_validate({"ops": [{"op": "cut", "t": [2.0, 4.0]}]})
    tl = resolve(plan, FAKE_INDEX)
    assert source_to_output_ranges(tl.segments, 5.0, 7.0) == [(3.0, 5.0)]


def test_empty_timeline_raises_plan_error_naming_the_offending_ops():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [100.0, 110.0]},
        ]
    })
    with pytest.raises(PlanError) as exc:
        resolve(plan, FAKE_INDEX)
    assert "empty" in str(exc.value).lower()


def test_resolve_still_accepts_legacy_shots_key():
    legacy = {"duration": 20.0, "shots": FAKE_INDEX["beats"], "words": FAKE_INDEX["words"]}
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 8.0]}]})
    tl = resolve(plan, legacy)
    assert tl.duration == 8.0
