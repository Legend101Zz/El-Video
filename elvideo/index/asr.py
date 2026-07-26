"""Speech-to-text with word-level timestamps.

Word-level timing drives three things: snapping beats to sentence ends, timing
captions, and tracing caption text back to what was actually said. Gemini's
timestamps are too coarse for that, so ASR stays a separate step.

faster-whisper runs locally (~500MB, CPU, 3m43s for a 7-minute video) and is
the default. ``ChirpTranscriber`` is the seam for moving it to Google
Speech-to-Text later.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass
class Word:
    t: float   # start (s)
    d: float   # duration (s)
    w: str     # word text, casing as spoken

    def as_dict(self) -> dict[str, Any]:
        return {"t": round(self.t, 4), "d": round(self.d, 4), "w": self.w}


def words_to_dicts(words: list[Word]) -> list[dict[str, Any]]:
    """Serialise for the index, rounded so JSON output is stable run to run."""
    return [w.as_dict() for w in words]


@runtime_checkable
class Transcriber(Protocol):
    def transcribe(self, video_path: str) -> list[Word]:
        """Return a flat, time-ordered word list."""
        ...


class FasterWhisperTranscriber:
    """Local transcription. Default."""

    name = "faster-whisper"

    def __init__(self, model: str = "small", device: str = "auto",
                 compute_type: str = "int8") -> None:
        self.model = model
        self.device = device
        self.compute_type = compute_type

    def transcribe(self, video_path: str) -> list[Word]:
        from faster_whisper import WhisperModel

        whisper = WhisperModel(self.model, device=self.device,
                               compute_type=self.compute_type)
        segments, _ = whisper.transcribe(video_path, word_timestamps=True)
        words: list[Word] = []
        for seg in segments:
            for w in seg.words or []:
                words.append(Word(t=w.start, d=w.end - w.start, w=w.word.strip()))
        return words


class ChirpTranscriber:
    """Google Speech-to-Text (Chirp). Seam only — not wired up yet."""

    name = "chirp"

    def transcribe(self, video_path: str) -> list[Word]:
        raise NotImplementedError(
            "ChirpTranscriber is a placeholder. Use --transcriber faster-whisper."
        )


class NullTranscriber:
    """No transcript. Beats fall back to scene cuts; captions cannot be traced."""

    name = "none"

    def transcribe(self, video_path: str) -> list[Word]:
        return []


def get_transcriber(name: str = "faster-whisper", **kwargs: Any) -> Transcriber:
    """Factory. Register additional providers here."""
    if name in ("none", "null"):
        return NullTranscriber()
    if name in ("faster-whisper", "whisper"):
        return FasterWhisperTranscriber(**kwargs)
    if name == "chirp":
        return ChirpTranscriber()
    raise ValueError(f"unknown transcriber: {name!r}")
