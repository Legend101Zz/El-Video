"""Musical keypoint detection: where a cut is allowed to land.

Three signal types, following CutClaw: downbeats (bar accents), ordinary beats,
and spectral-energy shifts. Each carries a strength so the grid builder can
prefer a bar line over a mere onset.

This is pure DSP — no model, no network, no credentials. It is the highest
quality-per-effort component in the v2 plan: CutClaw's largest single ablation
was audio context, dropping AV harmony from 86.5 to 77.2.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

import numpy as np

DEFAULT_SR = 22050

# Relative strengths. A bar line is a better cut than an off-beat onset.
STRENGTH = {"downbeat": 1.0, "beat": 0.5, "energy": 0.35}


@dataclass(frozen=True)
class Keypoint:
    t: float          # seconds
    kind: str         # "downbeat" | "beat" | "energy"
    strength: float   # 0-1, higher is a better place to cut

    def as_dict(self) -> dict:
        return {"t": round(self.t, 4), "kind": self.kind,
                "strength": round(self.strength, 4)}


def load_audio(path: str, sr: int = DEFAULT_SR) -> tuple[np.ndarray, int]:
    """Decode any ffmpeg-readable file to mono float32 at ``sr``.

    Goes through ffmpeg rather than librosa's loader so the same code path
    handles a bare music file and the audio track of a video.
    """
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path,
         "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).copy(), sr


def detect_keypoints(
    path: str,
    sr: int = DEFAULT_SR,
    beats_per_bar: int = 4,
    include_energy: bool = True,
) -> list[Keypoint]:
    """Detect beats, downbeats and energy shifts in an audio file.

    Downbeats are inferred by taking every ``beats_per_bar``-th tracked beat
    starting from the strongest onset, rather than by a trained downbeat model —
    good enough to cut on, and it keeps the dependency surface to librosa.
    """
    import librosa

    y, sr = load_audio(path, sr)
    if y.size == 0:
        return []

    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    _, beat_frames = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr, units="frames")
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)

    keypoints: list[Keypoint] = []

    if len(beat_times):
        # Anchor bars on the strongest beat so downbeats land on real accents.
        strengths = onset_env[np.clip(beat_frames, 0, len(onset_env) - 1)]
        anchor = int(np.argmax(strengths)) % beats_per_bar if beats_per_bar > 0 else 0
        for i, t in enumerate(beat_times):
            is_downbeat = beats_per_bar > 0 and (i % beats_per_bar) == anchor
            kind = "downbeat" if is_downbeat else "beat"
            keypoints.append(Keypoint(float(t), kind, STRENGTH[kind]))

    if include_energy:
        onset_frames = librosa.onset.onset_detect(
            onset_envelope=onset_env, sr=sr, units="frames", backtrack=False
        )
        beat_set = set(np.round(beat_times, 2))
        for t in librosa.frames_to_time(onset_frames, sr=sr):
            if round(float(t), 2) not in beat_set:
                keypoints.append(Keypoint(float(t), "energy", STRENGTH["energy"]))

    return merge_close(sorted(keypoints, key=lambda k: k.t))


def merge_close(keypoints: list[Keypoint], min_gap_s: float = 0.08) -> list[Keypoint]:
    """Collapse keypoints closer than the ear can distinguish, keeping the strongest."""
    out: list[Keypoint] = []
    for kp in keypoints:
        if out and kp.t - out[-1].t < min_gap_s:
            if kp.strength > out[-1].strength:
                out[-1] = kp
        else:
            out.append(kp)
    return out


def speech_keypoints(words: list[dict], min_gap_s: float = 0.08) -> list[Keypoint]:
    """Fallback grid source when there is no music: sentence ends.

    Reproduces v1 behaviour — cuts land where a thought finishes.
    """
    from elvideo.index.beats import sentence_spans

    spans = sentence_spans(words)
    kps = [Keypoint(0.0, "downbeat", STRENGTH["downbeat"])] if spans else []
    kps += [Keypoint(float(end), "downbeat", STRENGTH["downbeat"]) for _, end in spans]
    return merge_close(sorted(kps, key=lambda k: k.t), min_gap_s)
