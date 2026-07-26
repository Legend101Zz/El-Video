"""Assemble the beat index.

Orchestrates: scene cuts -> transcript -> boundary snapping -> understanding ->
quality. Output conforms to schemas/beat_index.schema.json.

The expensive parts are pluggable and optional: with ``--understander none``
and ``--transcriber none`` this runs offline with no credentials and no model
downloads, which is what makes the rest of the pipeline testable.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import jsonschema

from elvideo.index import quality as quality_mod
from elvideo.index import scenes
from elvideo.index.asr import get_transcriber, words_to_dicts
from elvideo.index.beats import build_beats, derive_beats
from elvideo.index.vision import get_understander

Span = tuple[float, float]

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "beat_index.schema.json"


def _ffprobe_value(video_path: str, expr: str, select: str | None = None) -> str:
    cmd = ["ffprobe", "-v", "error"]
    if select:
        cmd += ["-select_streams", select]
    cmd += ["-show_entries", expr, "-of", "default=noprint_wrappers=1:nokey=1", video_path]
    return subprocess.check_output(cmd).decode().strip()


def _media_info(video_path: str) -> tuple[float, float]:
    """Duration and frame rate.

    ``r_frame_rate`` is read from the first VIDEO stream explicitly. Reading it
    across all streams returned "25/1\\n0/0" on a normal file and only parsed
    correctly because the video stream happened to come first; an audio-first
    file yielded fps 0.0.
    """
    duration = float(_ffprobe_value(video_path, "format=duration"))
    raw = _ffprobe_value(video_path, "stream=r_frame_rate", select="v:0").splitlines()[0]
    num, _, den = raw.partition("/")
    fps = float(num) / float(den) if den and float(den) != 0 else float(num)
    return duration, fps


def _keyframe_quality(video_path: str, spans: list[Span]) -> dict[int, float]:
    """Score one mid-beat frame per beat with the local OpenCV metric.

    Cheap, model-free, and it discriminated correctly on real footage (0.371 on
    a blurry whip-pan, 0.990 on a static hero shot), so it stays local.
    """
    from elvideo.index.caption import extract_keyframe

    scores: dict[int, float] = {}
    with tempfile.TemporaryDirectory() as td:
        for i, (t_start, t_end) in enumerate(spans):
            frame_path = str(Path(td) / f"beat_{i:03d}.png")
            try:
                extract_keyframe(video_path, (t_start + t_end) / 2.0, frame_path)
            except subprocess.CalledProcessError:
                continue
            scores[i] = quality_mod.score_frame(frame_path)
    return scores


def assemble_index(
    source: str,
    duration: float,
    fps: float,
    spans: list[Span],
    words: list[dict[str, Any]],
    understanding: dict[int, dict[str, Any]],
    quality_scores: dict[int, float],
    provider: str,
) -> dict[str, Any]:
    """Build the index dict. Pure: no ffmpeg, no network, no file IO."""
    for t_start, t_end in spans:
        if t_end > duration + 0.5:
            raise ValueError(
                f"beat span [{t_start}, {t_end}] runs beyond the video duration {duration}"
            )

    return {
        "source": source,
        "duration": round(float(duration), 4),
        "fps": round(float(fps), 4),
        "provider": provider,
        "beats": build_beats(spans, words, understanding, quality_scores),
        "words": words,
    }


def build_index(
    video_path: str,
    transcriber: str = "faster-whisper",
    whisper_model: str = "small",
    understander: str = "gemini",
    min_silent_beat_s: float = 1.0,
    score_quality: bool = True,
) -> dict[str, Any]:
    """Detect beats, transcribe, understand, score, and validate."""
    duration, fps = _media_info(video_path)

    raw_spans = [(s.t_start, s.t_end) for s in scenes.detect_shots(video_path)]

    asr_kwargs = {"model": whisper_model} if transcriber in ("faster-whisper", "whisper") else {}
    words = words_to_dicts(get_transcriber(transcriber, **asr_kwargs).transcribe(video_path))

    spans = derive_beats(raw_spans, words, duration, min_silent_beat_s=min_silent_beat_s)

    understander_obj = get_understander(understander)
    understanding = understander_obj.understand(video_path, spans)

    quality_scores = _keyframe_quality(video_path, spans) if score_quality else {}

    index = assemble_index(
        source=video_path,
        duration=duration,
        fps=fps,
        spans=spans,
        words=words,
        understanding=understanding,
        quality_scores=quality_scores,
        provider=getattr(understander_obj, "name", understander),
    )
    jsonschema.validate(index, json.loads(SCHEMA_PATH.read_text()))
    return index


def write_index(index: dict[str, Any], out_path: str) -> None:
    with open(out_path, "w") as fh:
        json.dump(index, fh, indent=2)
