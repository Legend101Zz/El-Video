"""Typed edit-plan (EDL) models.

This module is the CONTRACT the agent writes against. It is implemented fully
(not a stub) so the render and validate layers have a single source of truth.

An EditPlan is an ordered list of typed ops. See schemas/edit_plan.schema.json
for the JSON-Schema mirror and AGENT.md for the op reference.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

# ── shared types ─────────────────────────────────────────────────────────────

TimeRange = Annotated[
    tuple[float, float],
    Field(description="[start_s, end_s] with end > start"),
]


def _check_range(t: tuple[float, float]) -> tuple[float, float]:
    start, end = t
    if start < 0 or end < 0:
        raise ValueError(f"time range must be non-negative: {t}")
    if end <= start:
        raise ValueError(f"end must be > start: {t}")
    return t


# ── ops ──────────────────────────────────────────────────────────────────────


class KeepOp(BaseModel):
    op: Literal["keep"]
    t: TimeRange

    @model_validator(mode="after")
    def _v(self) -> KeepOp:
        _check_range(self.t)
        return self


class CutOp(BaseModel):
    op: Literal["cut"]
    t: TimeRange

    @model_validator(mode="after")
    def _v(self) -> CutOp:
        _check_range(self.t)
        return self


class ReorderOp(BaseModel):
    op: Literal["reorder"]
    order: list[str] = Field(min_length=1, description="shot ids in new order")


class RemoveSilenceOp(BaseModel):
    op: Literal["remove_silence"]
    min_gap_s: float = Field(default=0.6, gt=0)


class RemoveFillerOp(BaseModel):
    op: Literal["remove_filler"]
    words: list[str] = Field(default_factory=lambda: ["um", "uh", "like", "you know"])


class CaptionOp(BaseModel):
    op: Literal["caption"]
    t: TimeRange
    text: str = Field(min_length=1)
    style: Literal["kinetic", "plain"] = "kinetic"

    @model_validator(mode="after")
    def _v(self) -> CaptionOp:
        _check_range(self.t)
        return self


class OverlayTextOp(BaseModel):
    op: Literal["overlay_text"]
    t: TimeRange
    text: str = Field(min_length=1)
    position: Literal["top", "center", "bottom"] = "bottom"
    style: Literal["title", "cta", "plain"] = "plain"

    @model_validator(mode="after")
    def _v(self) -> OverlayTextOp:
        _check_range(self.t)
        return self


class ReframeOp(BaseModel):
    """Reframe the output to a social aspect ratio.

    ``mode="subject"`` uses each beat's ``crop_center`` from the index;
    ``mode="center"`` ignores it and crops centrally.
    """

    op: Literal["reframe"]
    aspect: Literal["9:16", "1:1", "4:5", "16:9"] = "9:16"
    mode: Literal["subject", "center"] = "subject"


class MusicOp(BaseModel):
    """Lay a music bed under the dialogue.

    Use licensed or royalty-free tracks only — client videos are published.
    """

    op: Literal["music"]
    track: str = Field(min_length=1, description="path to an audio file")
    gain_db: float = Field(default=-18.0, le=0.0, description="bed level, dB relative")
    duck: bool = Field(default=True, description="sidechain-duck the bed under speech")


Op = Annotated[
    KeepOp | CutOp | ReorderOp | RemoveSilenceOp | RemoveFillerOp | CaptionOp
    | OverlayTextOp | ReframeOp | MusicOp,
    Field(discriminator="op"),
]

# v2 op names reserved so plans stay forward-compatible; emitting them is an error in v1.
# `reframe` and `music` graduated to v1: the Phase 1 deliverable is a vertical
# clip with a music bed, so neither can wait.
RESERVED_V2_OPS = frozenset(
    {"duck", "broll", "image_insert", "brand_overlay", "pixel_edit"}
)


class Target(BaseModel):
    duration_s: tuple[float, float] | None = Field(
        default=None, description="[min, max] target output duration window"
    )


class EditPlan(BaseModel):
    target: Target = Field(default_factory=Target)
    ops: list[Op] = Field(min_length=1)

    @classmethod
    def load(cls, path: str) -> EditPlan:
        """Load and validate an edit-plan JSON file. Raises on invalid plans."""
        import json

        with open(path) as fh:
            raw = json.load(fh)
        for o in raw.get("ops", []):
            if isinstance(o, dict) and o.get("op") in RESERVED_V2_OPS:
                raise ValueError(f"op '{o['op']}' is reserved for v2 and not supported yet")
        return cls.model_validate(raw)
