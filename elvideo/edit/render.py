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


class PlanError(ValueError):
    """A plan the renderer cannot execute. Reported to agents as one line."""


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


def source_to_output_ranges(
    segments: list[Segment], s0: float, s1: float
) -> list[tuple[float, float]]:
    """Map a SOURCE time span onto the output timeline.

    Returns one range per surviving piece, in output order. A span that was
    entirely cut maps to no ranges; a span straddling a cut maps to two. This
    is what lets the agent pin a caption to the words it quotes and never do
    timeline arithmetic itself.
    """
    out: list[tuple[float, float]] = []
    cursor = 0.0
    for seg in segments:
        clipped = _clip_range(seg.t_start, seg.t_end, s0, s1)
        if clipped:
            a, b = clipped
            out.append((
                round(cursor + (a - seg.t_start), 6),
                round(cursor + (b - seg.t_start), 6),
            ))
        cursor += seg.t_end - seg.t_start
    return out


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


def _intersect_ranges(segments: list[Segment], ranges: list[tuple[float, float]]) -> list[Segment]:
    """Keep only the parts of segments falling inside any of ``ranges``.

    ``ranges`` is a whitelist: a segment survives where it overlaps ANY range.
    Multiple ``keep`` ops therefore union rather than progressively narrowing.
    """
    out: list[Segment] = []
    for seg in segments:
        for k0, k1 in ranges:
            clipped = _clip_range(seg.t_start, seg.t_end, k0, k1)
            if clipped:
                out.append(Segment(clipped[0], clipped[1], seg.shot_id))
    out.sort(key=lambda s: s.t_start)
    return out


def _union_ranges(ranges: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Merge overlapping/adjacent ranges into a sorted disjoint set."""
    if not ranges:
        return []
    merged: list[tuple[float, float]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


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

    # Initialise segments from the index beats so reorder has ids to work with.
    # ``shots`` is the pre-beat key, still accepted so old indexes keep working.
    units = index.get("beats") or index.get("shots") or []
    segments: list[Segment] = []
    for unit in units:
        segments.append(Segment(float(unit["t_start"]), float(unit["t_end"]), unit["id"]))

    timeline = Timeline()
    # Caption/overlay ops are pinned in SOURCE time and relocated once all
    # structural ops have run, since every cut shifts the output timeline.
    pending_captions: list[dict] = []
    pending_overlays: list[dict] = []

    # All `keep` ops form a single whitelist, applied once where the first one
    # appears. Applying them one at a time would intersect, so a second
    # disjoint keep would delete everything the first kept.
    keep_ranges = _union_ranges([tuple(op.t) for op in plan.ops if op.op == "keep"])
    keep_applied = False

    for op in plan.ops:
        op_type = op.op
        if op_type == "keep":
            if not keep_applied:
                segments = _intersect_ranges(segments, keep_ranges)
                keep_applied = True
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
            pending_captions.append({
                "source": (op.t[0], op.t[1]),
                "text": op.text,
                "style": op.style,
            })
        elif op_type == "overlay_text":
            pending_overlays.append({
                "source": (op.t[0], op.t[1]),
                "text": op.text,
                "position": op.position,
                "style": op.style,
            })
        else:
            raise PlanError(f"unsupported op in resolve: {op_type}")

    if not segments:
        raise PlanError(_empty_timeline_reason(plan))

    timeline.segments = segments

    for pending in pending_captions:
        s0, s1 = pending["source"]
        for t0, t1 in source_to_output_ranges(segments, s0, s1):
            timeline.captions.append({
                "t0": t0, "t1": t1,
                "text": pending["text"],
                "style": pending["style"],
                "source": pending["source"],
            })

    for pending in pending_overlays:
        s0, s1 = pending["source"]
        for t0, t1 in source_to_output_ranges(segments, s0, s1):
            timeline.overlays.append({
                "t0": t0, "t1": t1,
                "text": pending["text"],
                "position": pending["position"],
                "style": pending["style"],
                "source": pending["source"],
            })

    return timeline


def _empty_timeline_reason(plan: EditPlan) -> str:
    """Explain an empty timeline in terms the agent can act on."""
    keeps = [tuple(op.t) for op in plan.ops if op.op == "keep"]
    cuts = [tuple(op.t) for op in plan.ops if op.op == "cut"]
    if keeps:
        ranges = ", ".join(f"[{a}, {b}]" for a, b in keeps)
        return f"resolved timeline is empty — keep ops {ranges} match no beat"
    if cuts:
        ranges = ", ".join(f"[{a}, {b}]" for a, b in cuts)
        return f"resolved timeline is empty — cut ops {ranges} removed every beat"
    return "resolved timeline is empty — the index contains no beats"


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


def _wrap_text(text: str, max_chars: int = 40) -> str:
    """Greedy word-wrap. Returns a string with ``\\n`` between lines.

    Run before ``_ass_escape``, which turns the newlines into ASS hard breaks.
    Words longer than ``max_chars`` are left intact on their own line rather
    than being split mid-word.
    """
    out: list[str] = []
    for source_line in text.split("\n"):
        words = source_line.split()
        if not words:
            out.append(source_line)
            continue
        current = words[0]
        for word in words[1:]:
            if len(current) + 1 + len(word) <= max_chars:
                current = f"{current} {word}"
            else:
                out.append(current)
                current = word
        out.append(current)
    return "\n".join(out)


def _ass_escape(text: str) -> str:
    """Escape text for the ``Text`` field of an ASS ``Dialogue:`` line.

    ``Text`` is the final field, so commas inside it are legal and must NOT be
    escaped — libass renders a ``\\,`` as a literal backslash followed by a
    comma. Braces open override blocks, so they are neutralised; newlines
    become hard breaks.
    """
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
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
        text = _ass_escape(_wrap_text(cap["text"]))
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
