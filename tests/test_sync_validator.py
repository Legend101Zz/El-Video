"""The sync validator: caption text must match the words spoken in its span.

fact-safe only asks whether each word exists SOMEWHERE in the transcript, so a
caption quoting minute 6 placed over minute 1 passes it cleanly. That is the
failure that ships a client a video whose captions disagree with the audio.

Captions are pinned in source time, so the renderer knows exactly which words
each one sits over, and this check becomes possible.
"""

from __future__ import annotations

from elvideo.edit.schema import EditPlan
from elvideo.validate.sync import check_sync

INDEX = {
    "duration": 30.0,
    "beats": [
        {"id": "beat_000", "t_start": 0.0, "t_end": 15.0},
        {"id": "beat_001", "t_start": 15.0, "t_end": 30.0},
    ],
    "words": [
        {"t": 1.0, "d": 0.4, "w": "This"},
        {"t": 1.5, "d": 0.3, "w": "is"},
        {"t": 1.9, "d": 0.4, "w": "the"},
        {"t": 2.4, "d": 0.6, "w": "Tiguan."},
        {"t": 20.0, "d": 0.5, "w": "It"},
        {"t": 20.6, "d": 0.4, "w": "costs"},
        {"t": 21.1, "d": 0.9, "w": "twenty"},
        {"t": 22.1, "d": 0.9, "w": "thousand."},
    ],
}


def test_a_caption_over_its_own_words_passes():
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [1.0, 3.0], "text": "This is the Tiguan"},
    ]})
    assert check_sync(plan, INDEX).ok


def test_a_caption_quoting_a_different_part_of_the_video_fails():
    """Every word is in the transcript, so fact-safe would pass this."""
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [1.0, 3.0], "text": "It costs twenty thousand"},
    ]})
    finding = check_sync(plan, INDEX)
    assert not finding.ok
    assert "It costs twenty thousand" in finding.reason


def test_the_failure_names_what_was_actually_said_there():
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [1.0, 3.0], "text": "It costs twenty thousand"},
    ]})
    assert "Tiguan" in check_sync(plan, INDEX).reason


def test_a_partial_quote_above_the_threshold_passes():
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [1.0, 3.0], "text": "the Tiguan"},
    ]})
    assert check_sync(plan, INDEX).ok


def test_a_caption_over_silence_fails():
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [8.0, 12.0], "text": "This is the Tiguan"},
    ]})
    assert not check_sync(plan, INDEX).ok


def test_overlays_are_not_checked_because_they_are_titles_not_subtitles():
    plan = EditPlan.model_validate({"ops": [
        {"op": "overlay_text", "t": [1.0, 3.0], "text": "SUBSCRIBE NOW"},
    ]})
    assert check_sync(plan, INDEX).ok


def test_a_plan_with_no_captions_passes():
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 10.0]}]})
    assert check_sync(plan, INDEX).ok


def test_an_index_with_no_transcript_cannot_check_and_says_so():
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [1.0, 3.0], "text": "anything"},
    ]})
    finding = check_sync(plan, {"duration": 30.0, "beats": [], "words": []})
    assert finding.ok
    assert "no transcript" in finding.reason
