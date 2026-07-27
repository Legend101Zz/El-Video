"""Turn keypoints into the storyboard's slot grid.

A slot is a span of OUTPUT time that the binding stage will later fill with a
beat. Slot boundaries are the cuts in the finished video, so every internal
boundary should land on a musical keypoint.

Durations default to 3-5s, CutClaw's shipped AUDIO_MIN/MAX_SEGMENT_DURATION.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from elvideo.grid.keypoints import Keypoint

MIN_SLOT_S = 3.0
MAX_SLOT_S = 5.0

# Cuts within this of a keypoint read as on-beat. CutClaw uses the same figure.
ALIGNMENT_TOLERANCE_S = 0.1


@dataclass
class Slot:
    index: int
    t_start: float
    t_end: float
    kind: str = "forced"       # keypoint kind the boundary landed on
    strength: float = 0.0      # strength of that keypoint, 0 when forced

    @property
    def duration(self) -> float:
        return self.t_end - self.t_start

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "t_start": round(self.t_start, 4),
            "t_end": round(self.t_end, 4),
            "duration": round(self.duration, 4),
            "kind": self.kind,
            "strength": round(self.strength, 4),
        }


def build_grid(
    keypoints: list[Keypoint],
    duration: float,
    min_slot_s: float = MIN_SLOT_S,
    max_slot_s: float = MAX_SLOT_S,
) -> list[Slot]:
    """Partition ``duration`` into slots whose boundaries fall on keypoints.

    Decides the slot COUNT first, then places each boundary at the strongest
    keypoint inside a window that keeps this slot *and every later slot* within
    limits.

    Choosing greedily left to right does not work: 30s tiled with 3.5s slots
    strands 2.0s at the end, and no local repair fixes it because the error is
    global. Fixing ``n`` up front makes every slot valid by construction.
    """
    import math

    if duration <= 0:
        return []
    if duration <= max_slot_s:
        return [Slot(0, 0.0, round(duration, 4), "end", 0.0)]

    n_min = math.ceil(duration / max_slot_s)
    n_max = math.floor(duration / min_slot_s)
    if n_max < n_min:
        # Not tileable by [min, max] — e.g. 5.5s with 3-5s slots. One slightly
        # over-long slot beats a runt.
        return [Slot(0, 0.0, round(duration, 4), "end", 0.0)]

    preferred = (min_slot_s + max_slot_s) / 2.0
    # Prefer a slot length that is a whole number of bars, so boundaries can
    # land on downbeats without the grid drifting away from even spacing.
    target = _musical_target(keypoints, preferred, min_slot_s, max_slot_s)
    n = max(n_min, min(n_max, max(1, round(duration / target))))

    times = sorted(k.t for k in keypoints)
    by_time = {round(k.t, 6): k for k in keypoints}

    spacing = duration / n
    snap = _snap_radius(keypoints, spacing, min_slot_s, max_slot_s)

    boundaries: list[tuple[float, str, float]] = []
    for i in range(1, n):
        # Anchored to the ABSOLUTE ideal, never to the previous boundary.
        # Chaining lets error compound until the last window collapses.
        ideal = spacing * i
        window = [t for t in times if abs(t - ideal) <= snap]
        if window:
            # Strongest keypoint wins; ties break toward even spacing.
            best = max(window, key=lambda t: (by_time[round(t, 6)].strength, -abs(t - ideal)))
            kp = by_time[round(best, 6)]
            boundaries.append((best, kp.kind, kp.strength))
        else:
            boundaries.append((ideal, "forced", 0.0))

    slots: list[Slot] = []
    cursor = 0.0
    for t, kind, strength in boundaries:
        slots.append(Slot(len(slots), round(cursor, 4), round(t, 4), kind, strength))
        cursor = t
    slots.append(Slot(len(slots), round(cursor, 4), round(duration, 4), "end", 0.0))
    return slots


def _median_gap(keypoints: list[Keypoint]) -> float | None:
    import statistics

    times = sorted(k.t for k in keypoints)
    if len(times) < 3:
        return None
    gaps = [b - a for a, b in pairwise(times) if b > a]
    return statistics.median(gaps) if gaps else None


def _snap_radius(
    keypoints: list[Keypoint],
    spacing: float,
    min_slot_s: float,
    max_slot_s: float,
) -> float:
    """How far a boundary may move from its ideal position to reach a keypoint.

    Two competing constraints:

    * To keep every slot inside [min, max] when adjacent boundaries move in
      opposite directions, the radius must not exceed
      ``min(spacing - min, max - spacing) / 2``.
    * To be able to reach a keypoint at all, it must be at least half the
      typical gap between keypoints.

    When they conflict, **alignment wins**. A cut 0.2s off the beat is audible;
    a slot 0.2s outside the target range is not. ``build_grid`` therefore
    guarantees ``min_slot_s - snap <= duration <= max_slot_s + snap`` rather
    than the tighter bound. This is the one place the module deliberately
    breaks its own stated limits, so it is stated loudly.
    """
    bound = max(0.0, min((spacing - min_slot_s) / 2.0, (max_slot_s - spacing) / 2.0))
    gap = _median_gap(keypoints)
    if gap is None:
        return bound
    return max(bound, gap / 2.0 + 1e-6)


def _musical_target(
    keypoints: list[Keypoint],
    preferred: float,
    min_slot_s: float,
    max_slot_s: float,
) -> float:
    """Slot length to aim for: a whole number of bars, nearest to ``preferred``.

    Without this the grid targets an arbitrary duration (say 4.0s) while the
    music only offers boundaries every 1.75s, so the nearest legal boundary is
    always off-target in the same direction and the grid drifts.
    """
    import statistics

    for kinds in (("downbeat",), ("downbeat", "beat")):
        times = sorted(k.t for k in keypoints if k.kind in kinds)
        if len(times) < 3:
            continue
        period = statistics.median(b - a for a, b in pairwise(times))
        if period <= 0:
            continue
        multiples = [
            m * period
            for m in range(1, int(max_slot_s / period) + 2)
            if min_slot_s <= m * period <= max_slot_s
        ]
        if multiples:
            return min(multiples, key=lambda d: abs(d - preferred))
    return preferred


def grid_alignment_error(slots: list[Slot], keypoints: list[Keypoint]) -> float:
    """Worst distance from an internal slot boundary to the nearest keypoint.

    The number to report when claiming cuts are on the beat. Returns 0.0 when
    there is nothing to measure against.
    """
    times = [k.t for k in keypoints]
    if not times or len(slots) < 2:
        return 0.0
    return max(
        min(abs(slot.t_start - t) for t in times)
        for slot in slots[1:]
    )


def grid_from_music(
    audio_path: str,
    duration: float,
    min_slot_s: float = MIN_SLOT_S,
    max_slot_s: float = MAX_SLOT_S,
) -> tuple[list[Slot], list[Keypoint]]:
    from elvideo.grid.keypoints import detect_keypoints

    keypoints = detect_keypoints(audio_path)
    return build_grid(keypoints, duration, min_slot_s, max_slot_s), keypoints


def grid_from_speech(
    words: list[dict],
    duration: float,
    min_slot_s: float = MIN_SLOT_S,
    max_slot_s: float = MAX_SLOT_S,
) -> tuple[list[Slot], list[Keypoint]]:
    from elvideo.grid.keypoints import speech_keypoints

    keypoints = speech_keypoints(words)
    return build_grid(keypoints, duration, min_slot_s, max_slot_s), keypoints
