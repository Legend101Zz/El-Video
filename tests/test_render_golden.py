"""Golden-file render test using the generated sample clip."""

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


@pytest.fixture(scope="module")
def footage_index(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not FIXTURE.exists():
        pytest.skip("Sample fixture not built; run tests/fixtures/generate_sample.py")
    out = tmp_path_factory.mktemp("idx") / "footage_index.json"
    idx = build_index(str(FIXTURE), whisper_model="tiny", captioner="none")
    out.write_text(json.dumps(idx), encoding="utf-8")
    return out


def test_render_with_caption_and_overlay(footage_index: Path, tmp_path: Path) -> None:
    plan = EditPlan.model_validate({
        "target": {"duration_s": [2, 10]},
        "ops": [
            {"op": "keep", "t": [0.0, 4.7063]},
            {"op": "caption", "t": [0.0, 1.5], "text": "hello and welcome", "style": "kinetic"},
            {"op": "overlay_text", "t": [3.0, 4.0], "text": "50 % off", "position": "top", "style": "cta"},
        ],
    })
    with open(footage_index) as fh:
        idx = json.load(fh)
    out_path = str(tmp_path / "out.mp4")
    render(str(FIXTURE), plan, idx, out_path)

    assert Path(out_path).exists()
    duration = float(subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        out_path,
    ]).decode().strip())
    assert 4.5 < duration < 4.8


def test_index_schema_valid(footage_index: Path) -> None:
    with open(footage_index) as fh:
        idx = json.load(fh)
    assert idx["source"] == str(FIXTURE)
    assert len(idx["shots"]) >= 2
    assert all("id" in s and "transcript" in s for s in idx["shots"])
    assert len(idx["words"]) > 0
