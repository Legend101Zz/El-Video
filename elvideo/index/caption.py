"""Keyframe captioning. Pluggable: local moondream2 (default) or a swappable backend.

The Captioner protocol keeps the captioner behind an interface so a cloud VLM
(or kimi's own vision) can be dropped in without touching the index builder.
"""

from __future__ import annotations

import os
import subprocess
from typing import Protocol, runtime_checkable


@runtime_checkable
class Captioner(Protocol):
    def caption(self, image_path: str) -> str:
        """Return a short natural-language caption for one frame."""
        ...


class MoondreamCaptioner:
    """Local, free captioner using moondream2 on CPU/MPS.

    The model and tokenizer are lazy-loaded on the first ``caption()`` call so
    importing this module does not pull in torch/transformers.
    """

    PROMPT = "Describe this video frame in one short sentence."

    def __init__(self, device: str = "auto") -> None:
        self.device = device
        self._model = None
        self._tokenizer = None

    def _load(self):
        if self._model is not None:
            return
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        # Accept the user's Hugging Face token whether they named it HF or HF_TOKEN.
        if "HF" in os.environ and "HF_TOKEN" not in os.environ:
            os.environ["HF_TOKEN"] = os.environ["HF"]

        device = self.device
        if device == "auto":
            device = "mps" if torch.backends.mps.is_available() else "cpu"

        kwargs = {"trust_remote_code": True}
        if device == "mps":
            kwargs["dtype"] = torch.float16

        model = AutoModelForCausalLM.from_pretrained(
            "vikhyatk/moondream2",
            **kwargs,
        )
        self._model = model.to(device)
        self._tokenizer = AutoTokenizer.from_pretrained(
            "vikhyatk/moondream2",
            trust_remote_code=True,
        )
        self.device = device

    def caption(self, image_path: str) -> str:
        from PIL import Image

        self._load()
        image = Image.open(image_path).convert("RGB")
        enc_image = self._model.encode_image(image)
        answer = self._model.answer_question(
            enc_image,
            self.PROMPT,
            self._tokenizer,
        )
        return answer.strip().rstrip(".").lower()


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
    """Extract a single representative frame at time ``t`` to ``out_path`` (PNG)."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", str(t),
            "-i", video_path,
            "-frames:v", "1",
            "-q:v", "2",
            out_path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out_path
