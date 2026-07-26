"""Deterministic ffmpeg renderer: apply a typed EditPlan to a source video.

Design: resolve the plan to a concrete timeline (list of surviving segments in
order) + an overlay track (captions/text), then render with ffmpeg. Stream-copy
concat where possible; re-encode only when a filter is required.
"""

from __future__ import annotations

import json
import os
import re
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
    crop_center: list[float] | None = None   # from the beat, for reframe mode="subject"


@dataclass
class Timeline:
    """Resolved render intent: what survives, in what order, with which overlays."""

    segments: list[Segment] = field(default_factory=list)
    captions: list[dict] = field(default_factory=list)   # {t0,t1,text,style,source}
    overlays: list[dict] = field(default_factory=list)    # {t0,t1,text,position,style,source}
    reframe: dict | None = None                           # {aspect,mode}
    music: dict | None = None                             # {track,gain_db,duck}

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
        pieces.append(Segment(seg.t_start, min(seg.t_end, cut_start), seg.shot_id, seg.crop_center))
    if seg.t_end > cut_end:
        pieces.append(Segment(max(seg.t_start, cut_end), seg.t_end, seg.shot_id, seg.crop_center))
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
                out.append(Segment(clipped[0], clipped[1], seg.shot_id, seg.crop_center))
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
        segments.append(Segment(
            float(unit["t_start"]), float(unit["t_end"]), unit["id"],
            unit.get("crop_center"),
        ))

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
        elif op_type == "reframe":
            # Last one wins, so a revision can override an earlier choice.
            timeline.reframe = {"aspect": op.aspect, "mode": op.mode}
        elif op_type == "music":
            timeline.music = {
                "track": op.track,
                "gain_db": op.gain_db,
                "duck": op.duck,
            }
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


ASPECT_RATIOS: dict[str, float] = {
    "9:16": 9 / 16,
    "1:1": 1.0,
    "4:5": 4 / 5,
    "16:9": 16 / 9,
}


def _even(value: float) -> int:
    """Round down to an even integer — h264 requires even dimensions."""
    return max(2, int(value) // 2 * 2)


def reframe_crop(
    width: int,
    height: int,
    aspect: str,
    center: tuple[float, float] | list[float] | None,
) -> tuple[int, int, int, int]:
    """Crop window (w, h, x, y) that reframes ``width``x``height`` to ``aspect``.

    The window is the largest that fits inside the source, positioned so its
    centre is as close to ``center`` as possible while staying fully inside the
    frame. ``center`` is normalised [x, y]; None means dead centre.

    Clamping matters: the crop centre comes from a model, and an out-of-frame
    window would make ffmpeg fail or emit a black band.
    """
    target = ASPECT_RATIOS[aspect]
    cx, cy = (0.5, 0.5) if center is None else (float(center[0]), float(center[1]))

    if width / height > target:
        crop_h = _even(height)
        crop_w = _even(height * target)
    else:
        crop_w = _even(width)
        crop_h = _even(width / target)

    crop_w = min(crop_w, _even(width))
    crop_h = min(crop_h, _even(height))

    x = round(cx * width - crop_w / 2)
    y = round(cy * height - crop_h / 2)
    x = max(0, min(x, width - crop_w))
    y = max(0, min(y, height - crop_h))
    return crop_w, crop_h, x, y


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


OUTPUT_SIZES: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "16:9": (1920, 1080),
}


