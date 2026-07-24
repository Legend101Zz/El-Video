"""Local transcription via faster-whisper with word-level timestamps."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Word:
    t: float   # start (s)
    d: float   # duration (s)
    w: str     # word text


def transcribe(video_path: str, model: str = "small") -> list[Word]:
    """Transcribe audio to a flat word-level list.

    TODO(kimi): use faster_whisper.WhisperModel(model, device="auto",
    compute_type="int8"). Call model.transcribe(video_path, word_timestamps=True)
    and flatten segments -> words. d = word.end - word.start. Lowercase-normalise
    a copy for filler matching but keep original casing in ``w``.
    """
    raise NotImplementedError


def words_in_range(words: list[Word], t_start: float, t_end: float) -> str:
    """Join the words whose start time falls within [t_start, t_end) into a string.

    Used to attach a transcript to each shot. Deterministic; implement now.
    """
    return " ".join(x.w for x in words if t_start <= x.t < t_end).strip()
