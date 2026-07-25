"""Brand-safe validator: banned words + required disclaimers. Config from brand.yaml."""

from __future__ import annotations

from elvideo.edit.schema import CaptionOp, EditPlan, OverlayTextOp
from elvideo.validate import Finding


def check_brand(plan: EditPlan, brand_config: dict | None = None) -> Finding:
    """Reject banned words in overlay/caption text; require any mandated disclaimer.

    brand_config (from brand.yaml), e.g.:
        {"banned_words": ["guaranteed", "cure"],
         "required_disclaimers": ["Results may vary"]}
    """
    if not brand_config:
        return Finding(validator="brand-safe", ok=True, reason="no brand config")

    banned = [w.lower() for w in brand_config.get("banned_words", [])]
    required = brand_config.get("required_disclaimers", [])

    all_texts: list[str] = []
    overlay_texts: list[str] = []
    for op in plan.ops:
        if isinstance(op, (CaptionOp, OverlayTextOp)):
            all_texts.append(op.text.lower())
            if isinstance(op, OverlayTextOp):
                overlay_texts.append(op.text.lower())

    found_banned = [w for w in banned if any(w in t for t in all_texts)]
    if found_banned:
        return Finding(
            validator="brand-safe",
            ok=False,
            reason=f"banned words found: {', '.join(found_banned)}",
        )

    missing = [
        d for d in required
        if not any(d.lower() in t for t in overlay_texts)
    ]
    if missing:
        return Finding(
            validator="brand-safe",
            ok=False,
            reason=f"missing required disclaimer(s): {', '.join(missing)}",
        )

    return Finding(validator="brand-safe", ok=True, reason="brand safe")
