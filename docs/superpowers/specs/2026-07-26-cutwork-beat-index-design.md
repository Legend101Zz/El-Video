# CUTWORK understanding layer — design

**Date:** 2026-07-26
**Status:** approved
**Supersedes:** the `elvideo/index/` design in README.md (shot-level index with local moondream2)

## Context

El-Video v1 was built and committed, but had never been run on real footage — the
committed `footage_index.json` came from a 4.7-second synthetic fixture of three
solid colour cards. Running it end-to-end on a 7-minute 720p car review
(`carwow` Volkswagen Tiguan, 428s, 25fps) produced these results:

| Stage | Result |
|---|---|
| Scene detect + `faster-whisper small` | works, 3m43s, 117 shots, 1462 words |
| moondream2 captions (117 keyframes) | **killed at 12min, unfinished** |
| Render a 30s cutdown | works, 11s |
| Validate | works, correctly blocked export, exit 1 |

The render and validation layers are sound. The understanding layer is not.

### Defects found by testing

1. **Multiple `keep` ops produce an empty timeline.** `resolve()` implements
   `keep` as intersection against surviving segments, so a second `keep` deletes
   what the first kept. `AGENT.md` recommends exactly this workflow for
   short-form. Fails with an unhandled `ValueError` traceback.
2. **ASS comma escaping corrupts every caption containing a comma.**
   `_ass_escape` escapes `,` as `\,`, but `Text` is the final field on a
   `Dialogue:` line, so commas are legal there. libass renders the backslash
   literally — verified on screen as `Tiguan\,`.
3. **91% of shot boundaries land mid-sentence** (105 of 116 measured). The
   `reorder` op reorders shots, so on talking-head footage it garbles speech
   almost every time. The shot is the wrong editing atom.
4. **Two unreconciled timebases.** `cut`/`keep` are source-time;
   `caption`/`overlay_text` are output-time. Nothing validates the mapping, so a
   caption can pass `fact-safe` and still land on the wrong shot.
5. **moondream2 is not viable locally** and its captions were low value even
   when they completed (`"a uniform, vibrant red fills the frame"`).
6. **`keyword_tags` is a hardcoded four-category keyword list.** Across 117
   shots of a *car review* it emitted exactly one tag: `indoor`.
7. **The loudness gate cannot fail.** `render` hardcodes `loudnorm=I=-14` and
   `check_technical` asserts `-16 <= LUFS <= -13`. A gate that cannot fail is
   not evidence.
8. Minor: README claims stream-copy concat but render always re-encodes;
   `_media_info` fps parsing survives only because the video stream precedes the
   audio stream (an audio-first file yields `fps=0.0`); `pyyaml` is imported by
   `--brand` but undeclared in `pyproject.toml`; captions have no word wrap.

Tests passed throughout, because every test used a single `keep` and the
"golden" render test kept the entire clip without cutting anything.

## Goals

Serve the CUTWORK Phase 1 deliverable: **a 30–60s 9:16 vertical clip with
captions and music**, produced from long-form source footage by an agent, with
deterministic rendering and hard-gate validation.

Non-goals for this spec: the intake/delivery agents, billing, the Phase 2
browser timeline, diffusion pixel edits.

## Design

### Architecture

```
in.mp4
   │
   ├─▶ elvideo index ────────────────────────▶ beat_index.json
   │      ├── ASR (faster-whisper local)  → word-level timestamps
   │      ├── Gemini (Vertex)             → semantics, vision, interest, crop centre
   │      └── boundary snapping           → speech-complete beats
   │
   ├─▶ [agent] reads beat_index.json → writes edit_plan.json   (all SOURCE time)
   │
   ├─▶ elvideo render ───────────────────────▶ out.mp4
   │      resolve() → Timeline{segments, source→output map}
   │      ffmpeg: trim/concat → reframe → captions → overlays → music+duck → loudnorm
   │
   └─▶ elvideo validate ─────────────────────▶ exit 0/1
```

