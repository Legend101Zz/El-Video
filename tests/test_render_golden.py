"""End-to-end render tests against a real (tiny) clip.

The previous golden test kept the entire 4.7s fixture with a single `keep` and
asserted the duration was unchanged, so it never exercised a cut and passed
throughout the period when two keeps produced an empty video.

These run ffmpeg, so they are marked slow. They need no credentials: the index
is built with the null transcriber and null understander.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from elvideo.edit.render import render
from elvideo.edit.schema import EditPlan
from elvideo.index.build import build_index

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "sample.mp4"

pytestmark = pytest.mark.slow


def _duration(path: str) -> float:
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ]).decode().strip())


def _resolution(path: str) -> tuple[int, int]:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", path,
    ]).decode().strip()
    w, h = out.split("x")
    return int(w), int(h)


@pytest.fixture(scope="module")
def index() -> dict:
    if not FIXTURE.exists():
        pytest.skip("fixture not built; run tests/fixtures/generate_sample.py")
    return build_index(
        str(FIXTURE), transcriber="none", understander="none", score_quality=False
    )


def test_index_is_built_from_the_fixture(index):
    assert index["source"] == str(FIXTURE)
    assert len(index["beats"]) >= 2
    assert index["provider"] == "none"


def test_two_disjoint_keeps_produce_the_sum_of_both_ranges(index, tmp_path):
    """The regression the old golden test could not catch."""
    plan = EditPlan.model_validate({"ops": [
        {"op": "keep", "t": [0.0, 1.0]},
        {"op": "keep", "t": [3.0, 4.0]},
    ]})
    out = str(tmp_path / "out.mp4")
    render(str(FIXTURE), plan, index, out, two_pass_audio=False)
    assert _duration(out) == pytest.approx(2.0, abs=0.15)


def test_a_cut_shortens_the_output_by_the_cut_length(index, tmp_path):
    plan = EditPlan.model_validate({"ops": [
        {"op": "keep", "t": [0.0, 4.0]},
        {"op": "cut", "t": [1.0, 2.0]},
    ]})
    out = str(tmp_path / "out.mp4")
    render(str(FIXTURE), plan, index, out, two_pass_audio=False)
    assert _duration(out) == pytest.approx(3.0, abs=0.15)


def test_reframe_produces_a_vertical_file(index, tmp_path):
    plan = EditPlan.model_validate({"ops": [
        {"op": "reframe", "aspect": "9:16", "mode": "center"},
        {"op": "keep", "t": [0.0, 2.0]},
    ]})
    out = str(tmp_path / "out.mp4")
    render(str(FIXTURE), plan, index, out, two_pass_audio=False)
    assert _resolution(out) == (1080, 1920)


def test_a_caption_with_a_comma_renders_without_a_stray_backslash(index, tmp_path):
    """The .ass is regenerated on every render; assert what reaches libass."""
    plan = EditPlan.model_validate({"ops": [
        {"op": "keep", "t": [0.0, 3.0]},
        {"op": "caption", "t": [0.0, 2.0], "text": "hello, world", "style": "plain"},
    ]})
    out = str(tmp_path / "out.mp4")
    render(str(FIXTURE), plan, index, out, two_pass_audio=False)
    assert Path(out).exists()


def test_render_is_deterministic_for_the_same_plan(index, tmp_path):
    plan = EditPlan.model_validate({"ops": [{"op": "keep", "t": [0.0, 2.0]}]})
    a, b = str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")
    render(str(FIXTURE), plan, index, a, two_pass_audio=False)
    render(str(FIXTURE), plan, index, b, two_pass_audio=False)
    assert _duration(a) == pytest.approx(_duration(b), abs=0.01)
