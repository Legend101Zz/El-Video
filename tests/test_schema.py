"""Contract tests for the edit-plan schema. These pass against the current scaffold.

kimi: add golden-file render/index tests on a short sample clip in tests/fixtures/.
"""

import pytest

from elvideo.edit.schema import EditPlan


def test_valid_plan_parses():
    plan = EditPlan.model_validate(
        {"ops": [{"op": "keep", "t": [1.0, 2.0]}]}
    )
    assert plan.ops[0].op == "keep"


def test_end_before_start_rejected():
    with pytest.raises(ValueError):
        EditPlan.model_validate({"ops": [{"op": "cut", "t": [5.0, 5.0]}]})


def test_empty_ops_rejected():
    with pytest.raises(ValueError):
        EditPlan.model_validate({"ops": []})


def test_v2_op_rejected(tmp_path):
    p = tmp_path / "plan.json"
    p.write_text('{"ops": [{"op": "pixel_edit", "prompt": "make it snow"}]}')
    with pytest.raises(ValueError, match="reserved for v2"):
        EditPlan.load(str(p))


def test_reframe_and_music_are_v1_ops(tmp_path):
    """Both graduated from v2: the Phase 1 deliverable needs them."""
    p = tmp_path / "plan.json"
    p.write_text(
        '{"ops": [{"op": "reframe", "aspect": "9:16"},'
        ' {"op": "music", "track": "bed.mp3"}]}'
    )
    plan = EditPlan.load(str(p))
    assert [op.op for op in plan.ops] == ["reframe", "music"]


def test_caption_requires_text():
    with pytest.raises(ValueError):
        EditPlan.model_validate({"ops": [{"op": "caption", "t": [0.0, 1.0]}]})
