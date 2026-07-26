"""Reframe to vertical, and the music bed.

Both were reserved for v2. The CUTWORK Phase 1 deliverable is a 30-60s 9:16
clip with captions and music, so they are v1 ops.

The crop window must always stay inside the source frame: a crop_center near an
edge, or a hallucinated one, would otherwise produce an ffmpeg error or a black
band down the side of a client's video.
"""

from __future__ import annotations

import pytest

from elvideo.edit.render import reframe_crop, resolve
from elvideo.edit.schema import EditPlan

FAKE_INDEX = {
    "duration": 20.0,
    "beats": [
        {"id": "beat_000", "t_start": 0.0, "t_end": 10.0},
        {"id": "beat_001", "t_start": 10.0, "t_end": 20.0},
    ],
    "words": [],
}


# ── crop geometry ────────────────────────────────────────────────────────────

def test_landscape_to_vertical_crops_width_and_keeps_full_height():
    crop_w, crop_h, x, y = reframe_crop(1280, 720, "9:16", (0.5, 0.5))
    assert crop_h == 720
    assert crop_w == 404          # 720 * 9/16, rounded down to even
    assert y == 0
    assert x == 438               # centred


def test_crop_dimensions_are_even_for_h264():
    for aspect in ("9:16", "1:1", "4:5"):
        crop_w, crop_h, _, _ = reframe_crop(1280, 720, aspect, (0.5, 0.5))
        assert crop_w % 2 == 0
        assert crop_h % 2 == 0


def test_crop_center_at_the_left_edge_is_clamped_into_frame():
    _, _, x, _ = reframe_crop(1280, 720, "9:16", (0.0, 0.5))
    assert x == 0


def test_crop_center_at_the_right_edge_is_clamped_into_frame():
    crop_w, _, x, _ = reframe_crop(1280, 720, "9:16", (1.0, 0.5))
    assert x == 1280 - crop_w


def test_crop_window_never_exceeds_the_source_frame():
    for cx in (0.0, 0.25, 0.5, 0.75, 1.0):
        crop_w, crop_h, x, y = reframe_crop(1280, 720, "9:16", (cx, 0.5))
        assert 0 <= x and x + crop_w <= 1280
        assert 0 <= y and y + crop_h <= 720


def test_square_aspect_crops_to_the_short_side():
    crop_w, crop_h, _, _ = reframe_crop(1280, 720, "1:1", (0.5, 0.5))
    assert crop_w == crop_h == 720


def test_portrait_source_to_vertical_crops_height():
    crop_w, crop_h, x, y = reframe_crop(1080, 1920, "9:16", (0.5, 0.5))
    assert crop_w == 1080
    assert crop_h == 1920
    assert (x, y) == (0, 0)


def test_taller_than_target_source_crops_height_not_width():
    crop_w, crop_h, _, _ = reframe_crop(1000, 2000, "9:16", (0.5, 0.5))
    assert crop_w == 1000
    assert crop_h == 1776          # 1000 * 16/9, rounded down to even


def test_missing_crop_center_falls_back_to_the_middle():
    assert reframe_crop(1280, 720, "9:16", None) == reframe_crop(1280, 720, "9:16", (0.5, 0.5))


# ── plan wiring ──────────────────────────────────────────────────────────────

def test_reframe_op_is_accepted_and_recorded():
    plan = EditPlan.model_validate({
        "ops": [{"op": "reframe", "aspect": "9:16", "mode": "subject"}]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.reframe == {"aspect": "9:16", "mode": "subject"}


def test_music_op_is_accepted_and_recorded():
    plan = EditPlan.model_validate({
        "ops": [{"op": "music", "track": "bed.mp3", "gain_db": -20.0, "duck": True}]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.music["track"] == "bed.mp3"
    assert tl.music["gain_db"] == -20.0
    assert tl.music["duck"] is True


def test_reframe_and_music_are_no_longer_reserved_v2_ops():
    from elvideo.edit.schema import RESERVED_V2_OPS

    assert "reframe" not in RESERVED_V2_OPS
    assert "music" not in RESERVED_V2_OPS


def test_an_unsupported_aspect_is_rejected_by_the_schema():
    with pytest.raises(ValueError):
        EditPlan.model_validate({"ops": [{"op": "reframe", "aspect": "3:7"}]})


def test_last_reframe_op_wins():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "reframe", "aspect": "1:1"},
            {"op": "reframe", "aspect": "9:16"},
        ]
    })
    tl = resolve(plan, FAKE_INDEX)
    assert tl.reframe["aspect"] == "9:16"
