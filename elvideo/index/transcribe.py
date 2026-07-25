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

    Uses faster_whisper locally with word-level timestamps. Word casing is kept
    as spoken; callers lowercase for filler matching when needed.
    """
    from faster_whisper import WhisperModel

    whisper = WhisperModel(model, device="auto", compute_type="int8")
    segments, _ = whisper.transcribe(video_path, word_timestamps=True)
    words: list[Word] = []
    for seg in segments:
        for w in seg.words:
            words.append(Word(t=w.start, d=w.end - w.start, w=w.word.strip()))
    return words


def words_in_range(words: list[Word], t_start: float, t_end: float) -> str:
    """Join the words whose start time falls within [t_start, t_end) into a string.

    Used to attach a transcript to each shot. Deterministic; implement now.
    """
    return " ".join(x.w for x in words if t_start <= x.t < t_end).strip()
