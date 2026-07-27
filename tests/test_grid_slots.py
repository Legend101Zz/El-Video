"""Slot grid: musical keypoints -> the storyboard's time skeleton.

The grid is built BEFORE any footage is examined (ARCHITECTURE_V2 §3 Stage 2).
Slot durations come from the music, and every slot boundary is a cut in the
finished video, so a boundary that misses its keypoint is an audible mistake.

Durations are 3-5s, matching CutClaw's shipped AUDIO_MIN/MAX_SEGMENT_DURATION.
Those are defaults with a user study behind them; ours were a guess.
"""

from __future__ import annotations

from itertools import pairwise

import pytest

from elvideo.grid.slots import (
    ALIGNMENT_TOLERANCE_S,
    Slot,
    _snap_radius,
    build_grid,
    grid_alignment_error,
)

# 0.4375s beat, 1.75s bar. Chosen so the period does not divide max_slot_s:
# at a round tempo a boundary forced at 5.0s coincides with a beat and the
# alignment assertions pass vacuously. Found by mutation testing.
BEAT_S = 0.4375


def _keypoints(duration: float = 30.0):
    from elvideo.grid.keypoints import Keypoint

    out = []
    n = 0
    while n * BEAT_S < duration:
        is_downbeat = (n % 4) == 0
        out.append(Keypoint(
            t=round(n * BEAT_S, 4),
            kind="downbeat" if is_downbeat else "beat",
            strength=1.0 if is_downbeat else 0.5,
        ))
        n += 1
    return out


def _durations(slots: list[Slot]) -> list[float]:
    return [round(s.t_end - s.t_start, 4) for s in slots]


def test_every_slot_is_within_the_duration_bounds_plus_snap():
    """Bounds hold to within the snap radius.

    Alignment deliberately wins over exact duration when the two conflict: a
    cut off the beat is audible, a slot 0.2s long is not. See _snap_radius.
    """
    kps = _keypoints()
    slots = build_grid(kps, duration=30.0, min_slot_s=3.0, max_slot_s=5.0)
    snap = _snap_radius(kps, 30.0 / len(slots), 3.0, 5.0)
    for d in _durations(slots):
        assert 3.0 - 2 * snap - 1e-6 <= d <= 5.0 + 2 * snap + 1e-6


def test_grid_is_contiguous_with_no_gaps_or_overlaps():
    slots = build_grid(_keypoints(), duration=30.0)
    assert slots[0].t_start == 0.0
    for a, b in pairwise(slots):
        assert a.t_end == b.t_start


def test_grid_covers_the_full_requested_duration():
    slots = build_grid(_keypoints(), duration=30.0)
    assert slots[-1].t_end == pytest.approx(30.0)


def test_every_internal_boundary_lands_on_a_keypoint():
    """The whole point. A boundary off the beat is an audible mistake."""
    kps = _keypoints()
    slots = build_grid(kps, duration=30.0)
    times = [k.t for k in kps]
    for slot in slots[1:]:
        assert min(abs(slot.t_start - t) for t in times) <= ALIGNMENT_TOLERANCE_S


def test_downbeats_win_when_two_keypoints_are_equally_reachable():
    """Strength decides between candidates; it cannot invent reachable ones.

    Whether a downbeat is reachable at all depends on whether the bar period
    tiles the duration. That is tested separately against real audio.
    """
    from elvideo.grid.keypoints import Keypoint

    # A beat and a downbeat both ~4s in, downbeat marginally further away.
    kps = [Keypoint(0.0, "downbeat", 1.0),
           Keypoint(3.95, "beat", 0.5),
           Keypoint(4.05, "downbeat", 1.0),
           Keypoint(8.0, "downbeat", 1.0)]
    slots = build_grid(kps, duration=12.0, min_slot_s=3.0, max_slot_s=5.0)
    assert slots[1].t_start == 4.05
    assert slots[1].kind == "downbeat"


def test_alignment_error_reports_worst_boundary():
    kps = _keypoints()
    slots = build_grid(kps, duration=30.0)
    assert grid_alignment_error(slots, kps) <= ALIGNMENT_TOLERANCE_S


def test_no_keypoints_falls_back_to_a_uniform_grid():
    slots = build_grid([], duration=30.0, min_slot_s=3.0, max_slot_s=5.0)
    assert slots[0].t_start == 0.0
    assert slots[-1].t_end == pytest.approx(30.0)
    for d in _durations(slots):
        assert 3.0 - 1e-6 <= d <= 5.0 + 1e-6


def test_sparse_keypoints_still_respect_the_maximum_slot_length():
    """A gap longer than max_slot_s must be split even with nothing to land on."""
    from elvideo.grid.keypoints import Keypoint

    sparse = [Keypoint(t=0.0, kind="downbeat", strength=1.0),
              Keypoint(t=20.0, kind="downbeat", strength=1.0)]
    slots = build_grid(sparse, duration=30.0, min_slot_s=3.0, max_slot_s=5.0)
    assert all(d <= 5.0 + 1e-6 for d in _durations(slots))


def test_a_duration_shorter_than_one_slot_yields_a_single_slot():
    slots = build_grid(_keypoints(10.0), duration=2.0, min_slot_s=3.0, max_slot_s=5.0)
    assert len(slots) == 1
    assert slots[0].t_start == 0.0 and slots[0].t_end == pytest.approx(2.0)


def test_slots_are_indexed_in_order():
    slots = build_grid(_keypoints(), duration=30.0)
    assert [s.index for s in slots] == list(range(len(slots)))


def test_final_slot_is_not_left_below_the_minimum():
    """A 2s runt at the end is worse than one slightly-long slot."""
    slots = build_grid(_keypoints(32.0), duration=32.0, min_slot_s=3.0, max_slot_s=5.0)
    assert (slots[-1].t_end - slots[-1].t_start) >= 3.0 - 1e-6
