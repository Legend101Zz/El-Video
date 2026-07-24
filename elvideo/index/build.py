"""Assemble the shot-level footage index from the sub-steps.

Orchestrates: scenes -> transcript -> per-shot keyframe caption + quality + tags.
Output conforms to schemas/footage_index.schema.json.
"""

from __future__ import annotations

import json
from typing import Any

from elvideo.index import caption as cap
from elvideo.index import quality, scenes, transcribe


def build_index(
    video_path: str,
    whisper_model: str = "small",
    captioner: str = "moondream",
    fps_sample: float | None = None,
) -> dict[str, Any]:
    """Build and return the footage index dict.

    TODO(kimi): wire the steps together:
      1. shots = scenes.detect_shots(video_path)
      2. words = transcribe.transcribe(video_path, whisper_model)
      3. captioner = cap.get_captioner(captioner)
      4. for each shot: extract keyframe at midpoint -> caption + quality score;
         transcript = transcribe.words_in_range(words, shot.t_start, shot.t_end);
         tags = quality.keyword_tags(caption, transcript)
      5. duration + fps from ffprobe.
      6. if fps_sample: also caption a uniform grid (store under an optional
         "frame_grid" key) for long static shots. Off by default.
    Validate the result against schemas/footage_index.schema.json before returning.
    """
    raise NotImplementedError


def write_index(index: dict[str, Any], out_path: str) -> None:
    with open(out_path, "w") as fh:
        json.dump(index, fh, indent=2)
