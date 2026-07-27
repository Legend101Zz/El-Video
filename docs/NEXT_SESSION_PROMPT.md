# Next-session prompt — CUTWORK v2

> Paste everything below the line into a fresh session at the repo root:
> `/Volumes/Mrigesh SSD/El-Video`

---

You are continuing **CUTWORK / El-Video**. Read these four files first, in order:

1. `docs/ARCHITECTURE_V2.md` — the design
2. `docs/HYPOTHESIS.md` — the falsifiable claims and the **Corrections** section,
   which supersedes parts of the architecture doc
3. `docs/RESEARCH_2026-07.md` — the evidence
4. `AGENT.md` — the plan contract, still current

## Where things stand

Branch `feat/cutwork-beat-index`, 9 commits, **not pushed**. **170 tests pass,
ruff clean.**

### Works, verified on real footage

Source: `/Users/comreton/Downloads/vidssave.com Volkswagen Tiguan SUV 2020 review _ carwow Reviews 720P.mp4` (428s, 720p25).

- `elvideo index` — beats derived from the transcript, scene cuts only where
  nobody speaks. 117 scene cuts → 31 beats; 23 of 24 speaking beats end on a
  complete sentence.
- `elvideo render` — produced a 39.6s **1080×1920** vertical cut from three
  disjoint `keep` ranges with 13 wrapped captions, in 23s.
- `elvideo validate` — six gates. `sync` was demonstrated catching a caption
  moved to the wrong moment that `fact-safe` passes cleanly.
- `elvideo grid` — **new.** On a synthesised 128 BPM bed: 12 slots, **11/11
  boundaries on a downbeat, 0ms alignment error**, every slot exactly two bars.
  Speech fallback works on the real Tiguan index.
- `elvideo.edit.captions.chunk_words()` — **new.** Non-overlapping caption ops
  in source time, verbatim text.

### Does not work / never run

- **`GeminiUnderstander` has never made a live call.** No `GEMINI_API_KEY`, no
  `gcloud`, no Vertex config. Only its response parsing is unit-tested.
  **This still blocks everything semantic.**
- Every beat therefore has empty `summary`/`visual`/`topics` and `interest: 0.0`.
  HIVE's ablation says highlight detection is the single biggest component of
  edit quality (VEI 4.01 → 2.74 without it), and `interest` *is* that component.
- Reframe uses a static centre crop and it visibly hurts: in the rendered short
  the presenter is sliced at the frame edge and the photo he holds up for the
  video's main joke is half out of shot.
- `music` op is wired into the filtergraph but has **never rendered with a real
  track**. The grid exists; nothing consumes it yet.
- No corpus, no storyboard, no binding. Single asset only.

---

## Your job, in this order

### Step 0 — unblock Gemini. Nothing else matters until this works.

1. Check for `GOOGLE_CLOUD_PROJECT` (Vertex, preferred) or `GEMINI_API_KEY`. If
   neither is set, **stop and tell the user.** Do not mock it and report
   success. Use Vertex — the XPRIZE requires a Google Cloud product and Vertex
   unambiguously is one; a bare API key is arguable.
2. `pip install -e '.[gemini]'`
3. Index the Tiguan video with `--understander gemini` at
   `media_resolution: low` (100 tokens/s vs 300; 2509.16811 got expert-rated
   indexes at 480p/1fps, which is *below* what low gives you).
4. **Look at the output.** Are `topics` sensible for a car review? Is
   `crop_center` tracking the presenter? Print beats and check.
5. Re-render the vertical short with `mode: "subject"`, **extract frames, and
   compare framing against the centre-crop baseline.** If the presenter is
   still cut off, say so.
6. Report measured cost and latency. Do not estimate.

### Step 1 — connect the grid to the renderer

The grid exists but nothing uses it. This is the cheapest path to a visible
quality jump, and it needs no credentials.

- Render a cutdown whose `keep` ranges are chosen to match slot durations, with
  `music` laid under it, and **verify cuts land on the beat in the finished
  file** — not just in `grid.json`.
- Get a real royalty-free track. The synthetic click bed proved the maths; it
  proves nothing about real music, whose beat tracking is far harder.
- This is the first end-to-end test of the `music` op.

### Step 2 — corpus

- `schemas/asset_corpus.schema.json`; extend `beat_index.schema.json` with
  `asset`, `shot_size`, `motion`, `exposure`, `has_speech`, `has_faces`,
  `camera`, `embedding` (ARCHITECTURE_V2 §2.2).
- Per-asset indexing with **content-hash caching** — adding one video must
  re-index only that video.
- `elvideo index --corpus assets.json -o corpus_index.json`
- Images as **zero-duration beats** (`t_end: null`), duration assigned at bind.
- `motion` and `exposure` are local and free. Do not pay Gemini for them.

### Step 3 — measure, before building the binder

