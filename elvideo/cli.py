"""El-Video CLI. Commands: index, query, render, validate.

This is the surface an agent (opencode + kimi-k3) drives. Keep output terminal-
friendly and exit non-zero on any hard-gate failure so agents can branch on it.
"""

from __future__ import annotations

import argparse
import json
import sys


def cmd_index(args: argparse.Namespace) -> int:
    from elvideo.index.build import build_index, write_index

    idx = build_index(
        args.input,
        whisper_model=args.whisper_model,
        captioner=args.captioner,
        fps_sample=args.fps_sample,
    )
    write_index(idx, args.output)
    print(f"wrote {args.output}: {len(idx['shots'])} shots, {idx['duration']:.1f}s")
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    # TODO(kimi): rank shots by substring/keyword match over transcript+caption+tags.
    with open(args.index) as fh:
        idx = json.load(fh)
    q = args.text.lower()
    hits = [
        s for s in idx["shots"]
        if q in (s.get("transcript", "") + " " + s.get("caption", "")).lower()
        or any(q in t.lower() for t in s.get("tags", []))
    ]
    print(json.dumps(hits, indent=2))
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
        import yaml  # optional; document in pyproject if used

        with open(args.brand) as fh:
            brand_cfg = yaml.safe_load(fh)

    report = Report([
        check_facts(plan, idx, allowed),
        check_brand(plan, brand_cfg),
        check_technical(args.output, plan),
    ])
    for f in report.findings:
        mark = "PASS" if f.ok else "FAIL"
        print(f"[{mark}] {f.validator}: {f.reason}")
    if not report.passed:
        print("\nEXPORT BLOCKED — fix the plan and re-render.", file=sys.stderr)
        return 1
    print("\nAll gates passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="elvideo", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("index", help="build the shot-level text index")
    pi.add_argument("input")
    pi.add_argument("-o", "--output", default="footage_index.json")
    pi.add_argument("--whisper-model", default="small",
                    choices=["tiny", "base", "small", "medium"])
    pi.add_argument("--captioner", default="moondream")
    pi.add_argument("--fps-sample", type=float, default=None)
    pi.set_defaults(func=cmd_index)

    pq = sub.add_parser("query", help="search the index")
    pq.add_argument("index")
    pq.add_argument("text")
    pq.set_defaults(func=cmd_query)

    pr = sub.add_parser("render", help="apply an edit-plan and render")
    pr.add_argument("input")
    pr.add_argument("plan")
    pr.add_argument("-i", "--index", default="footage_index.json")
    pr.add_argument("-o", "--output", default="out.mp4")
    pr.set_defaults(func=cmd_render)

    pv = sub.add_parser("validate", help="run hard-gate validators")
    pv.add_argument("output", help="rendered video to validate")
    pv.add_argument("--plan", required=True)
    pv.add_argument("-i", "--index", default="footage_index.json")
    pv.add_argument("--brand", default=None, help="brand.yaml")
    pv.add_argument("--facts", default=None, help="allowed_facts.txt")
    pv.set_defaults(func=cmd_validate)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
