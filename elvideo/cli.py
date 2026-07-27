"""El-Video CLI. Commands: index, query, render, validate.

This is the surface an agent (opencode + kimi-k3) drives. Keep output terminal-
friendly and exit non-zero on any hard-gate failure so agents can branch on it.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys


def cmd_index(args: argparse.Namespace) -> int:
    from elvideo.index.build import build_index, write_index

    idx = build_index(
        args.input,
        transcriber=args.transcriber,
        whisper_model=args.whisper_model,
        understander=args.understander,
        min_silent_beat_s=args.min_silent_beat,
        score_quality=not args.no_quality,
    )
    write_index(idx, args.output)
    complete = sum(1 for b in idx["beats"] if b["speech_complete"])
    print(
        f"wrote {args.output}: {len(idx['beats'])} beats "
        f"({complete} speech-complete), {idx['duration']:.1f}s, "
        f"understander={idx['provider']}"
    )
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    """Substring search across everything textual on a beat."""
    with open(args.index) as fh:
        idx = json.load(fh)
    needle = args.text.lower()
    units = idx.get("beats") or idx.get("shots") or []
    hits = []
    for beat in units:
        haystack = " ".join([
            beat.get("transcript", ""),
            beat.get("summary", ""),
            beat.get("visual", ""),
            beat.get("caption", ""),           # pre-beat indexes
            " ".join(beat.get("topics", [])),
            " ".join(beat.get("tags", [])),    # pre-beat indexes
        ]).lower()
        if needle in haystack:
            hits.append(beat)
    print(json.dumps(hits, indent=2))
    return 0


def cmd_grid(args: argparse.Namespace) -> int:
    """Build the slot grid — the storyboard's time skeleton."""
    from elvideo.grid.slots import grid_alignment_error, grid_from_music, grid_from_speech

    if args.music:
        slots, keypoints = grid_from_music(
            args.music, args.duration, args.min_slot, args.max_slot
        )
        source = args.music
    else:
        with open(args.index) as fh:
            idx = json.load(fh)
        slots, keypoints = grid_from_speech(
            idx.get("words", []), args.duration, args.min_slot, args.max_slot
        )
        source = f"{args.index} (speech rhythm)"

    error = grid_alignment_error(slots, keypoints)
    payload = {
        "source": source,
        "duration": round(args.duration, 4),
        "slot_count": len(slots),
        "alignment_error_s": round(error, 4),
        "keypoints": [k.as_dict() for k in keypoints] if args.keypoints else None,
        "slots": [s.as_dict() for s in slots],
    }
    if not args.keypoints:
        payload.pop("keypoints")

    with open(args.output, "w") as fh:
        json.dump(payload, fh, indent=2)

    on_beat = sum(1 for s in slots[1:] if s.kind != "forced")
    print(
        f"wrote {args.output}: {len(slots)} slots, "
        f"{on_beat}/{max(len(slots) - 1, 1)} boundaries on a keypoint, "
        f"worst alignment {error * 1000:.0f}ms"
    )
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    from elvideo.edit.render import render
    from elvideo.edit.schema import EditPlan

    with open(args.index) as fh:
        idx = json.load(fh)
    plan = EditPlan.load(args.plan)  # raises on invalid plan
    out = render(args.input, plan, idx, args.output)
    print(f"rendered {out}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    from elvideo.edit.schema import EditPlan
    from elvideo.validate import Report
    from elvideo.validate.brand import check_brand
    from elvideo.validate.facts import check_facts
    from elvideo.validate.sync import check_sync
    from elvideo.validate.technical import check_technical

    plan = EditPlan.load(args.plan)
    with open(args.index) as fh:
        idx = json.load(fh)
    allowed = ""
    if args.facts:
        with open(args.facts) as fh:
            allowed = fh.read()
    brand_cfg = None
    if args.brand:
        import yaml

        with open(args.brand) as fh:
            brand_cfg = yaml.safe_load(fh)

    report = Report([
        check_facts(plan, idx, allowed),
        check_sync(plan, idx),
        check_brand(plan, brand_cfg),
        *check_technical(args.output, plan),
    ])
    for f in report.findings:
        mark = "PASS" if f.ok else "FAIL"
        print(f"[{mark}] {f.validator}: {f.reason}")
    if not report.passed:
        # stdout is flushed first so the findings and the verdict stay in order
        # when an agent captures the two streams separately.
        sys.stdout.flush()
        print("\nEXPORT BLOCKED — fix the plan and re-render.", file=sys.stderr)
        return 1
    print("\nAll gates passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="elvideo", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("index", help="build the beat-level text index")
    pi.add_argument("input")
    pi.add_argument("-o", "--output", default="beat_index.json")
    pi.add_argument("--transcriber", default="faster-whisper",
                    choices=["faster-whisper", "whisper", "chirp", "none"])
    pi.add_argument("--whisper-model", default="small",
                    choices=["tiny", "base", "small", "medium"])
    pi.add_argument("--understander", default="gemini",
                    choices=["gemini", "none"],
                    help="'none' runs fully offline with no credentials")
    pi.add_argument("--min-silent-beat", type=float, default=1.0,
                    help="a silent gap shorter than this is absorbed, not made its own beat")
    pi.add_argument("--no-quality", action="store_true",
                    help="skip the local per-beat keyframe quality score")
    pi.set_defaults(func=cmd_index)

    pg = sub.add_parser("grid", help="build the music-driven slot grid")
    pg.add_argument("--music", default=None,
                    help="audio file; omit to fall back to speech rhythm")
    pg.add_argument("-i", "--index", default="beat_index.json",
                    help="beat index, used for the speech-rhythm fallback")
    pg.add_argument("--duration", type=float, required=True,
                    help="target output duration in seconds")
    pg.add_argument("--min-slot", type=float, default=3.0)
    pg.add_argument("--max-slot", type=float, default=5.0)
    pg.add_argument("--keypoints", action="store_true",
                    help="include detected keypoints in the output")
    pg.add_argument("-o", "--output", default="grid.json")
    pg.set_defaults(func=cmd_grid)

    pq = sub.add_parser("query", help="search the index")
    pq.add_argument("index")
    pq.add_argument("text")
    pq.set_defaults(func=cmd_query)

    pr = sub.add_parser("render", help="apply an edit-plan and render")
    pr.add_argument("input")
    pr.add_argument("plan")
    pr.add_argument("-i", "--index", default="beat_index.json")
    pr.add_argument("-o", "--output", default="out.mp4")
    pr.set_defaults(func=cmd_render)

    pv = sub.add_parser("validate", help="run hard-gate validators")
    pv.add_argument("output", help="rendered video to validate")
    pv.add_argument("--plan", required=True)
    pv.add_argument("-i", "--index", default="beat_index.json")
    pv.add_argument("--brand", default=None, help="brand.yaml")
    pv.add_argument("--facts", default=None, help="allowed_facts.txt")
    pv.set_defaults(func=cmd_validate)

    return p


def _format_validation_error(exc: Exception) -> str:
    """Compress a pydantic ValidationError into one line an agent can read."""
    errors = getattr(exc, "errors", None)
    if not callable(errors):
        return str(exc)
    parts = []
    for err in errors():
        loc = ".".join(str(x) for x in err.get("loc", ()))
        msg = err.get("msg", "")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) or str(exc)


def main(argv: list[str] | None = None) -> int:
    """Run one CLI command.

    Input errors (bad plan, unrenderable plan, missing file) are reported as a
    single line on stderr with a non-zero exit so an agent's fix-loop can read
    the reason. Genuine internal bugs still raise, so they stay debuggable.
    """
    from elvideo.edit.render import PlanError

    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except PlanError as exc:
        print(f"PLAN ERROR: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"INPUT ERROR: malformed JSON: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"INPUT ERROR: {exc.filename}: file not found", file=sys.stderr)
        return 1
    except ValueError as exc:
        # pydantic's ValidationError subclasses ValueError, as do the schema's
        # own reserved-op and range checks.
        print(f"PLAN ERROR: {_format_validation_error(exc)}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode(errors="replace").strip().splitlines()
        tail = detail[-1] if detail else f"exit {exc.returncode}"
        print(f"RENDER ERROR: ffmpeg failed: {tail}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
