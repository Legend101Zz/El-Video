"""Keyframe captioning. Pluggable: local moondream2 (default) or a swappable backend.

The Captioner protocol keeps the captioner behind an interface so a cloud VLM
(or kimi's own vision) can be dropped in without touching the index builder.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Captioner(Protocol):
    def caption(self, image_path: str) -> str:
        """Return a short natural-language caption for one frame."""
        ...


class MoondreamCaptioner:
    """Local, free captioner using moondream2 on CPU/MPS.

    TODO(kimi): lazy-load the model (transformers) on first call so importing
    this module stays cheap. Prompt: "Describe this video frame in one short
    sentence." Cache the model on the instance.
    """

    def __init__(self, device: str = "auto") -> None:
        self.device = device
        self._model = None

    def caption(self, image_path: str) -> str:
        raise NotImplementedError


class NullCaptioner:
    """No-op captioner (``--captioner none``): returns empty captions."""

    def caption(self, image_path: str) -> str:
        return ""


def get_captioner(name: str = "moondream") -> Captioner:
    """Factory. Extend here to register cloud VLM backends."""
    if name == "moondream":
        return MoondreamCaptioner()
    if name == "none":
        return NullCaptioner()
    raise ValueError(f"unknown captioner: {name!r}")


def extract_keyframe(video_path: str, t: float, out_path: str) -> str:
    """Extract a single representative frame at time ``t`` to ``out_path`` (PNG).

    TODO(kimi): shell out to ffmpeg: ``-ss {t} -i {video} -frames:v 1 {out}``.
    Use the shot midpoint as ``t`` in the builder. Return out_path.
    """
    raise NotImplementedError
