"""Turn a word-level transcript into caption ops.

Exists because every agent driving El-Video was writing this by hand and
reintroducing the same defect: padding each caption's end runs it into the next
caption's start, so two are on screen at once.

Two guarantees the hand-rolled versions did not make:

* **No overlap.** A caption's end is clamped to the next caption's start.
* **Verbatim text.** Chunks concatenate back to exactly what was said, so
  ``fact-safe`` and ``sync`` both pass. Chunks below the dwell minimum are
  merged into their neighbour rather than dropped, because dropping loses words.
"""

from __future__ import annotations

from typing import Any

SENTENCE_ENDINGS = (".", "?", "!")

TARGET_S = 3.0        # preferred caption duration
MAX_CHARS = 64        # before wrapping makes it a wall of text
MIN_DWELL_S = 1.0     # matches the technical validator's floor
TAIL_PAD_S = 0.25     # hold after the last word, clamped against the next chunk


def _groups(
    words: list[dict[str, Any]],
    target_s: float,
    max_chars: int,
) -> list[list[dict[str, Any]]]:
    """Split words into display groups on sentence, time and character budgets."""
    out: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for word in words:
        if current:
            # Close the group BEFORE adding a word that would blow the budget,
            # otherwise every chunk overshoots by one word.
            would_be = len(" ".join(str(w["w"]) for w in [*current, word]))
            span = word["t"] + word.get("d", 0.0) - current[0]["t"]
            if would_be > max_chars or span > target_s:
                out.append(current)
                current = []
        current.append(word)
        if str(word["w"]).rstrip().endswith(SENTENCE_ENDINGS):
            out.append(current)
            current = []
    if current:
        out.append(current)
    return out


def _merge_short(
    groups: list[list[dict[str, Any]]],
    min_dwell_s: float,
    span_end: float,
) -> list[list[dict[str, Any]]]:
    """Merge groups that cannot meet the dwell minimum into their neighbour.

    Merging rather than dropping keeps the concatenated text verbatim, which is
    what lets the fact-safe and sync gates pass.
    """
    if not groups:
        return []
    merged = [list(groups[0])]
    for group in groups[1:]:
        prev = merged[-1]
        prev_span = min(prev[-1]["t"] + prev[-1].get("d", 0.0), span_end) - prev[0]["t"]
        if prev_span < min_dwell_s:
            prev.extend(group)
        else:
            merged.append(list(group))

    # The final group may still be short; fold it back.
    while len(merged) > 1:
        last = merged[-1]
        span = min(last[-1]["t"] + last[-1].get("d", 0.0), span_end) - last[0]["t"]
        if span >= min_dwell_s:
            break
        merged[-2].extend(merged.pop())
    return merged


def chunk_words(
    words: list[dict[str, Any]],
    t_start: float,
    t_end: float,
    target_s: float = TARGET_S,
    max_chars: int = MAX_CHARS,
    min_dwell_s: float = MIN_DWELL_S,
    style: str = "kinetic",
) -> list[dict[str, Any]]:
    """Build non-overlapping ``caption`` ops for the words inside [t_start, t_end).

    Times are SOURCE time, as every El-Video plan requires — the renderer maps
    them onto the output timeline itself.
    """
    inside = [w for w in words if t_start <= float(w["t"]) < t_end]
    if not inside:
        return []

    groups = _merge_short(_groups(inside, target_s, max_chars), min_dwell_s, t_end)

    ops: list[dict[str, Any]] = []
    for i, group in enumerate(groups):
        start = float(group[0]["t"])
        last_end = float(group[-1]["t"]) + float(group[-1].get("d", 0.0))
        # Clamp the tail against the next group's start — this is the overlap fix.
        hard_stop = float(groups[i + 1][0]["t"]) if i + 1 < len(groups) else t_end
        end = min(last_end + TAIL_PAD_S, hard_stop, t_end)
        if end <= start:
            continue
        ops.append({
            "op": "caption",
            "t": [round(start, 3), round(end, 3)],
            "text": " ".join(str(w["w"]) for w in group),
            "style": style,
        })
    return ops
