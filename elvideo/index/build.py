"""Assemble the shot-level footage index from the sub-steps.

Orchestrates: scenes -> transcript -> per-shot keyframe caption + quality + tags.
Output conforms to schemas/footage_index.schema.json.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import jsonschema

from elvideo.index import caption as cap
from elvideo.index import quality, scenes, transcribe


def _ffprobe_value(video_path: str, expr: str) -> str:
    return subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", expr,
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]).decode().strip()


def _media_info(video_path: str) -> tuple[float, float]:

    duration = float(_ffprobe_value(video_path, "format=duration"))
    fps_frac = _ffprobe_value(video_path, "stream=r_frame_rate").split("/")
    fps = float(fps_frac[0]) / float(fps_frac[1]) if len(fps_frac) == 2 else float(fps_frac[0])
    return duration, fps


def _fps_sample_captions(
    video_path: str,
    t_start: float,
    t_end: float,
    captioner: cap.Captioner,
    fps_sample: float,
) -> list[dict[str, Any]]:
    """Caption an evenly-spaced grid inside a long static shot."""
    if fps_sample is None or fps_sample <= 0:
        return []
    step = 1.0 / fps_sample
    grid: list[dict[str, Any]] = []
    t = t_start + step
    while t < t_end - step:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
            frame_path = fh.name
        cap.extract_keyframe(video_path, t, frame_path)
        grid.append({"t": round(t, 3), "caption": captioner.caption(frame_path)})
        Path(frame_path).unlink(missing_ok=True)
        t += step
    return grid


def build_index(
    video_path: str,
    whisper_model: str = "small",
    captioner: str = "moondream",
    fps_sample: float | None = None,
) -> dict[str, Any]:
    """Build and return the footage index dict.

    Detects shots, transcribes audio, captions one keyframe per shot, scores
    quality, derives tags, and validates the result against the JSON schema.
    """
    shot_list = scenes.detect_shots(video_path)
    words = transcribe.transcribe(video_path, whisper_model)
    captioner_obj = cap.get_captioner(captioner)
    duration, fps = _media_info(video_path)

    index_shots: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as td:
        for shot in shot_list:
            mid = (shot.t_start + shot.t_end) / 2.0
            frame_path = str(Path(td) / f"{shot.id}.png")
            cap.extract_keyframe(video_path, mid, frame_path)
            caption = captioner_obj.caption(frame_path)
            transcript = transcribe.words_in_range(words, shot.t_start, shot.t_end)
            tags = quality.keyword_tags(caption, transcript)
            qscore = quality.score_frame(frame_path)
            shot_entry: dict[str, Any] = {
                "id": shot.id,
                "t_start": round(shot.t_start, 4),
                "t_end": round(shot.t_end, 4),
                "transcript": transcript,
                "caption": caption,
                "tags": tags,
                "quality": qscore,
            }
            grid = _fps_sample_captions(
                video_path, shot.t_start, shot.t_end, captioner_obj, fps_sample
            )
            if grid:
                shot_entry["frame_grid"] = grid
            index_shots.append(shot_entry)

    index: dict[str, Any] = {
        "source": video_path,
        "duration": round(duration, 4),
        "fps": round(fps, 4),
        "shots": index_shots,
        "words": [{"t": round(w.t, 4), "d": round(w.d, 4), "w": w.w} for w in words],
    }

    schema_path = Path(__file__).resolve().parents[2] / "schemas" / "footage_index.schema.json"
    schema = json.loads(schema_path.read_text())
    jsonschema.validate(index, schema)
    return index


def write_index(index: dict[str, Any], out_path: str) -> None:
    with open(out_path, "w") as fh:
        json.dump(index, fh, indent=2)
