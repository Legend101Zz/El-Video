"""Fact-safe validator: caption/overlay text must trace to transcript or allowed_facts."""

from __future__ import annotations

import re

from elvideo.edit.schema import CaptionOp, EditPlan, OverlayTextOp
from elvideo.validate import Finding


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9$%.\-]+", text.lower()))


_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "was", "are", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could", "should",
    "may", "might", "can", "shall", "this", "that", "these", "those", "i", "you",
    "he", "she", "it", "we", "they", "them", "their", "there", "then", "than",
    "here", "when", "where", "why", "how", "what", "who", "which", "while", "because",
    "if", "so", "up", "out", "off", "over", "under", "again", "once", "more", "most",
    "some", "any", "all", "each", "every", "no", "not", "only", "own", "same", "such",
    "also", "just", "now", "very", "too", "about", "into", "through", "during", "before",
    "after", "above", "below", "between", "both", "few", "many", "much", "other", "new",
    "good", "best", "better", "well", "bad", "great", "first", "last", "long", "little",
    "big", "high", "low", "old", "right", "left", "next", "early", "late", "able",
    "back", "still", "even", "never", "always", "sometimes", "often", "usually",
}


def _content_tokens(text: str) -> set[str]:
    tokens = _tokens(text)
    filtered: set[str] = set()
    for tok in tokens:
        if tok in _STOPWORDS:
            continue
        # Drop tokens made purely of punctuation symbols handled by the regex.
        if re.fullmatch(r"[$%.\-]+", tok):
            continue
        filtered.add(tok)
    return filtered


def check_facts(plan: EditPlan, index: dict, allowed_facts: str = "") -> Finding:
    """Every content word in caption/overlay text must appear in the transcript
    or in ``allowed_facts``. Blocks invented claims, prices, and numbers.
    """
    allowed: set[str] = set()
    for w in index.get("words", []):
        allowed.update(_tokens(w.get("w", "")))
    allowed.update(_tokens(allowed_facts))

    offenders: list[tuple[str, set[str]]] = []
    for op in plan.ops:
        if isinstance(op, CaptionOp):
            bad = _content_tokens(op.text) - allowed
            if bad:
                offenders.append((f"caption '{op.text}'", bad))
        elif isinstance(op, OverlayTextOp):
            bad = _content_tokens(op.text) - allowed
            if bad:
                offenders.append((f"overlay '{op.text}'", bad))

    if offenders:
        details = "; ".join(f"{label}: {', '.join(sorted(bad))}" for label, bad in offenders)
        return Finding(
            validator="fact-safe",
            ok=False,
            reason=f"untraceable tokens: {details}",
        )
    return Finding(validator="fact-safe", ok=True, reason="all text traces to sources")
