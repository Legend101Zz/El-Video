"""Video understanding. Pluggable: Gemini (default) or none.

The understander watches the footage once and returns, per beat, what it is
about, what is visible, how clip-worthy it is, and where the subject sits. It
sits behind a protocol so no part of the pipeline depends on a specific
provider, and so the whole pipeline runs offline via ``NullUnderstander``.

Nothing heavy runs locally. The previous implementation captioned one keyframe
per shot with a local 3.7GB VLM; on a 7-minute video with 117 shots that had
not finished after 12 minutes.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol, runtime_checkable

Span = tuple[float, float]

PROMPT = """You are indexing raw footage for a short-form video editor.

You will be given a video and a list of numbered beats, each a time range in
seconds. For EVERY beat return an object with:
  index        the beat number, exactly as given
  summary      one short sentence: what happens in this beat
  visual       one short sentence: what is visible (subject, setting, framing)
  topics       2-4 lowercase keyword tags
  interest     0.0-1.0, how well this beat would work as part of a short clip
               (a clear statement, a reveal, a strong visual moment score high;
               filler, hesitation, and repeated b-roll score low)
  crop_center  [x, y] normalised 0-1 centre of the main subject, for reframing
               to vertical. Use [0.5, 0.5] if there is no clear subject.

Return ONLY JSON of the form {"beats": [...]}. Do not invent beats. Do not
describe anything you cannot see.
"""


@runtime_checkable
class VideoUnderstander(Protocol):
    def understand(self, video_path: str, spans: list[Span]) -> dict[int, dict[str, Any]]:
        """Return semantics keyed by beat index. Missing keys are allowed."""
        ...


def _clamp(value: Any, lo: float, hi: float, default: float = 0.0) -> float:
    try:
        return max(lo, min(hi, float(value)))
    except (TypeError, ValueError):
        return default


def _clean_crop_center(value: Any) -> list[float] | None:
    """Accept only a normalised [x, y] inside the frame; otherwise None.

    A crop centre outside [0,1] would push the reframe window off the frame,
    so a bad value must degrade to "no opinion" rather than be trusted.
    """
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        return None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        return None
    return [x, y]


def _clean_topics(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return []


def parse_understanding(payload: dict[str, Any], n_beats: int) -> dict[int, dict[str, Any]]:
    """Map a provider response onto beat indices, discarding anything unusable.

    Indices outside the known beat range are dropped rather than creating
    beats, and out-of-range scores are clamped, so a malformed or hallucinated
    response degrades the index instead of corrupting the render.
    """
    out: dict[int, dict[str, Any]] = {}
    for entry in payload.get("beats", []) or []:
        if not isinstance(entry, dict):
            continue
        try:
            index = int(entry["index"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= index < n_beats:
            continue
        out[index] = {
            "summary": str(entry.get("summary", "") or ""),
            "visual": str(entry.get("visual", "") or ""),
            "topics": _clean_topics(entry.get("topics")),
            "interest": _clamp(entry.get("interest", 0.0), 0.0, 1.0),
            "crop_center": _clean_crop_center(entry.get("crop_center")),
        }
    return out


class NullUnderstander:
    """No semantics. Beats keep transcript, timing and speech_complete.

    This is the offline path and the failure path: if a Gemini call errors
    mid-job the index is still usable, just less informed.
    """

    name = "none"

    def understand(self, video_path: str, spans: list[Span]) -> dict[int, dict[str, Any]]:
        return {}


class GeminiUnderstander:
    """Gemini via Vertex AI (preferred) or the Gemini Developer API.

    Vertex is the default because the XPRIZE submission requires a Google Cloud
    product, and Vertex is unambiguously one.
    """

    name = "gemini"

    def __init__(
        self,
        model: str = "gemini-3-pro",
        project: str | None = None,
        location: str = "us-central1",
        use_vertex: bool | None = None,
    ) -> None:
        self.model = model
        self.project = project or os.environ.get("GOOGLE_CLOUD_PROJECT")
        self.location = location or os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
        if use_vertex is None:
            use_vertex = bool(self.project)
        self.use_vertex = use_vertex
        self._client = None

    def _load(self):
        if self._client is not None:
            return self._client
        try:
            from google import genai
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise RuntimeError(
                "google-genai is not installed. Install the 'gemini' extra: "
                "pip install -e '.[gemini]'"
            ) from exc

        if self.use_vertex:
            if not self.project:
                raise RuntimeError(
                    "Vertex requires a project. Set GOOGLE_CLOUD_PROJECT or pass project=."
                )
            self._client = genai.Client(
                vertexai=True, project=self.project, location=self.location
            )
        else:
            if not os.environ.get("GEMINI_API_KEY"):
                raise RuntimeError(
                    "No credentials. Set GOOGLE_CLOUD_PROJECT for Vertex, or "
                    "GEMINI_API_KEY for the Gemini Developer API."
                )
            self._client = genai.Client()
        return self._client

    def _beat_manifest(self, spans: list[Span]) -> str:
        return "\n".join(
            f"{i}: {a:.2f}-{b:.2f}s" for i, (a, b) in enumerate(spans)
        )

    def understand(self, video_path: str, spans: list[Span]) -> dict[int, dict[str, Any]]:
        client = self._load()
        uploaded = client.files.upload(file=video_path)
        response = client.models.generate_content(
            model=self.model,
            contents=[uploaded, PROMPT, self._beat_manifest(spans)],
            config={"response_mime_type": "application/json"},
        )
        try:
            payload = json.loads(response.text)
        except (json.JSONDecodeError, AttributeError, TypeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        return parse_understanding(payload, n_beats=len(spans))


def get_understander(name: str = "gemini", **kwargs: Any) -> VideoUnderstander:
    """Factory. Register additional providers here."""
    if name in ("none", "null"):
        return NullUnderstander()
    if name == "gemini":
        return GeminiUnderstander(**kwargs)
    raise ValueError(f"unknown understander: {name!r}")
