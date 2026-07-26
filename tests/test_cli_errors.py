"""The CLI is an agent surface: bad input must produce one readable line.

Regression origin: an unrenderable plan raised a bare ValueError, so the agent
driving the tool got a 12-line Python traceback with the actual reason on the
last line. The fix-loop in AGENT.md step 6 depends on being able to read the
failure.
"""

from __future__ import annotations

import json

import pytest

from elvideo.cli import main

INDEX = {
    "duration": 20.0,
    "beats": [
        {"id": "beat_000", "t_start": 0.0, "t_end": 8.0, "transcript": "", "caption": ""},
        {"id": "beat_001", "t_start": 8.0, "t_end": 20.0, "transcript": "", "caption": ""},
    ],
    "words": [],
}


@pytest.fixture
def paths(tmp_path):
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps(INDEX))
    return tmp_path, index_path


def test_unrenderable_plan_exits_nonzero_without_a_traceback(paths, capsys):
    tmp_path, index_path = paths
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({"ops": [{"op": "keep", "t": [100.0, 110.0]}]}))

    rc = main([
        "render", str(tmp_path / "in.mp4"), str(plan_path),
        "-i", str(index_path), "-o", str(tmp_path / "out.mp4"),
    ])

    captured = capsys.readouterr()
    assert rc == 1
    assert "Traceback" not in captured.err
    assert "PLAN ERROR" in captured.err
    assert "keep ops [100.0, 110.0]" in captured.err


def test_invalid_plan_schema_is_reported_as_one_line(paths, capsys):
    tmp_path, index_path = paths
    plan_path = tmp_path / "plan.json"
    # end <= start is rejected by the schema
    plan_path.write_text(json.dumps({"ops": [{"op": "keep", "t": [5.0, 5.0]}]}))

    rc = main([
        "render", str(tmp_path / "in.mp4"), str(plan_path),
        "-i", str(index_path), "-o", str(tmp_path / "out.mp4"),
    ])

    captured = capsys.readouterr()
    assert rc == 1
    assert "Traceback" not in captured.err
    assert "PLAN ERROR" in captured.err


def test_reserved_v2_op_is_reported_as_one_line(paths, capsys):
    tmp_path, index_path = paths
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({"ops": [{"op": "pixel_edit", "t": [0.0, 1.0]}]}))

    rc = main([
        "render", str(tmp_path / "in.mp4"), str(plan_path),
        "-i", str(index_path), "-o", str(tmp_path / "out.mp4"),
    ])

    captured = capsys.readouterr()
    assert rc == 1
    assert "Traceback" not in captured.err
    assert "pixel_edit" in captured.err


def test_missing_plan_file_is_reported_as_one_line(paths, capsys):
    tmp_path, index_path = paths
    rc = main([
        "render", str(tmp_path / "in.mp4"), str(tmp_path / "nope.json"),
        "-i", str(index_path), "-o", str(tmp_path / "out.mp4"),
    ])
    captured = capsys.readouterr()
    assert rc == 1
    assert "Traceback" not in captured.err
