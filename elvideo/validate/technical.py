"""Technical validator: duration window, loudness (LUFS), min caption on-screen time."""

from __future__ import annotations

from elvideo.edit.schema import EditPlan
from elvideo.validate import Finding


def check_technical(
    out_path: str,
    plan: EditPlan,
    min_caption_s: float = 1.0,
    target_lufs: tuple[float, float] = (-16.0, -13.0),
) -> Finding:
    """Verify the rendered output meets spec.

    TODO(kimi):
      - duration: ffprobe out_path; if plan.target.duration_s set, assert within.
      - loudness: ffmpeg ebur128 (or loudnorm print) integrated LUFS within
        target_lufs window.
      - caption dwell: each CaptionOp on-screen >= min_caption_s.
    Return ok=False with a specific reason on the first failure; else ok=True.
    """
    raise NotImplementedError
