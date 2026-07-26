"""Cheap per-beat quality score via OpenCV, plus keyframe extraction.

No ML model: variance of Laplacian for sharpness and distance from mid-grey for
exposure. It discriminated correctly on real footage (0.371 on a blurry
whip-pan, 0.990 on a static hero shot), which is why it stayed local when the
VLM captioner was removed.
"""

from __future__ import annotations

import subprocess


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


def extract_keyframe(video_path: str, t: float, out_path: str) -> str:
    """Extract a single representative frame at time ``t`` to ``out_path``."""
    subprocess.run(
        ["ffmpeg", "-y", "-ss", str(t), "-i", video_path,
         "-frames:v", "1", "-q:v", "2", out_path],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_path
