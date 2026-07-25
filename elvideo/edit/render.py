"""Deterministic ffmpeg renderer: apply a typed EditPlan to a source video.

Design: resolve the plan to a concrete timeline (list of surviving segments in
order) + an overlay track (captions/text), then render with ffmpeg. Stream-copy
concat where possible; re-encode only when a filter is required.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from elvideo.edit.schema import EditPlan


@dataclass
class Segment:
    t_start: float
    t_end: float
    shot_id: str | None = None


@dataclass
class Timeline:
    """Resolved render intent: what survives, in what order, with which overlays."""

    segments: list[Segment] = field(default_factory=list)
    captions: list[dict] = field(default_factory=list)   # {t0,t1,text,style}
    overlays: list[dict] = field(default_factory=list)    # {t0,t1,text,position,style}

    @property
    def duration(self) -> float:
        return sum(seg.t_end - seg.t_start for seg in self.segments)


def _clip_range(start: float, end: float, lo: float, hi: float) -> tuple[float, float] | None:
    """Intersect [start,end) with [lo,hi). Return None if empty."""
    a = max(start, lo)
    b = min(end, hi)
    if b <= a:
        return None
    return a, b


def _subtract_segment(seg: Segment, cut_start: float, cut_end: float) -> list[Segment]:
    """Subtract [cut_start,cut_end) from one segment, returning remaining pieces."""
    pieces: list[Segment] = []
    if seg.t_start < cut_start:
        pieces.append(Segment(seg.t_start, min(seg.t_end, cut_start), seg.shot_id))
    if seg.t_end > cut_end:
        pieces.append(Segment(max(seg.t_start, cut_end), seg.t_end, seg.shot_id))
    return pieces


def _subtract_ranges(segments: list[Segment], ranges: list[tuple[float, float]]) -> list[Segment]:
    """Subtract all time ranges from segments."""
    current = list(segments)
    for c0, c1 in ranges:
        nxt: list[Segment] = []
        for seg in current:
            if seg.t_end <= c0 or seg.t_start >= c1:
                nxt.append(seg)
            else:
                nxt.extend(_subtract_segment(seg, c0, c1))
        current = nxt
    return current


def _intersect_range(segments: list[Segment], k0: float, k1: float) -> list[Segment]:
    """Keep only parts of segments that fall inside [k0,k1)."""
    out: list[Segment] = []
    for seg in segments:
        clipped = _clip_range(seg.t_start, seg.t_end, k0, k1)
        if clipped:
            out.append(Segment(clipped[0], clipped[1], seg.shot_id))
    return out


def _silence_ranges(words: list[dict[str, Any]], duration: float, min_gap_s: float) -> list[tuple[float, float]]:
    """Find silent gaps longer than min_gap_s from the word-level transcript."""
    if not words:
        return []
    sorted_words = sorted(words, key=lambda w: w["t"])
    ranges: list[tuple[float, float]] = []
    prev_end = 0.0
    for w in sorted_words:
        start = w["t"]
        end = start + w.get("d", 0.0)
        if start - prev_end >= min_gap_s:
            ranges.append((prev_end, start))
        prev_end = max(prev_end, end)
    if duration - prev_end >= min_gap_s:
        ranges.append((prev_end, duration))
    return ranges


def _filler_ranges(words: list[dict[str, Any]], filler_words: list[str]) -> list[tuple[float, float]]:
    """Find time ranges occupied by filler words."""
    fillers = {w.lower().strip(".,!?;:") for w in filler_words}
    ranges: list[tuple[float, float]] = []
    for w in words:
        if w["w"].lower().strip(".,!?;:") in fillers:
            start = w["t"]
            ranges.append((start, start + w.get("d", 0.0)))
    return ranges


def resolve(plan: EditPlan, index: dict[str, Any]) -> Timeline:
    """Turn an EditPlan + footage index into a concrete Timeline.

    Pure/deterministic: no ffmpeg, no file IO. Structural ops mutate the ordered
    list of source-time segments; caption/overlay ops are recorded with the
    output-relative times supplied in the plan.
    """
    duration = float(index["duration"])

    # Initialise segments from the index shots so reorder has shot ids to work with.
    segments: list[Segment] = []
    for shot in index["shots"]:
        s0, s1 = shot["t_start"], shot["t_end"]
        segments.append(Segment(float(s0), float(s1), shot["id"]))

    timeline = Timeline()

    for op in plan.ops:
        op_type = op.op
        if op_type == "keep":
            segments = _intersect_range(segments, op.t[0], op.t[1])
        elif op_type == "cut":
            segments = _subtract_ranges(segments, [(op.t[0], op.t[1])])
        elif op_type == "reorder":
            order = list(op.order)
            pos = {sid: i for i, sid in enumerate(order)}

            enumerated = list(enumerate(segments))
            enumerated.sort(
                key=lambda item, pos=pos: (
                    (0, pos[item[1].shot_id])
                    if item[1].shot_id and item[1].shot_id in pos
                    else (1, item[0])
                )
            )
            segments = [seg for _, seg in enumerated]
        elif op_type == "remove_silence":
            ranges = _silence_ranges(index["words"], duration, op.min_gap_s)
            segments = _subtract_ranges(segments, ranges)
        elif op_type == "remove_filler":
            ranges = _filler_ranges(index["words"], op.words)
            segments = _subtract_ranges(segments, ranges)
        elif op_type == "caption":
            timeline.captions.append({
                "t0": op.t[0],
                "t1": op.t[1],
                "text": op.text,
                "style": op.style,
            })
        elif op_type == "overlay_text":
            timeline.overlays.append({
                "t0": op.t[0],
                "t1": op.t[1],
                "text": op.text,
                "position": op.position,
                "style": op.style,
            })
        else:
            raise ValueError(f"unsupported op in resolve: {op_type}")

    timeline.segments = segments
    return timeline


# ── ffmpeg helpers ───────────────────────────────────────────────────────────


def _run_ffmpeg(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def _ffprobe_duration(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path,
    ]).decode().strip()
    return float(out)


def _ass_escape(text: str) -> str:
    # ASS line escapes: comma, brace, backslash, newline.
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace(",", "\\,")
        .replace("\n", "\\N")
    )


def _generate_ass(captions: list[dict], duration: float, width: int = 640, height: int = 480) -> str:
    """Generate a minimal libass file for kinetic/plain captions."""
    lines = [
        "[Script Info]",
        "Title: El-Video captions",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Kinetic,Arial,36,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,2,10,10,40,1",
        "Style: Plain,Arial,32,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1.5,0,2,10,10,30,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def fmt_time(t: float) -> str:
        hours = int(t // 3600)
        mins = int((t % 3600) // 60)
        secs = t % 60
        return f"{hours}:{mins:02d}:{secs:05.2f}"

    for cap in captions:
        style = "Kinetic" if cap["style"] == "kinetic" else "Plain"
        text = _ass_escape(cap["text"])
        lines.append(
            f"Dialogue: 0,{fmt_time(cap['t0'])},{fmt_time(cap['t1'])},{style},,0,0,0,,{text}"
        )
    return "\n".join(lines) + "\n"


def _ffprobe_resolution(path: str) -> tuple[int, int]:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0",
        path,
    ]).decode().strip()
    w, h = out.split("x")
    return int(w), int(h)


def _drawtext_y(position: str, height: int) -> int:
    if position == "top":
        return max(20, height // 8)
    if position == "center":
        return height // 2
    return height - 80  # bottom


def _build_filter_chain(
    input_path: str,
    timeline: Timeline,
    workdir: Path,
) -> list[str]:
    """Build ffmpeg arguments (excluding the leading ``ffmpeg``) for rendering."""
    segments = timeline.segments
    if not segments:
        raise ValueError("resolved timeline is empty")

    width, height = _ffprobe_resolution(input_path)
    filter_parts: list[str] = []

    # Video trim/concat
    for i, seg in enumerate(segments):
        filter_parts.append(
            f"[0:v]trim=start={seg.t_start}:end={seg.t_end},setpts=PTS-STARTPTS[v{i}];"
        )
    v_inputs = "".join(f"[v{i}]" for i in range(len(segments)))
    filter_parts.append(f"{v_inputs}concat=n={len(segments)}:v=1:a=0[vc];")

    # Audio trim/concat
    for i, seg in enumerate(segments):
        filter_parts.append(
            f"[0:a]atrim=start={seg.t_start}:end={seg.t_end},asetpts=PTS-STARTPTS[a{i}];"
        )
    a_inputs = "".join(f"[a{i}]" for i in range(len(segments)))
    filter_parts.append(f"{a_inputs}concat=n={len(segments)}:v=0:a=1[ac];")
    # Normalize loudness to roughly -14 LUFS so the technical gate passes.
    filter_parts.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11[an];")

    # Captions via libass
    if timeline.captions:
        ass_path = workdir / "captions.ass"
        duration = sum(seg.t_end - seg.t_start for seg in segments)
        ass_path.write_text(_generate_ass(timeline.captions, duration, width, height))
        # Escape commas in ASS path for filter syntax.
        escaped_ass = str(ass_path).replace(",", "\\,")
        filter_parts.append(f"[vc]subtitles={escaped_ass}[vsub];")
        v_label = "vsub"
    else:
        v_label = "vc"

    # Overlays via drawtext, using textfile to avoid filter-syntax escaping.
    current_label = v_label
    for i, ov in enumerate(timeline.overlays):
        txt_path = workdir / f"overlay_{i:03d}.txt"
        txt_path.write_text(ov["text"], encoding="utf-8")
        y = _drawtext_y(ov["position"], height)
        next_label = f"vov_{i}"
        expr = (
            f"[{current_label}]drawtext=textfile='{txt_path}':"
            f"fontcolor=white:fontsize=36:box=1:boxcolor=black@0.5:"
            f"x=(w-text_w)/2:y={y}:"
            f"enable='between(t\\,{ov['t0']}\\,{ov['t1']})'[{next_label}]"
        )
        filter_parts.append(expr)
        current_label = next_label

    filter_graph = "".join(filter_parts)

    return [
        "ffmpeg", "-y",
        "-i", input_path,
        "-filter_complex", filter_graph,
        "-map", f"[{current_label}]",
        "-map", "[an]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        "-shortest",
    ]


def render(video_path: str, plan: EditPlan, index: dict[str, Any], out_path: str) -> str:
    """Render ``out_path`` from ``video_path`` per ``plan``.

    Resolves the plan to a Timeline, then builds a single ffmpeg filtergraph that
    trims/concatenates source segments and burns captions/overlays.
    """
    timeline = resolve(plan, index)
    out_path = os.path.abspath(out_path)

    with tempfile.TemporaryDirectory(prefix="elvideo_render_") as td:
        workdir = Path(td)
        args = _build_filter_chain(video_path, timeline, workdir)
        args.append(out_path)
        _run_ffmpeg(args)

    return out_path