def build_filter_graph(
    timeline: Timeline,
    width: int,
    height: int,
    workdir: Path,
    music_input: int = 1,
    loudnorm_measured: dict[str, str] | None = None,
) -> tuple[str, str, str]:
    """Build the filtergraph. Returns (graph, video_label, audio_label).

    Video: per-segment trim (plus per-beat crop/scale when reframing) then
    concat, then burned captions and overlays. Cropping happens per segment so
    ``mode="subject"`` can follow each beat's own crop_center.

    Audio: per-segment trim then concat, optional music bed sidechain-ducked
    under the dialogue, then loudness normalisation.
    """
    segments = timeline.segments
    if not segments:
        raise PlanError("resolved timeline is empty")

    parts: list[str] = []
    out_w, out_h = width, height
    reframe = timeline.reframe

    # ── video: trim (+ crop/scale) per segment, then concat ──────────────────
    if reframe:
        out_w, out_h = OUTPUT_SIZES[reframe["aspect"]]

    for i, seg in enumerate(segments):
        chain = f"trim=start={seg.t_start}:end={seg.t_end},setpts=PTS-STARTPTS"
        if reframe:
            center = seg.crop_center if reframe["mode"] == "subject" else None
            crop_w, crop_h, x, y = reframe_crop(width, height, reframe["aspect"], center)
            chain += f",crop={crop_w}:{crop_h}:{x}:{y},scale={out_w}:{out_h},setsar=1"
        parts.append(f"[0:v]{chain}[v{i}];")

    v_inputs = "".join(f"[v{i}]" for i in range(len(segments)))
    parts.append(f"{v_inputs}concat=n={len(segments)}:v=1:a=0[vc];")

    # ── audio: trim, concat, music bed, loudness ─────────────────────────────
    for i, seg in enumerate(segments):
        parts.append(
            f"[0:a]atrim=start={seg.t_start}:end={seg.t_end},asetpts=PTS-STARTPTS[a{i}];"
        )
    a_inputs = "".join(f"[a{i}]" for i in range(len(segments)))
    parts.append(f"{a_inputs}concat=n={len(segments)}:v=0:a=1[adlg];")

    audio_label = "adlg"
    if timeline.music:
        gain = timeline.music["gain_db"]
        parts.append(f"[{music_input}:a]volume={gain}dB,aloop=loop=-1:size=2e9[mraw];")
        if timeline.music["duck"]:
            # The dialogue is both a mix input and the sidechain key, so it has
            # to be split before it is consumed.
            parts.append("[adlg]asplit=2[adlgmix][adlgkey];")
            parts.append(
                "[mraw][adlgkey]sidechaincompress="
                "threshold=0.03:ratio=8:attack=20:release=300[mduck];"
            )
            parts.append(
                "[adlgmix][mduck]amix=inputs=2:duration=first:"
                "dropout_transition=0:normalize=0[amixed];"
            )
        else:
            parts.append(
                "[adlg][mraw]amix=inputs=2:duration=first:"
                "dropout_transition=0:normalize=0[amixed];"
            )
        audio_label = "amixed"

    if loudnorm_measured:
        measured = ":".join(f"{k}={v}" for k, v in loudnorm_measured.items())
        parts.append(f"[{audio_label}]loudnorm=I=-14:TP=-1.5:LRA=11:{measured}[aout];")
    else:
        parts.append(f"[{audio_label}]loudnorm=I=-14:TP=-1.5:LRA=11[aout];")
    audio_label = "aout"

    # ── captions (libass) then overlays (drawtext) ───────────────────────────
    video_label = "vc"
    if timeline.captions:
        ass_path = workdir / "captions.ass"
        duration = sum(seg.t_end - seg.t_start for seg in segments)
        ass_path.write_text(
            _generate_ass(timeline.captions, duration, out_w, out_h), encoding="utf-8"
        )
        escaped = str(ass_path).replace("\\", "/").replace(":", r"\:").replace(",", r"\,")
        parts.append(f"[vc]subtitles='{escaped}'[vsub];")
        video_label = "vsub"

    for i, ov in enumerate(timeline.overlays):
        txt_path = workdir / f"overlay_{i:03d}.txt"
        txt_path.write_text(ov["text"], encoding="utf-8")
        y = _drawtext_y(ov["position"], out_h)
        next_label = f"vov_{i}"
        parts.append(
            f"[{video_label}]drawtext=textfile='{txt_path}':"
            f"fontcolor=white:fontsize={max(24, out_h // 24)}:"
            f"box=1:boxcolor=black@0.5:boxborderw=8:"
            f"x=(w-text_w)/2:y={y}:"
            f"enable='between(t\\,{ov['t0']}\\,{ov['t1']})'[{next_label}];"
        )
        video_label = next_label

    return "".join(parts), video_label, audio_label


def _ffmpeg_args(
    input_path: str,
    timeline: Timeline,
    graph: str,
    video_label: str,
    audio_label: str,
) -> list[str]:
    args = ["ffmpeg", "-y", "-i", input_path]
    if timeline.music:
        args += ["-i", timeline.music["track"]]
    args += [
        "-filter_complex", graph,
        "-map", f"[{video_label}]",
        "-map", f"[{audio_label}]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        "-shortest",
    ]
    return args


def _measure_loudnorm(
    input_path: str, timeline: Timeline, workdir: Path
) -> dict[str, str] | None:
    """Pass 1 of two-pass loudness normalisation.

    Single-pass loudnorm only approximates the target. Measuring first and
    feeding the values back means the output actually lands near -14 LUFS,
    which in turn lets the technical validator assert the target independently
    instead of rubber-stamping a number the renderer forced.
    """
    graph, _, _ = build_filter_graph(timeline, 1920, 1080, workdir)
    graph = graph.replace(
        "loudnorm=I=-14:TP=-1.5:LRA=11[aout];",
        "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json[aout];",
    )
    args = ["ffmpeg", "-y", "-i", input_path]
    if timeline.music:
        args += ["-i", timeline.music["track"]]
    args += ["-filter_complex", graph, "-map", "[aout]", "-f", "null", "-"]

    result = subprocess.run(
        args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, check=False
    )
    if result.returncode != 0:
        return None
    match = re.search(r"\{\s*\"input_i\".*?\}", result.stderr, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return {
        "measured_I": data["input_i"],
        "measured_TP": data["input_tp"],
        "measured_LRA": data["input_lra"],
        "measured_thresh": data["input_thresh"],
        "offset": data.get("target_offset", "0.0"),
    }


def render(
    video_path: str,
    plan: EditPlan,
    index: dict[str, Any],
    out_path: str,
    two_pass_audio: bool = True,
) -> str:
    """Render ``out_path`` from ``video_path`` per ``plan``.

    Resolves the plan to a Timeline, measures loudness, then builds a single
    ffmpeg filtergraph that trims/concatenates source segments, reframes,
    lays the music bed, and burns captions and overlays.
    """
    timeline = resolve(plan, index)
    out_path = os.path.abspath(out_path)
    width, height = _ffprobe_resolution(video_path)

    with tempfile.TemporaryDirectory(prefix="elvideo_render_") as td:
        workdir = Path(td)
        measured = _measure_loudnorm(video_path, timeline, workdir) if two_pass_audio else None
        graph, video_label, audio_label = build_filter_graph(
            timeline, width, height, workdir, loudnorm_measured=measured
        )
        args = _ffmpeg_args(video_path, timeline, graph, video_label, audio_label)
        args.append(out_path)
        _run_ffmpeg(args)

    return out_path
