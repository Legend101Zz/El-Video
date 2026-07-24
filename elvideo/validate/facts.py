"""Fact-safe validator: caption/overlay text must trace to transcript or allowed_facts."""

from __future__ import annotations

import re

from elvideo.edit.schema import CaptionOp, EditPlan, OverlayTextOp
from elvideo.validate import Finding


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9$%.\-]+", text.lower()))


def check_facts(plan: EditPlan, index: dict, allowed_facts: str = "") -> Finding:
    """Every content word in caption/overlay text must appear in the transcript
    or in ``allowed_facts``. Blocks invented claims, prices, and numbers.

    TODO(kimi): build the allowed vocabulary from index transcript words +
    tokens(allowed_facts). For each CaptionOp/OverlayTextOp, find tokens not in
    the allowed set (ignore a small stopword list + pure punctuation). If any
    remain, return ok=False naming the offending tokens; else ok=True.
    """
    raise NotImplementedError