### The beat

The editing atom changes from `shot` (a visual cut boundary) to `beat` (a
speech-complete span).

> **Correction, made during implementation.** This section originally specified
> deriving beats by *snapping scene cuts to the nearest sentence end within a
> tolerance*. Implemented and measured against the real footage, that failed:
> the 7-minute review has **117 scene cuts against 23 sentences** (median shot
> 2.68s, median sentence 8.62s), and only 25 of 116 cuts had a sentence end
> within 1.5s. Snapping left 92 of 111 beats still mid-sentence — barely better
> than the 99 of 117 it started from. A sentence *contains* several cuts; the
> containment runs the opposite way to what the spec assumed.

Beats are therefore derived **from the transcript**: each sentence becomes a
beat, using the word-level timestamps. Scene cuts are used only to subdivide
stretches where nobody is speaking. Gaps shorter than `min_silent_beat_s` are
absorbed into the preceding beat so a breath between sentences does not become
an edit point and the beat list stays contiguous.

On the same footage this gives 117 cuts → 31 beats, with 23 of the 24 beats
containing speech ending on a complete sentence (96%, against 9% for snapping).

This single abstraction still serves both target verticals: dialogue-driven
content is sentence-derived, and silent visual-first footage (food, property)
has no transcript to derive from, so it falls back to scene cuts entirely.

```json
{
  "source": "in.mp4",
  "duration": 428.04,
  "fps": 25.0,
  "provider": "vertex/gemini-3-pro",
  "beats": [{
    "id": "beat_007",
    "t_start": 41.2,
    "t_end": 46.8,
    "transcript": "this car actually starts from around £22,500",
    "summary": "host states the entry price",
    "visual": "man beside silver SUV on a wooded road",
    "topics": ["pricing", "exterior"],
    "speech_complete": true,
    "interest": 0.82,
    "quality": 0.91,
    "crop_center": [0.42, 0.55]
  }],
  "words": [{"t": 41.2, "d": 0.18, "w": "this"}]
}
```

Field rationale:

- `topics` — open vocabulary from Gemini, replacing the hardcoded keyword list.
- `interest` — Gemini's clip-worthiness score in [0,1]. This is what selects 30
  seconds out of 7 minutes; the current code has no answer for that.
- `quality` — retained from local OpenCV (Laplacian sharpness + exposure). Cheap,
  model-free, and it discriminated correctly on real footage (0.371 on a blurry
  whip-pan, 0.990 on a static hero shot). No reason to pay an API for it.
- `crop_center` — normalised subject centre per beat, from Gemini, consumed by
  `reframe`. Avoids adding a tracking library.

### Providers

Both external services sit behind narrow interfaces so neither is load-bearing:

- `elvideo/index/asr.py` — `Transcriber` protocol. `FasterWhisperTranscriber`
  (default, local) and a `ChirpTranscriber` seam for later.
- `elvideo/index/vision.py` — `VideoUnderstander` protocol.
  `GeminiUnderstander` (default) and `NullUnderstander` (no semantics; beats
  degrade to scene cuts with transcript only, so the pipeline still runs with no
  credentials).

`NullUnderstander` is what makes the whole pipeline testable and runnable
offline. It is also the honest fallback if a Gemini call fails mid-job.

### Edit plan

**Every `t` in a plan is source time.** The renderer derives the source→output
mapping from the resolved segments and relocates captions and overlays itself.
The agent never performs timeline arithmetic, so drift between a caption and its
audio is not expressible.

| Op | Status | Notes |
|---|---|---|
| `keep` | fixed | multiple keeps **union**, then intersect once |
| `cut` | unchanged | |
| `reorder` | safe now | reorders beats, which are speech-complete |
| `remove_silence` | unchanged | |
| `remove_filler` | unchanged | |
| `caption` | changed | source-time, auto-relocated, escaping fixed, word-wrapped |
| `overlay_text` | changed | source-time, auto-relocated |
| `reframe` | **new** | `{"op":"reframe","aspect":"9:16","mode":"subject"\|"center"}` |
| `music` | **new** | `{"op":"music","track":"path","gain_db":-18,"duck":true}` |

