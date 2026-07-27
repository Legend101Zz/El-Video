# Next-session prompt — CUTWORK v2, Steps 0–2

> Paste everything below the line into a fresh session at the repo root:
> `/Volumes/Mrigesh SSD/El-Video`
>
> The v1 implementation prompt this replaces is in git history (commit `9299a52`
> and earlier).

---

You are continuing **CUTWORK / El-Video**. Read these four files before doing
anything, in this order:

1. `docs/ARCHITECTURE_V2.md` — the design you are implementing
2. `docs/HYPOTHESIS.md` — the falsifiable claims under it, and the amendments
   that supersede parts of ARCHITECTURE_V2
3. `docs/RESEARCH_2026-07.md` — the evidence behind both
4. `AGENT.md` — the existing contract, still correct

**Amendments from HYPOTHESIS.md that override ARCHITECTURE_V2:**

- Slot durations are **3–5s**, not 1.5–5s; sample video at **2fps**, not 1fps.
  These are CutClaw's shipped defaults and they have user studies behind them.
- Add **style templates** (YAML: segment duration, pacing, text placement,
  mood), borrowed from `poseljacob/agentic-video-editor`.
- The binding preview is a **product surface**, not a debug dump —
  `elvideo plan --explain` must be built as a first-class command.

## Where things stand

Branch `feat/cutwork-beat-index`, 6 commits, **not pushed**. 134 tests pass,
ruff clean.

**What works, verified on real footage** (a 428s 720p carwow Tiguan review at
`/Users/comreton/Downloads/vidssave.com Volkswagen Tiguan SUV 2020 review _ carwow Reviews 720P.mp4`):

- `elvideo index` → beat index. Beats are derived **from the transcript**
  (`derive_beats`), scene cuts used only where nobody speaks. On that video:
  117 scene cuts → 31 beats, 23 of 24 speaking beats end on a complete sentence.
- `elvideo render` → deterministic ffmpeg. Produced a 39.6s **1080×1920**
  vertical cut from three disjoint `keep` ranges with 13 wrapped captions, in 23s.
- `elvideo validate` → six gates, all passing on that output. The `sync` gate was
  demonstrated catching a deliberately misplaced caption that `fact-safe` passes.
- All plan times are **source time**; the renderer relocates captions across cuts.

**What does not work / has never run:**

- **`GeminiUnderstander` has never made a live call.** No `GEMINI_API_KEY`, no
  `gcloud`, no Vertex config on this machine. Only its response *parsing* is
  unit-tested. **This blocks all of v2.**
- Everything runs with `--understander none`, so beats have empty
  `summary`/`visual`/`topics` and `interest: 0.0`.
- Reframe uses a static centre crop, and it visibly hurts: in the rendered
  short, the presenter is sliced at the frame edge and the photo he holds up for
  the video's main joke is half out of shot. `crop_center` from Gemini is the fix.
- `music` op is wired into the filtergraph but has never rendered with a real
  track.
- No corpus, no storyboard, no binding. Single asset only.

## Your job this session: Steps 0, 1, 2

### Step 0 — unblock Gemini (do this first, nothing else works without it)

1. Confirm credentials exist: `GOOGLE_CLOUD_PROJECT` (Vertex, preferred) or
   `GEMINI_API_KEY`. If neither is set, **stop and tell the user** — do not
   build around it, do not mock it and claim success.
   - Use **Vertex**, not AI Studio. The XPRIZE submission requires a Google
     Cloud product and Vertex is unambiguously one; a bare API key is arguable.
2. `pip install -e '.[gemini]'`
3. Run `elvideo index` on the Tiguan video with `--understander gemini` and
   **verify against reality**: are the `topics` sensible for a car review? Is
   `crop_center` actually tracking the presenter? Print a few beats and check.
4. Re-render the vertical short with `mode: "subject"` and compare framing to
   the centre-crop version. **Extract frames and look at them.** If the
   presenter is still cut off, the crop centres are wrong and you should say so.
5. Set `media_resolution: low` (100 tokens/s vs 300). 2509.16811 got
   expert-rated indexes at 480p/1fps, which is below what low gives you — the
   cheap setting is not a compromise.

Report the real cost and latency of that call. Do not estimate it.

### Step 1 — corpus

- `schemas/asset_corpus.schema.json` and `schemas/beat_index.schema.json` v2
  (add `asset`, `shot_size`, `motion`, `exposure`, `has_speech`, `has_faces`,
  `camera`, `embedding`; see ARCHITECTURE_V2.md §2.2).
- Per-asset indexing with **content-hash caching** — re-running a job with one
  new video must re-index only that video.
- `elvideo index --corpus assets.json -o corpus_index.json`.
- Images as **zero-duration beats** (`t_end: null`), duration assigned at bind
  time. One Gemini call for `visual`/`topics`/`shot_size`/`crop_center`.
- `motion` and `exposure` are local and free — frame-difference energy and
  mid-grey distance. Do not pay Gemini for them.

### Step 2 — music grid (highest quality-per-effort in the whole plan)

- Detect downbeats, pitch changes, spectral-energy shifts. `librosa` is fine.
- Score keypoint significance; keep prominent boundaries; emit a slot grid
  partitioning the output duration into 1.5–5s slots at musical boundaries.
- `elvideo grid <music.mp3> --duration 45 -o grid.json`
- **Verify empirically that cuts land within Δt ≤ 0.1s of a keypoint.** Write a
  test that asserts it.
- Fall back to a speech-rhythm grid (sentence ends) when no music is supplied.

