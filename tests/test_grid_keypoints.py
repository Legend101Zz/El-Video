"""Keypoint detection against a click track with known ground truth.

A synthesised click track is the only way to test beat detection honestly: we
know exactly where the beats are, so "did it find them within 0.1s" is a real
assertion rather than a plausibility check.

0.1s is the tolerance CutClaw uses for a cut to read as on-beat.
"""

from __future__ import annotations

import numpy as np
import pytest

from elvideo.grid.keypoints import (
    Keypoint,
    detect_keypoints,
    load_audio,
    merge_close,
    speech_keypoints,
)
from elvideo.grid.slots import ALIGNMENT_TOLERANCE_S, grid_alignment_error, grid_from_music

SR = 22050
# 137 BPM deliberately: the beat period (0.4380s) does not divide the 5.0s
# max slot length, so a boundary forced at max_slot_s lands ~0.18s off the
# nearest beat -- outside tolerance. At a round tempo like 120 BPM the forced
# cut coincides with a beat and the alignment tests pass without testing
# anything. Found by mutation testing.
BPM = 137.0
BEAT_S = 60.0 / BPM          # 0.4380s
BEATS_PER_BAR = 4


def _write_click_track(path, duration=24.0, bpm=BPM, sr=SR, beats_per_bar=BEATS_PER_BAR):
    """Accented click track. Bar-one clicks are louder and lower-pitched."""
    import soundfile as sf

    y = np.zeros(int(duration * sr), dtype=np.float32)
    beat_s = 60.0 / bpm
    n = 0
    t = 0.0
    while t < duration - 0.05:
        downbeat = (n % beats_per_bar) == 0
        freq = 1200.0 if downbeat else 2400.0
        amp = 1.0 if downbeat else 0.55
        length = int(0.04 * sr)
        idx = np.arange(length)
        burst = amp * np.sin(2 * np.pi * freq * idx / sr) * np.exp(-idx / (0.006 * sr))
        start = int(t * sr)
        y[start:start + length] += burst.astype(np.float32)
        t += beat_s
        n += 1
    sf.write(str(path), y, sr)
    return [round(i * beat_s, 4) for i in range(n)]


@pytest.fixture(scope="module")
def click(tmp_path_factory):
    path = tmp_path_factory.mktemp("audio") / "click.wav"
    truth = _write_click_track(path)
    return str(path), truth


@pytest.fixture(scope="module")
def tileable_click(tmp_path_factory):
    """120 BPM over 24s: bar = 2.0s, so 24s is exactly 12 bars.

    A 2-bar slot (4.0s) is both inside [3, 5] and divides the duration evenly,
    so EVERY boundary can be a downbeat. At 137 BPM that is arithmetically
    impossible (24s is 13.7 bars), which is why downbeat preference and
    alignment need separate fixtures.
    """
    path = tmp_path_factory.mktemp("audio") / "click120.wav"
    truth = _write_click_track(path, duration=24.0, bpm=120.0)
    return str(path), truth


pytestmark = pytest.mark.slow


# ── pure helpers (no audio) ──────────────────────────────────────────────────

def test_merge_close_keeps_the_stronger_of_two_adjacent_keypoints():
    merged = merge_close([
        Keypoint(1.00, "energy", 0.35),
        Keypoint(1.02, "downbeat", 1.0),
    ], min_gap_s=0.08)
    assert len(merged) == 1
    assert merged[0].kind == "downbeat"


def test_merge_close_leaves_well_separated_keypoints_alone():
    merged = merge_close([Keypoint(1.0, "beat", 0.5), Keypoint(2.0, "beat", 0.5)])
    assert len(merged) == 2


def test_speech_keypoints_mark_sentence_ends():
    words = [
        {"t": 0.0, "d": 0.4, "w": "Hello"},
        {"t": 0.5, "d": 0.5, "w": "world."},
        {"t": 1.5, "d": 0.3, "w": "Again."},
    ]
    times = [k.t for k in speech_keypoints(words)]
    assert 1.0 in times and 1.8 in times


# ── detection against ground truth ───────────────────────────────────────────

def test_audio_loads_as_mono_float32(click):
    path, _ = click
    y, sr = load_audio(path)
    assert sr == SR
    assert y.dtype == np.float32
    assert y.ndim == 1


def test_every_true_beat_is_detected_within_tolerance(click):
    path, truth = click
    found = [k.t for k in detect_keypoints(path)]
    assert found, "no keypoints detected at all"
    missed = [t for t in truth if min(abs(t - f) for f in found) > ALIGNMENT_TOLERANCE_S]
    assert len(missed) / len(truth) < 0.1, f"missed {len(missed)}/{len(truth)} beats"


def test_detected_beat_spacing_matches_the_tempo(click):
    path, _ = click
    beats = sorted(k.t for k in detect_keypoints(path) if k.kind in ("beat", "downbeat"))
    gaps = np.diff(beats)
    assert np.median(gaps) == pytest.approx(BEAT_S, abs=0.05)


def test_downbeats_are_spaced_one_bar_apart(click):
    path, _ = click
    downbeats = sorted(k.t for k in detect_keypoints(path) if k.kind == "downbeat")
    assert len(downbeats) >= 4
    gaps = np.diff(downbeats)
    assert np.median(gaps) == pytest.approx(BEAT_S * BEATS_PER_BAR, abs=0.1)


def test_downbeats_are_stronger_than_ordinary_beats(click):
    path, _ = click
    kps = detect_keypoints(path)
    downbeat = next(k for k in kps if k.kind == "downbeat")
    beat = next(k for k in kps if k.kind == "beat")
    assert downbeat.strength > beat.strength


# ── the requirement that matters ─────────────────────────────────────────────

def test_grid_cuts_land_on_the_beat_within_tolerance(click):
    """Definition of done for the music grid."""
    path, _ = click
    slots, keypoints = grid_from_music(path, duration=24.0)
    assert len(slots) >= 4
    assert grid_alignment_error(slots, keypoints) <= ALIGNMENT_TOLERANCE_S


def test_grid_cuts_land_on_the_true_beats_not_just_detected_ones(click):
    """Aligning to our own detections would be circular; check against truth."""
    path, truth = click
    slots, _ = grid_from_music(path, duration=24.0)
    for slot in slots[1:]:
        assert min(abs(slot.t_start - t) for t in truth) <= ALIGNMENT_TOLERANCE_S


def test_grid_prefers_downbeats_when_bar_tiling_is_possible(tileable_click):
    path, _ = tileable_click
    slots, _ = grid_from_music(path, duration=24.0)
    internal = slots[1:-1]
    assert internal, "expected internal boundaries"
    on_downbeat = sum(1 for s in internal if s.kind == "downbeat")
    assert on_downbeat == len(internal), [s.kind for s in internal]


def test_bar_tileable_music_yields_whole_bar_slots(tileable_click):
    """4.0s slots = 2 bars at 120 BPM."""
    path, _ = tileable_click
    slots, _ = grid_from_music(path, duration=24.0)
    for s in slots:
        assert s.duration == pytest.approx(4.0, abs=0.12)
