# El-Video

**Turn a long video into a searchable text index, let an agent reason over that text to emit a typed edit-plan, then deterministically re-render with ffmpeg behind hard-gate brand-safe / fact-safe / sync validators.**

El-Video is the **deterministic toolbelt** underneath CUTWORK. The planning is done by an agentic harness (Claude Code, opencode, or any LLM agent) that reads the text index and writes a small JSON edit-plan. The LLM never touches pixels or raw ffmpeg syntax — it only reads text and writes a validated plan.

---

## The three decisions that matter

1. **The editing atom is a *beat*, not a shot.** A shot is a visual cut boundary. Measured on a real 7-minute review, the footage had **117 scene cuts against 23 sentences** — median shot 2.68s, median sentence 8.62s — so 91% of shot boundaries landed mid-sentence and reordering shots garbled the speech. A sentence spans several cuts, not the reverse. Beats are therefore derived **from the transcript**, and scene cuts only subdivide stretches where nobody is speaking. Result on the same footage: 117 cuts → 31 beats, with 23 of the 24 speaking beats ending on a complete sentence.

2. **Understanding is a cloud call; nothing heavy runs locally.** The first version captioned one keyframe per shot with a local 3.7GB VLM. On that same 7-minute video it had not finished after 12 minutes, and its captions (*"a uniform, vibrant red fills the frame"*) were not worth the wait. Gemini watches the video once. `faster-whisper` stays local only because word-level timestamps are needed and it delivers them in 3m43s for free.

3. **Every time in a plan is source time.** `cut`/`keep` used to be source-time while `caption`/`overlay` were output-time, with nothing reconciling them — a caption could pass `fact-safe` and still sit over the wrong shot. Now the agent pins captions to the words they quote and the renderer does the mapping. Caption drift is no longer expressible.

---

## Pipeline

```
in.mp4 ──▶ elvideo index ──▶ beat_index.json   (the text an agent reads)
                                   │
              agent reads AGENT.md + index, reasons ─┐
                                                      ▼
                                    writes edit_plan.json (typed EDL, source time)
                                                      │
in.mp4 + edit_plan.json ──▶ elvideo render ──▶ out.mp4 ──▶ elvideo validate (hard gate)
```

---

## Components

### 1. Indexing — `elvideo index in.mp4 -o beat_index.json`

| Step | Tool | Notes |
|------|------|-------|
| Scene cuts | PySceneDetect | fallback boundaries for silent stretches |
| Transcript | faster-whisper (local, `small`) | word-level timestamps → beat derivation + caption timing |
| Beats | `index/beats.py` | sentences become beats; silent gaps subdivide by scene cut |
| Semantics | **Gemini via Vertex** | summary, visual description, topics, `interest`, `crop_center` |
| Quality | OpenCV (Laplacian + exposure) | cheap, model-free, stays local |

Both providers sit behind protocols (`Transcriber`, `VideoUnderstander`). `--understander none` runs the whole pipeline offline with no credentials.

### 2. Edit model — `elvideo render in.mp4 edit_plan.json -o out.mp4`

Ordered list of typed ops validated by pydantic. **v1 ops:** `keep`, `cut`, `reorder`, `remove_silence`, `remove_filler`, `caption`, `overlay_text`, `reframe`, `music`.

Render is one ffmpeg `filter_complex`: per-segment trim (plus per-beat crop/scale when reframing) → concat → burned captions → overlays → music bed sidechain-ducked under dialogue → two-pass loudnorm. Everything is re-encoded; there is no stream-copy path.

### 3. Validators — `elvideo validate out.mp4 --plan edit_plan.json`

Deterministic, no LLM. Export is blocked if any fail, and **all** failures are reported at once.

- **fact-safe** — every content word in captions/overlays must trace to the transcript or `allowed_facts.txt`.
- **sync** — the caption must match the words actually spoken in its source span. This catches what fact-safe cannot: a real quote placed over the wrong moment.
- **brand-safe** — banned words + required disclaimers, per `brand.yaml`.
- **technical** — duration window, caption dwell, and integrated loudness measured against a delivery target the renderer does not set.

---

## Setup

```bash
pip install -e '.[dev]'          # core, offline-capable
pip install -e '.[gemini]'       # + Gemini understanding
```

Credentials for the Gemini path, in order of preference:

```bash
export GOOGLE_CLOUD_PROJECT=your-project   # Vertex AI (preferred)
export GOOGLE_CLOUD_LOCATION=us-central1
# or
export GEMINI_API_KEY=...                  # Gemini Developer API
```

Vertex is preferred because it is unambiguously a Google Cloud product.

macOS needs an ffmpeg with `libass` and `libfreetype` (`brew install ffmpeg` covers this on current versions; verify with `ffmpeg -version | grep libass`).

## Testing

```bash
pytest                  # everything
pytest -m 'not slow'    # skip the ffmpeg round-trips
```

Tests need no credentials — the end-to-end tests use the null transcriber and null understander.

## Status

Verified end-to-end on a 428s 720p source: a 19.2s **1080×1920** vertical clip with wrapped captions, produced from two disjoint `keep` ranges, passing all six gates. Render took 10s.

**Not yet exercised:** the `GeminiUnderstander` path itself. Its response parsing is unit-tested (hallucinated beat indices dropped, `interest` clamped, out-of-frame `crop_center` rejected), but no live call has been made because no credentials are configured on the dev machine.

## Roadmap

- **v2 (reserved op names, no rework needed):** `broll`, `image_insert`, `brand_overlay`, `duck`, `pixel_edit`; subject tracking to replace the static per-beat crop centre.
