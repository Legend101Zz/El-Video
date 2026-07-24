"""Deterministic ffmpeg renderer: apply a typed EditPlan to a source video.

Design: resolve the plan to a concrete timeline (list of surviving segments in
order) + an overlay track (captions/text), then render with ffmpeg. Stream-copy
concat where possible; re-encode only when a filter is required.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from elvideo.edit.schema import EditPlan


@dataclass
class Segment:
    t_start: float
    t_end: float


@dataclass
class Timeline:
    """Resolved render intent: what survives, in what order, with which overlays."""

    segments: list[Segment] = field(default_factory=list)
    captions: list[dict] = field(default_factory=list)   # {t0,t1,text,style}
    overlays: list[dict] = field(default_factory=list)    # {t0,t1,text,position,style}


def resolve(plan: EditPlan, index: dict) -> Timeline:
    """Turn an EditPlan + footage index into a concrete Timeline.

    TODO(kimi): apply ops in order. keep -> add segment; cut -> subtract range
    (default: whole video kept if no keep ops); reorder -> reorder segments by
    shot id ranges from the index; remove_silence/remove_filler -> subtract
    ranges computed from the word-level transcript; caption/overlay_text ->
    append to the overlay tracks (times are OUTPUT-relative after cuts).
    Keep this pure/deterministic so it is unit-testable without ffmpeg.
    """
    raise NotImplementedError


def render(video_path: str, plan: EditPlan, index: dict, out_path: str) -> str:
    """Render ``out_path`` from ``video_path`` per ``plan``.

    TODO(kimi): tl = resolve(plan, index). Cut+concat segments (segment select
    or trim/concat demuxer). Burn captions via a generated libass .ass file;
    render overlays via drawtext. Re-encode with libx264 + aac only when needed.
    Return out_path.
    """
    raise NotImplementedError
