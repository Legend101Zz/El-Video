"""Technical validator: duration window, loudness (LUFS), min caption on-screen time."""

from __future__ import annotations

import json
import re
import subprocess

from elvideo.edit.schema import CaptionOp, EditPlan
from elvideo.validate import Finding


def _ffprobe_duration(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path,
    ]).decode().strip()
    return float(out)


def _measure_lufs(path: str) -> float:
    """Return integrated loudness (LUFS) using the loudnorm filter."""
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", path,
            "-af", "loudnorm=print_format=json",
            "-f", "null", "-",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    # loudnorm prints a JSON block to stderr.
    match = re.search(r"\{\s*\"input_i\".*?\}", result.stderr, re.DOTALL)
    if not match:
        raise RuntimeError("could not parse loudnorm output")
    data = json.loads(match.group(0))
    return float(data["input_i"])


def check_technical(
    out_path: str,
    plan: EditPlan,
    min_caption_s: float = 1.0,
    target_lufs: tuple[float, float] = (-16.0, -13.0),
) -> Finding:
    """Verify the rendered output meets spec."""
    duration = _ffprobe_duration(out_path)

    if plan.target.duration_s is not None:
        lo, hi = plan.target.duration_s
        if not (lo <= duration <= hi):
            return Finding(
                validator="technical",
                ok=False,
                reason=f"duration {duration:.2f}s outside target [{lo}, {hi}]",
            )

    for op in plan.ops:
        if isinstance(op, CaptionOp):
            dwell = op.t[1] - op.t[0]
            if dwell < min_caption_s:
                return Finding(
                    validator="technical",
                    ok=False,
                    reason=f"caption on-screen {dwell:.2f}s < {min_caption_s}s min",
                )

    try:
        lufs = _measure_lufs(out_path)
    except (RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        return Finding(
            validator="technical",
            ok=False,
            reason=f"loudness measurement failed: {exc}",
        )
    if not (target_lufs[0] <= lufs <= target_lufs[1]):
        return Finding(
            validator="technical",
            ok=False,
            reason=f"integrated loudness {lufs:.1f} LUFS outside {target_lufs}",
        )

    return Finding(validator="technical", ok=True, reason="technical checks passed")
