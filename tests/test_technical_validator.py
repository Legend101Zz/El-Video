"""Technical validator.

Two problems with the original: it returned on the FIRST failure, so an agent
fixing one issue discovered the next only on the next round-trip; and the
loudness gate could not fail, because the renderer hardcoded loudnorm=I=-14 and
the validator then asserted -16..-13. A gate that cannot fail is not evidence.

Loudness is now measured on the rendered file against a delivery target that
the renderer does not set, so the check is independent.
"""

from __future__ import annotations

from elvideo.edit.schema import EditPlan
from elvideo.validate.technical import check_technical


def _findings(plan, **kwargs):
    return check_technical("out.mp4", plan, duration_probe=lambda p: 30.0, **kwargs)


def _by(findings, name):
    return [f for f in findings if f.validator == name]


def test_all_checks_report_even_when_the_first_one_fails():
    """Duration and caption dwell are both wrong; the agent should see both."""
    plan = EditPlan.model_validate({
        "target": {"duration_s": [40.0, 60.0]},
        "ops": [{"op": "caption", "t": [0.0, 0.2], "text": "too brief"}],
    })
    findings = _findings(plan, measure_lufs=lambda p: -14.0)
    failed = [f.reason for f in findings if not f.ok]
    assert any("duration" in r for r in failed)
    assert any("on-screen" in r for r in failed)


def test_duration_inside_the_target_window_passes():
    plan = EditPlan.model_validate({
        "target": {"duration_s": [25.0, 35.0]},
        "ops": [{"op": "keep", "t": [0.0, 30.0]}],
    })
    findings = _findings(plan, measure_lufs=lambda p: -14.0)
    assert all(f.ok for f in findings)


def test_loudness_outside_the_delivery_target_fails():
    """A hot mix must be caught -- this is what the old gate could never do."""
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 30.0]}]})
    findings = _findings(plan, measure_lufs=lambda p: -6.2)
    loud = _by(findings, "technical:loudness")[0]
    assert not loud.ok
    assert "-6.2" in loud.reason


def test_loudness_too_quiet_also_fails():
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 30.0]}]})
    findings = _findings(plan, measure_lufs=lambda p: -28.0)
    assert not _by(findings, "technical:loudness")[0].ok


def test_loudness_on_target_passes():
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 30.0]}]})
    findings = _findings(plan, measure_lufs=lambda p: -14.3)
    assert _by(findings, "technical:loudness")[0].ok


def test_a_failed_measurement_is_reported_rather_than_silently_passing():
    def boom(path):
        raise RuntimeError("could not parse loudnorm output")

    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 30.0]}]})
    findings = _findings(plan, measure_lufs=boom)
    assert not _by(findings, "technical:loudness")[0].ok


def test_no_target_duration_means_no_duration_check():
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 30.0]}]})
    findings = _findings(plan, measure_lufs=lambda p: -14.0)
    assert _by(findings, "technical:duration") == []


def test_every_caption_below_the_dwell_minimum_is_named():
    plan = EditPlan.model_validate({"ops": [
        {"op": "caption", "t": [0.0, 0.3], "text": "one"},
        {"op": "caption", "t": [1.0, 1.2], "text": "two"},
        {"op": "caption", "t": [2.0, 5.0], "text": "fine"},
    ]})
    findings = _findings(plan, measure_lufs=lambda p: -14.0)
    dwell = _by(findings, "technical:caption-dwell")[0]
    assert not dwell.ok
    assert "one" in dwell.reason and "two" in dwell.reason
    assert "fine" not in dwell.reason