`reframe` and `music` are promoted out of `RESERVED_V2_OPS`.

### Keep semantics

`keep` ops are gathered across the plan, unioned into a disjoint sorted range
set, and intersected against the segment list **once**, at the position of the
first `keep`. Ordering relative to `cut` is preserved: a `cut` before the first
`keep` applies to the full timeline; a `cut` after applies to the kept material.

### Render

One `filter_complex`, extended:

```
[0:v] trim/concat → reframe(crop,scale) → subtitles(.ass) → drawtext → [vout]
[0:a] atrim/concat ─┬─────────────────────────────────────────────────┐
                    └─ sidechain key ─▶ [music] compand ──▶ amix ──▶ loudnorm → [aout]
```

- **Reframe** is `crop` + `scale` using the beat's `crop_center`, clamped so the
  crop window stays inside the frame. Static centre per beat.
- **Music** is mixed under the dialogue with `sidechaincompress` keyed off the
  speech track. Licensed/royalty-free tracks only.
- **Loudness becomes two-pass**: measure with `loudnorm print_format=json`, then
  apply with the measured values. The validator then asserts the delivery target
  independently, so the gate can actually fail.

### Validators

- `fact-safe` — unchanged in spirit; every content token in caption/overlay text
  must trace to the transcript or `allowed_facts.txt`.
- `brand-safe` — unchanged.
- `technical` — duration window, min caption dwell, loudness measured against an
  independent target. Reports **all** findings rather than returning on the
  first failure.
- `sync` — **new.** Because captions are source-pinned, the renderer knows each
  caption's source span. This asserts the caption text matches the words
  actually spoken in that span (token overlap above a threshold). This is the
  check that catches "fact-safe but on the wrong beat".

### Error handling

Plan-resolution failures raise `PlanError`, caught at the CLI boundary and
printed as a single agent-readable line with non-zero exit:

```
PLAN ERROR: resolved timeline is empty — keep ops [0.0,1.5] and [3.3,4.6] match no beat
```

No tracebacks on user-input errors. Tracebacks remain for genuine internal bugs.

### Testing

The existing suite passes while the primary workflow is broken, so it is
replaced, not extended.

- `resolve()` unit tests — multi-keep union, keep+cut ordering, reorder,
  source→output mapping, empty-result error. Pure functions, fast; these would
  have caught defect 1.
- ASS generation test — asserts no stray backslash reaches the `.ass` for text
  containing commas, braces and newlines; would have caught defect 2.
- Boundary-snapping test — asserts beats end on sentence ends given a synthetic
  word list; guards defect 3.
- Caption relocation test — a caption pinned to source words lands at the right
  output time after a cut; guards defect 4.
- Golden render test that **actually cuts**: two disjoint keeps, assert output
  duration equals the sum of the kept ranges.
- Loudness test — assert the validator fails on a deliberately hot render.
- End-to-end test on a ~20s real clip, marked `slow`, using `NullUnderstander`
  so it needs no credentials.

## Risks

- **No Gemini credentials exist on the target machine** (no `GEMINI_API_KEY`, no
  `gcloud`, no Vertex config). The `GeminiUnderstander` path cannot be executed
  or verified until they are configured. Everything else is testable offline via
  `NullUnderstander`.
- **XPRIZE requires a Google Cloud product.** Gemini via Vertex AI counts
  unambiguously; Gemini via AI Studio is arguably just an API. Use Vertex, or
  keep Cloud Storage/Firestore in the path.
- **Reframe quality** with a static per-beat crop centre will be visibly worse
  than subject tracking on fast-moving footage. Accepted for v1; the field is
  per-beat so a tracker can refine it later without a schema change.
