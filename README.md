# El-Video

**Turn a ≤10-minute video into a searchable text index, let an agent reason over that text to emit a typed edit-plan, then deterministically re-render with ffmpeg behind hard-gate brand-safe / fact-safe validators.**

El-Video is the **deterministic toolbelt**. The planning is done by an agentic harness (opencode + kimi-k3, Claude Code, or any LLM agent) that reads the text index and writes a small JSON edit-plan. The LLM never touches pixels or raw ffmpeg syntax — it only reads text and writes a validated plan. That is what makes El-Video **fast, accurate, and cheap.**

Built for the SMB-marketer use case: convert *authorized* media + *verified* facts into a published, brand-safe, measurable short-form campaign — without a video team.

---

## Why this shape (the two decisions that matter)

1. **Shot-level index, not all-frames.** A 10-min video at 30fps is ~18,000 frames; captioning all of them is slow, expensive, and ~95% redundant. Instead we detect scene cuts, transcribe audio, and caption **one keyframe per shot** → `footage_index.json` (~200–500 entries). This is the LAVE / "language index" pattern and it is the cheap/accurate path.
2. **Typed edit-plan on an edit graph, not pixel transforms.** The agent emits an ordered list of typed ops (`cut`, `reorder`, `caption`, …). A deterministic Python+ffmpeg renderer applies them. Revisions = edit the plan and re-render. The source is never mutated, so provenance is preserved and every action is inspectable and reversible.

---

## Pipeline

```
in.mp4 ──▶ elvideo index ──▶ footage_index.json   (the text an agent reads)
                                     │
       kimi-k3 (via opencode) reads AGENT.md + index, reasons ─┐
                                                               ▼
                                             writes edit_plan.json (typed EDL)
                                                               │
in.mp4 + edit_plan.json ──▶ elvideo render ──▶ out.mp4 ──▶ elvideo validate (hard gate)
```

**kimi-k3 is the planner; El-Video is the toolbelt.** El-Video ships no LLM in its core loop except a cheap *local* captioner during indexing.

---

## Components

### 1. Indexing — `elvideo index in.mp4` → `footage_index.json`
| Step | Tool | Notes |
|------|------|-------|
| Scene cuts | PySceneDetect (content detector) | shot boundaries |
| Transcript | faster-whisper (local, `small` default) | word-level timestamps → precise cuts + caption source |
| Keyframe caption | **local VLM (moondream2, default)** | one frame per shot; **pluggable** — swap a cloud VLM for higher accuracy |
| Tags + quality | OpenCV (Laplacian sharpness, exposure, motion) | cheap, no model; tags from caption keywords |

Output: shots with `{t_start, t_end, transcript, caption, tags, quality}` + a flat word-level transcript. This *is* the "frame-to-text index" — at the right granularity.

### 2. Edit model — `elvideo render in.mp4 edit_plan.json` → `out.mp4`
`edit_plan.json` is an ordered list of typed ops validated against a JSON schema (pydantic).

**v1 ops:** `keep` / `cut` (time ranges), `reorder` (shots), `remove_silence`, `remove_filler` (um/uh from transcript), `caption` (kinetic subtitles via libass `.ass`), `overlay_text` (title / CTA via drawtext).

Render: ffmpeg — stream-copy concat where possible, re-encode only segments that need filters.

### 3. Validators — `elvideo validate out.mp4 --plan edit_plan.json` (deterministic, no LLM)
Hard gate — export is blocked if any fail:
- **Fact-safe** — every word in captions/overlays must trace to the transcript or an explicit `allowed_facts.txt`. Blocks invented claims/numbers.
- **Brand-safe** — banned-words list + required-disclaimer check (configurable per brand).
- **Technical** — target duration window, loudness (LUFS), minimum caption on-screen time.

---

## Constraints (design targets)
- **Videos:** up to 10 minutes.
- **Fast:** indexing dominated by transcription + N keyframe captions (N = shot count), not frame count.
- **Cheap:** local captioner by default; no cloud LLM in the core loop.
- **Accurate:** deterministic render + deterministic hard-gate validators.

---

## Repo layout
```
El-Video/
├── AGENT.md              # how an agent drives the toolbelt (the handoff contract)
├── README.md             # this file
├── pyproject.toml
├── elvideo/
│   ├── index/            # scenes.py, transcribe.py, caption.py, quality.py, build.py
│   ├── edit/             # schema.py (pydantic EDL), render.py (ffmpeg)
│   ├── validate/         # facts.py, brand.py, technical.py
│   └── cli.py
├── schemas/              # footage_index.schema.json, edit_plan.schema.json
├── examples/             # sample brief + edit_plan
└── tests/                # golden-file tests on a short sample clip
```

## Roadmap
- **v1 (this scaffold):** shot-level index, structural edits (cut/trim/reorder/remove silence & filler), captions + text overlays, deterministic validators, CLI + `AGENT.md`.
- **v2 (schema reserves op names, no rework):** reframe-to-vertical (9:16 / 1:1, subject-aware), music + auto-ducking, b-roll / image insert, brand-kit overlays, diffusion pixel-edits as an optional agent tool.

## Status
**v1 implemented.** All stubs are filled: `index` builds a shot-level text index with faster-whisper + local moondream2 captions, `render` resolves and executes a typed edit-plan with ffmpeg, and `validate` runs deterministic fact/brand/technical hard gates. Unit and golden-file tests pass.

Notes on this implementation:
- `transformers` is capped to `<5.0` so moondream2’s custom config is recognized.
- macOS users need an ffmpeg build with `libass` and `libfreetype`; the default Homebrew `ffmpeg` does not include them, so `ffmpeg-full` was installed and linked for development.
- The sample fixture is generated on demand by `tests/fixtures/generate_sample.py` and is gitignored.
