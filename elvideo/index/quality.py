"""Cheap per-shot quality score via OpenCV. No ML model."""

from __future__ import annotations


def score_frame(image_path: str) -> float:
    """Return a quality score in [0, 1] for one frame.

    TODO(kimi): combine, then normalise to [0,1]:
      - sharpness: variance of the Laplacian (cv2.Laplacian(gray, CV_64F).var())
      - exposure:  penalise mean luma near 0 or 255 (clipping)
    Blend (e.g. 0.7*sharpness_norm + 0.3*exposure_norm). Keep it deterministic.
    """
    raise NotImplementedError


def keyword_tags(caption: str, transcript: str) -> list[str]:
    """Derive a few coarse tags from caption + transcript keywords.

    TODO(kimi): simple keyword rules are fine (e.g. "talking-head" if a
    person/face word appears, "indoor"/"outdoor", "product", "text-on-screen").
    Return a small deduped list. Deterministic; no LLM.
    """
    raise NotImplementedError
