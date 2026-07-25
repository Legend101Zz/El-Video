"""Unit tests for the pure ``resolve()`` function (no ffmpeg)."""

from __future__ import annotations

from elvideo.edit.render import Segment, resolve
from elvideo.edit.schema import EditPlan

FAKE_INDEX = {
    "duration": 20.0,
    "shots": [
        {"id": "shot_000", "t_start": 0.0, "t_end": 8.0},
        {"id": "shot_001", "t_start": 8.0, "t_end": 14.0},
        {"id": "shot_002", "t_start": 14.0, "t_end": 20.0},
    ],
    "words": [
        {"t": 1.0, "d": 0.2, "w": "hello"},
        {"t": 2.0, "d": 0.2, "w": "world"},
        {"t": 5.0, "d": 0.2, "w": "um"},
        {"t": 9.0, "d": 0.2, "w": "middle"},
        {"t": 15.0, "d": 0.2, "w": "end"},
    ],
}


def _ids(segments: list[Segment]) -> list[tuple[float, float, str | None]]:
    return [(s.t_start, s.t_end, s.shot_id) for s in segments]


def test_default_keep_whole_video():
    plan = EditPlan.model_validate({"ops": [{"op": "caption", "t": [0.0, 1.0], "text": "x"}]})
    tl = resolve(plan, FAKE_INDEX)
    assert _ids(tl.segments) == [(0.0, 8.0, "shot_000"), (8.0, 14.0, "shot_001"), (14.0, 20.0, "shot_002")]


def test_keep_intersects_shots():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [3.0, 10.0]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _ids(tl.segments) == [(3.0, 8.0, "shot_000"), (8.0, 10.0, "shot_001")]


def test_cut_splits_segments():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "cut", "t": [3.0, 10.0]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _ids(tl.segments) == [(0.0, 3.0, "shot_000"), (10.0, 14.0, "shot_001"), (14.0, 20.0, "shot_002")]


def test_reorder_by_shot_id():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "reorder", "order": ["shot_002", "shot_000"]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert [s.shot_id for s in tl.segments] == ["shot_002", "shot_000", "shot_001"]


def test_remove_silence_drops_long_gap():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "remove_silence", "min_gap_s": 2.5},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    # 2.8s gap (2.2 -> 5.0) is removed, so no surviving segment spans it.
    assert all(seg.t_end - seg.t_start <= 3.0 for seg in tl.segments)


def test_remove_filler_drops_um():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "remove_filler", "words": ["um"]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert all(not (seg.t_start <= 5.0 < seg.t_end) for seg in tl.segments)


def test_caption_and_overlay_recorded_output_relative():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [0.0, 5.0]},
            {"op": "caption", "t": [0.5, 2.0], "text": "hello", "style": "plain"},
            {"op": "overlay_text", "t": [2.0, 4.0], "text": "CTA", "position": "top"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.captions == [{"t0": 0.5, "t1": 2.0, "text": "hello", "style": "plain"}]
    assert tl.overlays == [{"t0": 2.0, "t1": 4.0, "text": "CTA", "position": "top", "style": "plain"}]
    assert tl.duration == 5.0


def test_timeline_duration_with_cuts():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [0.0, 10.0]},
            {"op": "cut", "t": [2.0, 4.0]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.duration == 8.0
