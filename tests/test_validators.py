"""Unit tests for deterministic validators."""

from __future__ import annotations

from elvideo.edit.schema import EditPlan
from elvideo.validate.brand import check_brand
from elvideo.validate.facts import check_facts


def test_facts_passes_for_traced_text():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "caption", "t": [0.0, 1.0], "text": "hello world"},
            {"op": "overlay_text", "t": [1.0, 2.0], "text": "50 % off"},
        ]
    })
    index = {
        "words": [
            {"t": 0.0, "d": 0.2, "w": "hello"},
            {"t": 0.5, "d": 0.2, "w": "world"},
            {"t": 1.0, "d": 0.2, "w": "50"},
            {"t": 1.2, "d": 0.2, "w": "%"},
            {"t": 1.4, "d": 0.2, "w": "off"},
        ]
    }
    finding = check_facts(plan, index)
    assert finding.ok


def test_facts_fails_for_invented_price():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "caption", "t": [0.0, 1.0], "text": "$99 deal"},
        ]
    })
    index = {"words": [{"t": 0.0, "d": 0.2, "w": "deal"}]}
    finding = check_facts(plan, index)
    assert not finding.ok
    assert "$99" in finding.reason


def test_facts_uses_allowed_facts():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "overlay_text", "t": [0.0, 1.0], "text": "$99"},
        ]
    })
    index = {"words": []}
    finding = check_facts(plan, index, allowed_facts="$99")
    assert finding.ok


def test_brand_passes_with_no_config():
    plan = EditPlan.model_validate({
        "ops": [{"op": "caption", "t": [0.0, 1.0], "text": "hello"}]
    })
    assert check_brand(plan, None).ok


def test_brand_rejects_banned_word():
    plan = EditPlan.model_validate({
        "ops": [{"op": "overlay_text", "t": [0.0, 1.0], "text": "guaranteed cure"}]
    })
    cfg = {"banned_words": ["guaranteed", "cure"]}
    finding = check_brand(plan, cfg)
    assert not finding.ok
    assert "guaranteed" in finding.reason


def test_brand_requires_disclaimer_in_overlay():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "caption", "t": [0.0, 1.0], "text": "Results may vary"},
            {"op": "overlay_text", "t": [1.0, 2.0], "text": "Buy now"},
        ]
    })
    cfg = {"required_disclaimers": ["Results may vary"]}
    finding = check_brand(plan, cfg)
    assert not finding.ok
    assert "disclaimer" in finding.reason.lower()


def test_brand_disclaimer_in_overlay_passes():
    plan = EditPlan.model_validate({
        "ops": [
            {"op": "overlay_text", "t": [1.0, 2.0], "text": "Results may vary"},
        ]
    })
    cfg = {"required_disclaimers": ["Results may vary"]}
    assert check_brand(plan, cfg).ok
