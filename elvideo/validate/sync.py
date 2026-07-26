"""Sync validator: a caption must match the words spoken underneath it.

fact-safe asks only whether each word appears somewhere in the transcript, so a
caption lifted from minute six and placed over minute one passes it. Since
captions are pinned in SOURCE time, the words a caption sits over are known
exactly, and the stronger check is available.

Deterministic; no LLM.
"""

from __future__ import annotations

import re

from elvideo.edit.schema import CaptionOp, EditPlan
from elvideo.validate import Finding

# Below this share of caption words present in the spoken span, the caption is
# not describing what is being said there.
DEFAULT_THRESHOLD = 0.6


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9£$%]+", text.lower())


def _spoken_between(words: list[dict], t0: float, t1: float) -> list[dict]:
    return [w for w in words if t0 <= float(w["t"]) < t1]


def check_sync(
    plan: EditPlan,
    index: dict,
    threshold: float = DEFAULT_THRESHOLD,
) -> Finding:
    """Every caption's words must mostly appear in the speech it covers."""
    words = index.get("words", [])
    if not words:
        return Finding(
            validator="sync",
            ok=True,
            reason="no transcript in the index; caption timing not checked",
        )

    offenders: list[str] = []
    for op in plan.ops:
        if not isinstance(op, CaptionOp):
            continue
        caption_tokens = _tokens(op.text)
        if not caption_tokens:
            continue
        spoken = _spoken_between(words, op.t[0], op.t[1])
        spoken_tokens = set()
        for w in spoken:
            spoken_tokens.update(_tokens(str(w["w"])))

        hits = sum(1 for tok in caption_tokens if tok in spoken_tokens)
        ratio = hits / len(caption_tokens)
        if ratio < threshold:
            said = " ".join(str(w["w"]) for w in spoken) or "(silence)"
            offenders.append(
                f"caption '{op.text}' at {op.t[0]}-{op.t[1]}s covers: {said!r} "
                f"({ratio:.0%} match)"
            )

    if offenders:
        return Finding(
            validator="sync",
            ok=False,
            reason="caption does not match the speech underneath it: "
                   + "; ".join(offenders),
        )
    return Finding(validator="sync", ok=True, reason="captions match their audio")
