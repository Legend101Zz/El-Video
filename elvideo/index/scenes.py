"""Shot boundary detection via PySceneDetect (content detector)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Shot:
    id: str          # "shot_007"
    t_start: float
    t_end: float


def detect_shots(video_path: str, threshold: float = 27.0) -> list[Shot]:
    """Return ordered shots for ``video_path``.

    TODO(kimi): use scenedetect.detect() with ContentDetector(threshold).
    Convert scene (start, end) timecodes to float seconds. Assign ids
    ``shot_000``, ``shot_001``, ... in order. If no cuts are found, return a
    single shot spanning the whole video.
    """
    raise NotImplementedError
