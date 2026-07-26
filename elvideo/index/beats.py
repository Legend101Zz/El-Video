"""Beats: the editing atom.

A *shot* is a visual cut boundary. On dialogue-driven footage those boundaries
almost never coincide with sentence boundaries — measured at 91% mid-sentence
on a real 7-minute review — which makes reordering shots produce garbled
speech.

A *beat* is a span whose boundaries have been snapped to the nearest sentence
end, so every beat is a whole thought and `reorder` is safe. Where a span
contains no speech (b-roll, silent product footage) the scene cut is kept and
``speech_complete`` is False, so the same structure serves both
dialogue-driven and visual-first material.
"""

from __future__ import annotations

from typing import Any

SENTENCE_ENDINGS = (".", "?", "!")


def _sentence_end_times(words: list[dict[str, Any]]) -> list[float]:
    """End timestamps of every word that terminates a sentence."""
    return sorted(
        float(w["t"]) + float(w.get("d", 0.0))
        for w in words
        if str(w.get("w", "")).rstrip().endswith(SENTENCE_ENDINGS)
    )


def snap_boundaries(
    spans: list[tuple[float, float]],
    words: list[dict[str, Any]],
    tolerance_s: float = 1.5,
) -> list[tuple[float, float]]:
    """Move each internal span boundary to the nearest sentence end.

    Only boundaries *between* spans move; the first start and last end are
    fixed so the beat list always covers the same footage. A boundary with no
    sentence end within ``tolerance_s`` is left where it was, which is what
    keeps silent b-roll on its visual cut. Spans that collapse to zero length
    are dropped.
    """
    if not spans:
        return []
    ends = _sentence_end_times(words)
    if not ends:
        return list(spans)

    boundaries = [spans[0][0]] + [span[1] for span in spans]
    for i in range(1, len(boundaries) - 1):
        boundary = boundaries[i]
        nearest = min(ends, key=lambda e, b=boundary: abs(e - b))
        if abs(nearest - boundary) <= tolerance_s:
            boundaries[i] = nearest

    out: list[tuple[float, float]] = []
    for start, end in zip(boundaries, boundaries[1:]):
        if end > start:
            out.append((round(start, 4), round(end, 4)))
    return out


def words_in_span(words: list[dict[str, Any]], t_start: float, t_end: float) -> list[dict[str, Any]]:
    """Words whose start time falls inside [t_start, t_end)."""
    return [w for w in words if t_start <= float(w["t"]) < t_end]


def is_speech_complete(
    span: tuple[float, float],
    words: list[dict[str, Any]],
    tolerance_s: float = 0.05,
) -> bool:
    """True when the span contains speech and ends on a finished sentence.

    The final word must both terminate a sentence *and* finish before the span
    ends. A span that clips the last word mid-utterance is not complete even
    though that word carries the full stop.
    """
    inside = words_in_span(words, span[0], span[1])
    if not inside:
        return False
    last = inside[-1]
    if not str(last.get("w", "")).rstrip().endswith(SENTENCE_ENDINGS):
        return False
    last_end = float(last["t"]) + float(last.get("d", 0.0))
    return last_end <= span[1] + tolerance_s


def build_beats(
    spans: list[tuple[float, float]],
    words: list[dict[str, Any]],
    understanding: dict[int, dict[str, Any]] | None = None,
    quality_scores: dict[int, float] | None = None,
) -> list[dict[str, Any]]:
    """Assemble beat records.

    ``understanding`` maps beat index to the semantics returned by a
    ``VideoUnderstander`` (summary/visual/topics/interest/crop_center). It is
    optional: with no understander the beats still carry transcript, timing and
    ``speech_complete``, so the pipeline runs with no credentials configured.
    """
    understanding = understanding or {}
    quality_scores = quality_scores or {}

    beats: list[dict[str, Any]] = []
    for i, (t_start, t_end) in enumerate(spans):
        semantics = understanding.get(i, {})
        inside = words_in_span(words, t_start, t_end)
        beats.append({
            "id": f"beat_{i:03d}",
            "t_start": round(t_start, 4),
            "t_end": round(t_end, 4),
            "transcript": " ".join(str(w["w"]) for w in inside).strip(),
            "summary": semantics.get("summary", ""),
            "visual": semantics.get("visual", ""),
            "topics": list(semantics.get("topics", [])),
            "speech_complete": is_speech_complete((t_start, t_end), words),
            "interest": float(semantics.get("interest", 0.0)),
            "quality": float(quality_scores.get(i, 0.0)),
            "crop_center": semantics.get("crop_center"),
        })
    return beats
