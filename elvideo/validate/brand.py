"""Brand-safe validator: banned words + required disclaimers. Config from brand.yaml."""

from __future__ import annotations

from elvideo.edit.schema import EditPlan
from elvideo.validate import Finding


def check_brand(plan: EditPlan, brand_config: dict | None = None) -> Finding:
    """Reject banned words in overlay/caption text; require any mandated disclaimer.

    brand_config (from brand.yaml), e.g.:
        {"banned_words": ["guaranteed", "cure"],
         "required_disclaimers": ["Results may vary"]}

    TODO(kimi): scan all caption/overlay text (case-insensitive) for banned
    words -> ok=False naming them. If required_disclaimers is set, at least one
    overlay must contain each -> else ok=False. Empty/None config => ok=True.
    """
    raise NotImplementedError
