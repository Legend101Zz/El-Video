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


def test_caption_and_overlay_pass_through_when_nothing_is_cut():
    """With no cuts before them, source time and output time coincide."""
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [0.0, 5.0]},
            {"op": "caption", "t": [0.5, 2.0], "text": "hello", "style": "plain"},
            {"op": "overlay_text", "t": [2.0, 4.0], "text": "CTA", "position": "top"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert [(c["t0"], c["t1"], c["text"]) for c in tl.captions] == [(0.5, 2.0, "hello")]
    assert [(o["t0"], o["t1"], o["text"]) for o in tl.overlays] == [(2.0, 4.0, "CTA")]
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


def test_multiple_keeps_union_not_intersect():
    """Two disjoint keeps whitelist BOTH ranges.

    Regression: keep was implemented as intersection against the surviving
    segments, so the second keep deleted everything the first one kept and the
    timeline came back empty. AGENT.md recommends exactly this workflow.
    """
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [1.0, 3.0]},
            {"op": "keep", "t": [15.0, 18.0]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _ids(tl.segments) == [(1.0, 3.0, "shot_000"), (15.0, 18.0, "shot_002")]
    assert tl.duration == 5.0


def test_overlapping_keeps_merge_into_one_range():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [1.0, 6.0]},
            {"op": "keep", "t": [4.0, 9.0]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _ids(tl.segments) == [(1.0, 8.0, "shot_000"), (8.0, 9.0, "shot_001")]


def test_cut_after_keep_applies_to_kept_material():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "keep", "t": [0.0, 10.0]},
            {"op": "keep", "t": [14.0, 18.0]},
            {"op": "cut", "t": [2.0, 4.0]},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert _ids(tl.segments) == [
        (0.0, 2.0, "shot_000"),
        (4.0, 8.0, "shot_000"),
        (8.0, 10.0, "shot_001"),
        (14.0, 18.0, "shot_002"),
    ]
