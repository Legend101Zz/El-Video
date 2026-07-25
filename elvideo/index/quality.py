"""Cheap per-shot quality score via OpenCV. No ML model."""

from __future__ import annotations


def score_frame(image_path: str) -> float:
    """Return a quality score in [0, 1] for one frame.

    Combines Laplacian sharpness variance and exposure (distance from clipped
    luma). Both components are normalised to [0, 1] and blended deterministically.
    """
    import cv2
    import numpy as np

    img = cv2.imread(image_path)
    if img is None:
        return 0.0

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Sharpness: variance of Laplacian. Typical interesting frames fall in the
    # low hundreds; clamp generously so high-contrast frames saturate near 1.
    lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
    sharpness = min(1.0, lap_var / 500.0)

    # Exposure: prefer luma near mid-gray; penalise black/white clipping.
    mean_luma = float(np.mean(gray))
    exposure = 1.0 - abs(mean_luma - 127.5) / 127.5
    exposure = max(0.0, min(1.0, exposure))

    return round(0.7 * sharpness + 0.3 * exposure, 4)


def keyword_tags(caption: str, transcript: str) -> list[str]:
    """Derive a few coarse tags from caption + transcript keywords."""
    text = (caption + " " + transcript).lower()
    tokens = set(text.split())
    tags: set[str] = set()

    person_words = {"person", "people", "man", "woman", "face", "speaker", "host"}
    if tokens & person_words or "talking" in text:
        tags.add("talking-head")

    outdoor_words = {"outdoor", "outside", "sky", "street", "park", "nature"}
    indoor_words = {"indoor", "inside", "room", "office", "kitchen", "studio"}
    if tokens & outdoor_words:
        tags.add("outdoor")
    if tokens & indoor_words:
        tags.add("indoor")

    product_words = {"product", "item", "phone", "device", "bottle", "box", "camera"}
    if tokens & product_words:
        tags.add("product")

    text_words = {"text", "screen", "writing", "sign", "logo", "caption"}
    if tokens & text_words:
        tags.add("text-on-screen")

    return sorted(tags)