CutClaw's largest single ablation was audio context — AV harmony 86.5 → 77.2.
Beat-synchronised cutting is most of what makes an edit feel professionally cut
rather than automatic. **Build this before anything in Step 3.**

## How to work

- **TDD, strictly.** Write the failing test first, watch it fail for the right
  reason, then implement. This codebase has already been bitten: the v1 suite
  was fully green while the primary documented workflow returned an empty video,
  because every test used a single `keep` and the golden render never cut
  anything.
- **Verify on the real video, not just fixtures.** Every significant finding in
  this project came from running on real footage and looking at the output.
  Extract frames. Look at them.
- **No heavy local models.** faster-whisper (~500MB, CPU) stays because word
  timings are needed and it does a 7-min video in 3m43s. Nothing else runs
  locally. A local VLM was already tried and removed: moondream2 had not
  finished captioning 117 keyframes after 12 minutes.
- **Report honestly.** If retrieval is bad, say the number. If a stage is
  unverified, say so. The most useful output of the last two sessions was
  measurements that contradicted the plan.

## Gotchas already paid for

- ffmpeg needs `libass` + `libfreetype` (`ffmpeg -version | grep libass`).
- ASS `Dialogue:` lines: `Text` is the final field, so **commas must not be
  escaped**. Escaping them renders a literal backslash on screen.
- Multiple `keep` ops **union** — they used to intersect, which produced an
  empty timeline.
- `ffprobe -show_entries stream=r_frame_rate` across all streams returns
  `"25/1\n0/0"`. Always `-select_streams v:0`.
- `cv2` and `av` both ship `libavdevice`; the objc duplicate-class warning on
  every run is cosmetic.
- Whisper drops sentence punctuation in long unbroken stretches. On the Tiguan
  video the entire driving section became **one 223-second beat**, effectively
  unselectable. A larger model or a punctuation-restoration pass would fix it —
  worth checking whether Gemini's transcript is better segmented.
- El-Video has **no caption-chunking helper**. Every agent driving it has to
  reinvent chunking, and the obvious implementation produces overlapping
  captions (padding runs into the next one). Consider adding
  `elvideo.edit.captions.chunk_words()` with the clamp built in.

## Definition of done for this session

- [ ] A real Gemini call has run, with cost and latency reported as measured
- [ ] A vertical render using Gemini `crop_center`, with frames inspected and
      framing compared against the centre-crop baseline
- [ ] `corpus_index.json` built from ≥2 videos and ≥1 image, cache verified by
      re-running with one asset added
- [ ] `elvideo grid` emitting a slot grid, with a passing test asserting the
      0.1s alignment tolerance
- [ ] Full suite green, ruff clean, each step committed separately

Do **not** start Step 3 (storyboard/bind) this session. It depends on knowing
whether the Gemini index is good enough to retrieve against, and you will not
know that until Steps 0–2 are done and measured.

## Then, before Step 3: test H2

The whole binding design rests on one claim (`HYPOTHESIS.md` H2): **retrieve at
beat granularity, then trim to frames within the chosen beat** — two stages, two
granularities.

**Do not benchmark against a published number.** An earlier draft of this file
told you to beat VideoAgent's Recall@1 of 44–49%. That was wrong: CineBench
(2604.10456) evaluates VideoAgent directly and scores it *worst of every method
tested* — Precision 17.86, ESR 47.60%, below plain Gemini. Those figures live on
incompatible datasets. Run an A/B against yourself instead.

Cheapest possible test, roughly a day:

1. Take 5 jobs (the fixture corpus in ARCHITECTURE_V2 §8).
2. Write 10 slot queries per job in the `wants` + `intent` form.
3. Hand-label the correct beat for each.
4. Run **two** configurations over identical footage, index and models:
   - **A** single-stage — retrieve at shot granularity, use the shot as-is
   - **B** two-stage — retrieve at beat granularity, then trim inside the beat
5. Report Recall@1 and unbound rate for both.

- **B clearly beats A** → architecture sound, build Step 3 out.
- **B ≈ A** → the split is not earning its complexity; simplify.
- **Both poor absolutely** → rethink retrieval first. Calibration: AutoCut, a
  model purpose-trained on 700K advertisements, gets **0.1071** clip-rank
  accuracy. Do not assume a high absolute number is reachable.

Supporting evidence: SVHighlights' TF-SELECTOR (training-free, segment-level,
merges adjacent shots by transcript) beat *trained* VTG baselines, and it is
almost exactly our `derive_beats`. And our own measurement — deriving beats from
the transcript took speech-completeness from 9% to 96% on the same footage with
the same models.

Report the number honestly either way. A negative result here is worth more than
another week building on an untested assumption.

## Cheaper and possibly more important: measure context retention

**AgenticVBench (2605.27705)** evaluated 7 frontier models across 5 harnesses —
**Claude Code, Codex CLI, Gemini CLI, OpenCode, OpenClaw**, i.e. exactly this
setup — on 100 real post-production tasks. On **Repurpose** (long video → short
deliverable, our exact task) the best agent scored **0.30 against a human 0.95**,
the worst gap of four task families.

And **83% of Repurpose failures were long-context information loss.** Not
retrieval. Not planning. Not taste. The agent loses track of what it saw.

That is the strongest available argument for this whole architecture: a
persisted text index read in small pieces means the agent never holds the video
in context, which structurally removes the dominant failure mode.

**Test it directly, half a day:** ask factual questions about beat 27 of a
15-minute video, once with the index on disk and once with the video in context.
If the index wins clearly, that is the most defensible claim this project has —
and it is worth putting in the XPRIZE narrative.

Also worth noting: within-model **harness variation reached 20pp**. Which
harness you run under matters nearly as much as the model.
