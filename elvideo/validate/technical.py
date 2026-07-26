"""Technical validator: duration window, caption dwell, delivery loudness.

Every check reports, rather than returning on the first failure, so an agent
sees all of the problems in one round-trip instead of discovering them one per
render.

The loudness target here is a DELIVERY spec, deliberately independent of
whatever the renderer applied. The previous version asserted the same -14 LUFS
the renderer hardcoded, so it could never fail.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable

from elvideo.edit.schema import CaptionOp, EditPlan
from elvideo.validate import Finding

# Broad enough to accept a competently mastered mix, tight enough to catch a
# clipped or near-silent one. Social platforms normalise around -14 LUFS.
DELIVERY_LUFS = (-19.0, -11.0)


def ffprobe_duration(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path,
    ]).decode().strip()
    return float(out)


def measure_lufs(path: str) -> float:
    """Integrated loudness (LUFS) of the finished file."""
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", path, "-af", "loudnorm=print_format=json",
         "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, check=True,
    )
    match = re.search(r"\{\s*\"input_i\".*?\}", result.stderr, re.DOTALL)
    if not match:
        raise RuntimeError("could not parse loudnorm output")
    return float(json.loads(match.group(0))["input_i"])


def check_technical(
    out_path: str,
    plan: EditPlan,
    min_caption_s: float = 1.0,
    target_lufs: tuple[float, float] = DELIVERY_LUFS,
    duration_probe: Callable[[str], float] = ffprobe_duration,
    measure_lufs: Callable[[str], float] = measure_lufs,
) -> list[Finding]:
    """Verify the rendered output meets spec. Returns one Finding per check."""
    findings: list[Finding] = []

    # ── duration window ──────────────────────────────────────────────────────
    duration = duration_probe(out_path)
    if plan.target.duration_s is not None:
        lo, hi = plan.target.duration_s
        ok = lo <= duration <= hi
        findings.append(Finding(
            validator="technical:duration",
            ok=ok,
            reason=(f"duration {duration:.2f}s within [{lo}, {hi}]" if ok
                    else f"duration {duration:.2f}s outside target [{lo}, {hi}]"),
        ))

    # ── caption dwell ────────────────────────────────────────────────────────
    too_brief = [
        f"'{op.text}' ({op.t[1] - op.t[0]:.2f}s)"
        for op in plan.ops
        if isinstance(op, CaptionOp) and (op.t[1] - op.t[0]) < min_caption_s
    ]
    findings.append(Finding(
        validator="technical:caption-dwell",
        ok=not too_brief,
        reason=(f"all captions on-screen >= {min_caption_s}s" if not too_brief
                else f"captions on-screen under {min_caption_s}s: "
                     + ", ".join(too_brief)),
    ))

    # ── delivery loudness ────────────────────────────────────────────────────
    try:
        lufs = measure_lufs(out_path)
    except (RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        findings.append(Finding(
            validator="technical:loudness",
            ok=False,
            reason=f"loudness measurement failed: {exc}",
        ))
    else:
        ok = target_lufs[0] <= lufs <= target_lufs[1]
        findings.append(Finding(
            validator="technical:loudness",
            ok=ok,
            reason=(f"integrated loudness {lufs:.1f} LUFS within {target_lufs}" if ok
                    else f"integrated loudness {lufs:.1f} LUFS outside {target_lufs}"),
        ))

    return findings
