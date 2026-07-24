"""Typed edit-plan (EDL) models.

This module is the CONTRACT the agent writes against. It is implemented fully
(not a stub) so the render and validate layers have a single source of truth.

An EditPlan is an ordered list of typed ops. See schemas/edit_plan.schema.json
for the JSON-Schema mirror and AGENT.md for the op reference.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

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
    def _v(self) -> "KeepOp":
        _check_range(self.t)
        return self


class CutOp(BaseModel):
    op: Literal["cut"]
    t: TimeRange

    @model_validator(mode="after")
    def _v(self) -> "CutOp":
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
    def _v(self) -> "CaptionOp":
        _check_range(self.t)
        return self


class OverlayTextOp(BaseModel):
    op: Literal["overlay_text"]
    t: TimeRange
    text: str = Field(min_length=1)
    position: Literal["top", "center", "bottom"] = "bottom"
    style: Literal["title", "cta", "plain"] = "plain"

    @model_validator(mode="after")
    def _v(self) -> "OverlayTextOp":
        _check_range(self.t)
        return self


Op = Annotated[
    Union[
        KeepOp,
        CutOp,
        ReorderOp,
        RemoveSilenceOp,
        RemoveFillerOp,
        CaptionOp,
        OverlayTextOp,
    ],
    Field(discriminator="op"),
]

# v2 op names reserved so plans stay forward-compatible; emitting them is an error in v1.
RESERVED_V2_OPS = frozenset(
    {"reframe", "music", "duck", "broll", "image_insert", "brand_overlay", "pixel_edit"}
)


class Target(BaseModel):
    duration_s: tuple[float, float] | None = Field(
        default=None, description="[min, max] target output duration window"
    )


class EditPlan(BaseModel):
    target: Target = Field(default_factory=Target)
    ops: list[Op] = Field(min_length=1)

    @classmethod
    def load(cls, path: str) -> "EditPlan":
        """Load and validate an edit-plan JSON file. Raises on invalid plans."""
        import json

        with open(path) as fh:
            raw = json.load(fh)
        for o in raw.get("ops", []):
            if isinstance(o, dict) and o.get("op") in RESERVED_V2_OPS:
                raise ValueError(f"op '{o['op']}' is reserved for v2 and not supported yet")
        return cls.model_validate(raw)
