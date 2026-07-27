"""Caption chunking: word list -> non-overlapping caption ops in source time.

This existed only as ad-hoc code in whatever script drove the tool, and the
obvious implementation has a bug that shipped: padding each caption's end by a
fraction of a second runs it into the start of the next one, so two captions
are on screen at once. Every agent driving El-Video was reinventing this and
reintroducing the same defect.
"""

from __future__ import annotations

from itertools import pairwise

from elvideo.edit.captions import chunk_words

# "This is the new Tiguan. It costs twenty two thousand. Good value."
WORDS = [
    {"t": 0.00, "d": 0.30, "w": "This"},
    {"t": 0.35, "d": 0.20, "w": "is"},
    {"t": 0.60, "d": 0.25, "w": "the"},
    {"t": 0.90, "d": 0.30, "w": "new"},
    {"t": 1.25, "d": 0.55, "w": "Tiguan."},
    {"t": 2.10, "d": 0.25, "w": "It"},
    {"t": 2.40, "d": 0.45, "w": "costs"},
    {"t": 2.90, "d": 0.50, "w": "twenty"},
    {"t": 3.45, "d": 0.30, "w": "two"},
    {"t": 3.80, "d": 0.70, "w": "thousand."},
    {"t": 4.70, "d": 0.40, "w": "Good"},
    {"t": 5.15, "d": 0.55, "w": "value."},
]


def test_captions_never_overlap():
    """The bug that shipped: end padding ran into the next caption's start."""
    ops = chunk_words(WORDS, 0.0, 6.0)
    for a, b in pairwise(ops):
        assert a["t"][1] <= b["t"][0] + 1e-9, f"{a['text']!r} overlaps {b['text']!r}"


def test_every_caption_meets_the_minimum_dwell():
    ops = chunk_words(WORDS, 0.0, 6.0, min_dwell_s=1.0)
    for op in ops:
        assert op["t"][1] - op["t"][0] >= 1.0 - 1e-9


def test_chunks_break_at_sentence_ends():
    ops = chunk_words(WORDS, 0.0, 6.0, target_s=10.0, max_chars=999)
    assert [op["text"] for op in ops] == [
        "This is the new Tiguan.",
        "It costs twenty two thousand.",
        "Good value.",
    ]


def test_long_sentences_are_split_on_character_budget():
    # min_dwell low so the merge step does not confound the budget behaviour.
    ops = chunk_words(WORDS, 0.0, 6.0, target_s=10.0, max_chars=16, min_dwell_s=0.1)
    for op in ops:
        # A single word longer than the budget cannot be split further.
        assert len(op["text"]) <= 16 or " " not in op["text"]
    assert len(ops) > 3


def test_chunks_are_split_on_the_time_budget():
    # min_dwell low so the merge step does not undo the time split.
    ops = chunk_words(WORDS, 0.0, 6.0, target_s=1.0, max_chars=999, min_dwell_s=0.3)
    assert len(ops) > 3
    for op in ops:
        assert op["t"][1] - op["t"][0] <= 1.0 + 0.25 + 1e-9   # target + tail pad


def test_dwell_merging_overrides_the_time_budget():
    """The two interact: a 1s target cannot survive a 1s dwell floor."""
    ops = chunk_words(WORDS, 0.0, 6.0, target_s=1.0, max_chars=999, min_dwell_s=1.0)
    for op in ops:
        assert op["t"][1] - op["t"][0] >= 1.0 - 1e-9


def test_text_is_verbatim_so_fact_and_sync_gates_pass():
    """Caption text must be exactly what was said, or the gates reject it."""
    ops = chunk_words(WORDS, 0.0, 6.0)
    spoken = " ".join(w["w"] for w in WORDS)
    assert " ".join(op["text"] for op in ops) == spoken


def test_times_are_source_time_inside_the_requested_span():
    ops = chunk_words(WORDS, 2.0, 4.5)
    assert ops[0]["t"][0] >= 2.0
    assert ops[-1]["t"][1] <= 4.5 + 1e-9


def test_words_outside_the_span_are_ignored():
    ops = chunk_words(WORDS, 0.0, 2.0)
    assert "costs" not in " ".join(op["text"] for op in ops)


def test_ops_are_valid_caption_ops():
    from elvideo.edit.schema import EditPlan

    ops = chunk_words(WORDS, 0.0, 6.0)
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 6.0]}, *ops]})
    assert len(plan.ops) == len(ops) + 1


def test_empty_span_yields_no_captions():
    assert chunk_words(WORDS, 20.0, 25.0) == []


def test_a_chunk_too_short_to_meet_dwell_is_merged_not_dropped():
    """Dropping it would lose words and break the verbatim guarantee."""
    ops = chunk_words(WORDS, 0.0, 6.0, target_s=0.1, max_chars=1, min_dwell_s=1.5)
    assert " ".join(op["text"] for op in ops) == " ".join(w["w"] for w in WORDS)
    for op in ops:
        assert op["t"][1] - op["t"][0] >= 1.5 - 1e-9


def test_style_is_configurable():
    ops = chunk_words(WORDS, 0.0, 6.0, style="plain")
    assert all(op["style"] == "plain" for op in ops)
