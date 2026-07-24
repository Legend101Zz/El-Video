# Next-session prompt — implement El-Video v1 (paste into opencode + kimi-k3)

> Copy everything below the line into opencode. Run it from the repo root:
> `/Volumes/Mrigesh SSD/El-Video`

---

You are implementing **El-Video v1**. The repository is already scaffolded: read
`README.md`, `AGENT.md`, `schemas/footage_index.schema.json`, and
`schemas/edit_plan.schema.json` first — these are the **contract** and are
already correct. Your job is to fill in the stubs (every `raise NotImplementedError`)
so the four CLI commands work end to end. **Do not change the schemas or the
op set** without saying so explicitly; the whole system depends on them.

## What El-Video is (one paragraph)
A deterministic toolbelt. `elvideo index` turns a ≤10-min video into a shot-level
text index (`footage_index.json`). An agent reads that text and writes a typed
`edit_plan.json`. `elvideo render` applies the plan with ffmpeg. `elvideo validate`
runs deterministic hard-gate validators (fact-safe / brand-safe / technical).
No LLM runs inside El-Video except a local keyframe captioner during indexing.

## Hard constraints (do not violate)
- **Fast / cheap:** indexing cost scales with shot count, not frame count. No
  cloud LLM in the core loop. Local models only by default.
- **Accurate / deterministic:** render and validators must be reproducible. The
  agent proposes; El-Video disposes deterministically.
- **Videos up to 10 minutes.** Design memory/time budgets accordingly (stream,
  don't load whole videos into RAM).
- **Never mutate the source video.** Always write new files.
- Prefer **stdlib + the pinned deps in `pyproject.toml`**. Ask before adding a
  new heavy dependency.

## Build order (strict TDD — write the test first, watch it fail, then implement)
Work bottom-up so each layer is verifiable before the next depends on it.

1. **Env:** `python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[caption,dev]"`.
   Confirm `elvideo --help` runs and `pytest tests/test_schema.py` passes (schema is done).
2. **`elvideo/index/transcribe.py`** — faster-whisper, word timestamps. `words_in_range`
   is already implemented; implement `transcribe`. Test on a 20–30s sample clip you
   create with ffmpeg (see "Make a fixture" below).
3. **`elvideo/index/scenes.py`** — PySceneDetect content detector → `Shot` list with
   `shot_000…` ids. Handle the no-cuts case (one shot).
4. **`elvideo/index/caption.py`** — `extract_keyframe` (ffmpeg `-ss … -frames:v 1`),
   then `MoondreamCaptioner.caption` (lazy-load moondream2). Keep `NullCaptioner`
   working so tests can run without the model.
5. **`elvideo/index/quality.py`** — Laplacian-variance sharpness + exposure → [0,1];
   `keyword_tags` from caption/transcript.
6. **`elvideo/index/build.py`** — orchestrate 2–5 into a dict; validate against
   `schemas/footage_index.schema.json` (use `jsonschema`) before returning.
   Now `elvideo index sample.mp4 -o footage_index.json` must work.
7. **`elvideo/edit/render.py`** — implement `resolve` first (PURE, unit-test it with
   a fake index — no ffmpeg), then `render` (ffmpeg cut+concat, libass captions,
   drawtext overlays). Times in caption/overlay ops are **output-relative** (after cuts).
8. **`elvideo/validate/facts.py`, `brand.py`, `technical.py`** — deterministic checks
   per their docstrings. `facts` must reject any caption/overlay token not traceable to
   the transcript or `allowed_facts.txt`.
9. **Wire-up check:** `elvideo query` and the CLI branches already exist; make sure
   `validate` exits non-zero when any gate fails (agents branch on the exit code).

## Make a fixture (so you can actually verify, not guess)
Generate a short test clip with speech + scene cuts using ffmpeg (e.g. concatenate
2–3 solid-color clips with a spoken TTS or a sample voice file), save to
`tests/fixtures/sample.mp4`. Keep it <30s so tests are fast. Do NOT commit the mp4
(it's gitignored).

## Definition of done (must all pass — show the output, don't assert without running)
- `pytest` green, including new `resolve` unit tests and a golden-file render test.
- Full loop on the fixture:
  ```
  elvideo index tests/fixtures/sample.mp4 -o footage_index.json
  elvideo render tests/fixtures/sample.mp4 examples/edit_plan.example.json -i footage_index.json -o out.mp4
  elvideo validate out.mp4 --plan examples/edit_plan.example.json -i footage_index.json --facts allowed_facts.txt
  ```
  (adjust the example plan's timestamps to the fixture) produces a shorter `out.mp4`
  with a burned caption, and validate prints PASS lines and exits 0.
- A deliberately fact-violating plan (a caption with an invented "$99") makes
  `validate` FAIL and exit 1.
- `ruff check .` clean.
- Update `README.md` Status section and note anything you changed.

## Notes / gotchas
- faster-whisper: `WhisperModel("small", device="auto", compute_type="int8")` on Apple
  Silicon; `word_timestamps=True`.
- moondream2 is a transformers model; lazy-load on first `caption()` call so importing
  the module stays cheap and `--captioner none` needs no torch.
- ffmpeg: prefer stream-copy concat; only re-encode segments that carry a filter
  (captions/overlays). libass `.ass` gives better kinetic captions than drawtext.
- Keep `resolve()` pure and fully unit-tested — it is where edit bugs hide.

Ship v1 only. The op names in `RESERVED_V2_OPS` (reframe, music, duck, broll, …)
must keep raising the "reserved for v2" error — do not implement them.