Two experiments. **Do both before writing storyboard/binding code.**

**A. Context retention (half a day, and possibly the most valuable thing here).**
AgenticVBench tested 7 models across 5 harnesses — Claude Code, Codex CLI,
Gemini CLI, OpenCode, OpenClaw, i.e. exactly this setup — on 100 real
post-production tasks. On **Repurpose** (long video → short, our exact task) the
best agent scored **0.30 against a human 0.95**, and **83% of failures were
long-context information loss.** Not retrieval. Not planning. Not taste.

Test it directly: ask factual questions about beat 27 of a 15-minute video, once
with the index on disk and once with the video in context. If the index wins
clearly, that is the most defensible claim this project has and it belongs in
the XPRIZE narrative.

**B. Retrieval A/B (about a day).** `HYPOTHESIS.md` H2 says: retrieve at beat
granularity, then trim to frames within the beat.

**Do not benchmark against a published number.** An earlier draft said to beat
VideoAgent's Recall@1 of 44–49%; CineBench evaluates VideoAgent directly and
scores it *worst of every method tested* (Precision 17.86, ESR 47.60%, below
plain Gemini). Those live on incompatible datasets.

Run A/B against yourself: 5 jobs, 10 slot queries each, correct beat
hand-labelled, then **A** single-stage shot retrieval vs **B** two-stage
beat-retrieve-then-trim, identical footage and models. Report Recall@1 and
unbound rate for both.

- B clearly beats A → build the binder.
- B ≈ A → the split is not earning its complexity; simplify.
- Both poor absolutely → rethink retrieval first. Calibration: AutoCut,
  purpose-trained on 700K ads, gets **0.1071** clip-rank accuracy.

Report honestly either way. A negative result is worth more than a week spent
building on an untested assumption.

### Step 4 — storyboard + bind (only after Step 3)

Per ARCHITECTURE_V2 §2.3–2.4. Report unbound rate as **ARR** (Adversarial
Rejection Rate, per CineBench, where the spread runs 12.31% to 87.23%).
`elvideo plan --explain` is a **product surface**, not a debug dump — H3 says
previewing the binding is what collapses the latency complaint, since binding
takes <5s and render takes 60s.

---

## How to work

- **TDD, strictly.** Failing test first, watch it fail for the right reason,
  then implement. This codebase has been bitten twice: the v1 suite was fully
  green while the primary documented workflow returned an empty video, and the
  grid's first alignment tests passed without testing anything.
- **Mutation-test anything important.** Break the implementation deliberately
  and confirm a test fails. That is how the vacuous grid tests were caught —
  at 120 BPM a cut forced at the 5.0s maximum lands on a beat by coincidence.
  The fixtures now use 137 BPM, whose beat period does not divide the slot
  length.
- **Verify on the real video, and look at the frames.** Every significant
  finding in this project came from running on real footage and inspecting
  output, not from reasoning about it.
- **No heavy local models.** faster-whisper (~500MB, CPU, 3m43s for 7 min)
  stays because word timings are needed. librosa is a DSP library, not a model,
  and is fine. A local VLM was tried and removed: moondream2 had not finished
  117 keyframes after 12 minutes.
- **Report honestly.** If retrieval is bad, give the number. If a stage is
  unverified, say so.

## Gotchas already paid for

- ffmpeg needs `libass` + `libfreetype` (`ffmpeg -version | grep libass`).
- ASS `Dialogue:` lines: `Text` is the final field, so **commas must not be
  escaped** — escaping renders a literal backslash on screen.
- Multiple `keep` ops **union**; they used to intersect and produce an empty
  timeline.
- `ffprobe -show_entries stream=r_frame_rate` across all streams returns
  `"25/1\n0/0"`. Always `-select_streams v:0`.
- Installing librosa **downgrades numpy** (2.5.1 → 2.4.6). Harmless here, but
  re-run the suite after any dependency change.
- `cv2` and `av` both ship `libavdevice`; the objc duplicate-class warning is
  cosmetic.
- **Whisper drops sentence punctuation in long unbroken stretches.** On the
  Tiguan video the entire driving section became **one 223-second beat**,
  effectively unselectable. Check whether Gemini's transcript segments better.
- The external SSD has disconnected mid-session before. Commit often.

## Definition of done

- [ ] A real Gemini call has run, cost and latency reported as measured
- [ ] Vertical render using Gemini `crop_center`, frames inspected and compared
      against the centre-crop baseline
- [ ] A cutdown rendered with a **real** music track, cuts verified on the beat
      in the finished file
- [ ] `corpus_index.json` from ≥2 videos and ≥1 image, caching verified
- [ ] Context-retention experiment run, result reported either way
- [ ] Retrieval A/B run, both numbers reported
- [ ] Full suite green, ruff clean, each step committed separately

Do **not** start Step 4 before Step 3 is measured.
