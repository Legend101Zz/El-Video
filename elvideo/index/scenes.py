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

    Uses PySceneDetect's content detector. Converts scene timecodes to float
    seconds and assigns ``shot_000``, ``shot_001``, ... ids. If no cuts are
    found, returns a single shot spanning the whole video.
    """
    from scenedetect import ContentDetector, detect

    scenes = detect(video_path, ContentDetector(threshold=threshold))
    if not scenes:
        import subprocess

        duration = float(
            subprocess.check_output([
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                video_path,
            ]).decode().strip()
        )
        return [Shot(id="shot_000", t_start=0.0, t_end=duration)]

    shots: list[Shot] = []
    for i, (start_tc, end_tc) in enumerate(scenes):
        shots.append(
            Shot(
                id=f"shot_{i:03d}",
                t_start=start_tc.seconds,
                t_end=end_tc.seconds,
            )
        )
    return shots
