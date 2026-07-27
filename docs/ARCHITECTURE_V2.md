# CUTWORK v2 — Storyboard / Bind / Prove

**Status:** design, not yet built
**Date:** 2026-07-26
**Evidence:** `docs/RESEARCH_2026-07.md`
**Builds on:** El-Video v1.5 (beat index, typed EDL, source-time plans, hard gates)

**Target:** the user drops in several videos (each ≤15 min) and some images,
writes a prompt, and gets a finished edit.

---

## 1. The one idea

Every system we surveyed fuses two questions that should be separate:

> *What does this edit want?* and *what does the footage have?*

CUTWORK v2 separates them and makes the join an explicit, inspectable artifact.

```
prompt + music ──▶ STORYBOARD   (slots: what the edit wants, with durations)
                        │
asset corpus  ──▶ BEAT INDEX    (what the footage has)
                        │
                        ▼
                    BINDING      (slot → beat, scored, with a reason)
                        │
                        ▼
                     EDL ──▶ render ──▶ PROOF (gate ladder)
```

**The storyboard is written before any footage is examined.** Its slot durations
come from the music, not from the clips. Binding is a separate pass that assigns
a real beat to each slot.

### Why this is the right cut

- **Multi-asset falls out for free.** The planner never knows how many videos
  exist. Adding a fourth video or a folder of stills changes only the candidate
  pool that binding searches. No planner change, no prompt change.
- **Failure becomes legible.** A bad edit is now a *named* condition: slot 7
  is unbound, or bound at score 0.2. Compare to a monolithic planner, where a
  bad edit is just... bad.
- **Iteration is cheap.** "Make it punchier" rewrites the storyboard and
  re-binds. It does not re-index. Re-indexing is the expensive part and it is
  now touched once per asset, ever.
- **The repair loop has a target.** Retrieval for this task is weak everywhere
  it has been measured, so assume a large share of first-pass bindings are
  wrong. Repair operates on bindings — a text artifact — never on pixels.

This is a synthesis, not an invention: VideoAgent and CutClaw both plan shots
before selecting footage. What is ours is making the **binding a first-class,
persisted, checkable artifact** with a deterministic gate ladder over it, rather
than an internal step inside an agent loop.

> **The strongest evidence for this shape arrived after the doc was written.**
> AgenticVBench (2605.27705) evaluated 7 frontier models across 5 harnesses —
> including Claude Code, Codex CLI and OpenCode, i.e. exactly this setup — on
> 100 real post-production tasks. On **Repurpose** (long video → short
> deliverable, our exact task) the best agent scored **0.30 against a human
> 0.95**, the worst of four task families. And **83% of those failures were
> long-context information loss** — not retrieval, not planning, not taste.
>
> A persisted text index read in small pieces means the agent never holds the
> video in context at all, which structurally removes the dominant failure mode.
> See `HYPOTHESIS.md` Correction 3.

---

## 2. Data model

### 2.1 Asset corpus

```jsonc
{
  "corpus_id": "job_2026_07_26_a",
  "assets": [
    {"id": "vid_00", "kind": "video", "path": "...", "duration": 712.4, "fps": 25},
    {"id": "vid_01", "kind": "video", "path": "...", "duration": 388.0, "fps": 30},
    {"id": "img_00", "kind": "image", "path": "...", "w": 4032, "h": 3024},
    {"id": "mus_00", "kind": "music", "path": "...", "duration": 45.0, "licence": "..."}
  ]
}
```

Hard cap of 15 min per video is load-bearing: it means **one video = one global
context block**, matching the 15-minute global tier in
[2509.16811](https://arxiv.org/abs/2509.16811). No hierarchical summarisation
needed. This cap is a feature — do not raise it casually.

### 2.2 Beat — extended from v1

v1's beat gains an `asset` field and the properties LAVE's agent failed for want
of. Recall LAVE's users could not ask for edits based on "brightness, motion"
because the index did not record them: **the index's fidelity ceiling is the
agent's capability ceiling.**

```jsonc
{
  "id": "vid_01/beat_007",
  "asset": "vid_01",
  "t_start": 41.2, "t_end": 46.8,

  // v1 fields
  "transcript": "this car actually starts from around £22,500",
  "summary": "host states the entry price",
  "visual": "man beside a silver SUV on a wooded road",
  "topics": ["pricing", "exterior"],
  "speech_complete": true,
  "interest": 0.82,
  "quality": 0.91,
  "crop_center": [0.42, 0.55],

  // v2: filterable properties. Every one of these exists because an agent
  // will be asked to select on it.
  "shot_size": "medium",        // wide | medium | close   (Gemini)
  "motion": 0.23,               // 0-1, frame-difference energy (local, free)
  "exposure": 0.71,             // 0-1, mid-grey distance     (local, free)
  "has_speech": true,
  "has_faces": true,
  "camera": "handheld_pan",     // Gemini
  "embedding": [/* 768f */]     // for retrieval; see §4
}
```

**Images are zero-duration beats.** An image beat has `t_start: 0`, `t_end:
null`, and gains its duration from the slot that binds it (rendered as a Ken
Burns push over the slot's length). This is the whole of the image story — no
separate code path, no separate planner branch.

### 2.3 Storyboard — what the edit wants

Produced from `prompt + music`, **before the corpus is consulted**.

```jsonc
{
  "brief": "punchy 45s reel showing the car is practical and good value",
  "grid_source": "mus_00",
  "slots": [
    {
      "slot": 0,
      "t_start": 0.0, "t_end": 3.4,        // OUTPUT time, from music keypoints
      "role": "hook",
      "intent": "the single most arresting visual, no talking",
      "wants": {"shot_size": "wide", "has_speech": false, "motion": ">0.4"},
      "narration": null,
      "required": true
    },
    {
      "slot": 1,
      "t_start": 3.4, "t_end": 7.1,
      "role": "claim",
      "intent": "presenter states the price",
      "wants": {"topics": ["pricing"], "has_speech": true},
      "narration": null,
      "required": true
    }
  ]
}
```

`wants` is a **declarative filter over indexed beat fields** — not free text.
This is deliberate: it is machine-checkable, it cannot hallucinate a property
that doesn't exist, and a binding can be *explained* by which predicates matched.
Free-text intent is kept alongside for the semantic half of scoring.

### 2.4 Binding — the join

```jsonc
{
  "bindings": [
    {"slot": 0, "beat": "vid_01/beat_012", "t": [88.0, 91.4],
     "score": 0.81, "matched": ["shot_size", "has_speech", "motion"],
     "why": "wide exterior, no speech, motion 0.62"},
    {"slot": 1, "beat": null, "score": 0.0,
     "unbound_reason": "no beat has topics=pricing with has_speech=true"}
  ]
}
```

An unbound slot is a **first-class, reportable state**, not an exception. It is
the thing the repair loop and the user-facing "I couldn't find X" message are
both built on.

---

## 3. Pipeline

```
                       ┌─────────────────────────────────────┐
 assets ──▶ INGEST ──▶ │ BEAT INDEX  (once per asset, cached) │
                       └─────────────────────────────────────┘
                                      │
 music  ──▶ GRID ──────┐              │
 prompt ──▶ PLAN ──────┴──▶ STORYBOARD│
                                │     │
                                ▼     ▼
                              BIND (retrieve → score → assign)
                                │
                                ▼
                          COMPILE → EDL (v1 typed ops, source time)
                                │
                                ▼
                             RENDER (ffmpeg, deterministic)
                                │
                                ▼
                          PROVE (gate ladder §6)
                                │
                     fail ◀─────┴─────▶ pass ──▶ deliver
                       │
                       └─▶ REPAIR (§7) — rebinds, never re-renders blindly
```

### Stage 1 — INGEST / BEAT INDEX (once per asset)

Per video, in one Gemini call at **`media_resolution: low`** (100 tokens/s, vs
300 standard; ≈$0.11/hr on Flash, batch halves it again):

1. Local, free: scene cuts (PySceneDetect), transcript + word timings
   (faster-whisper), motion, exposure, quality.
2. Beats derived from the transcript as in v1 (`derive_beats`), scene cuts only
   where nobody speaks.
3. One Gemini pass over the whole ≤15-min video returning per-beat `summary`,
   `visual`, `topics`, `shot_size`, `camera`, `interest`, `crop_center`.
4. **Refinement pass** reconciling beat-level detail against the whole-video
   synopsis. This is not optional: 2509.16811's ablation showed detail collapse
   from **4.46 → 2.39** without it.
5. Embed each beat's `summary + visual + transcript` for retrieval.

Images: single Gemini call for `visual`, `topics`, `shot_size`, `crop_center`.

**Cached by content hash.** Re-running a job with one new video re-indexes only
that video.

### Stage 2 — GRID (music → slot durations)

Following CutClaw, whose largest ablation was audio context (AV harmony
86.5 → 77.2):

1. Detect downbeats, pitch changes, spectral-energy shifts.
2. Score keypoint significance, keep prominent boundaries.
3. Emit a **slot grid**: a partition of the output duration at musical
   boundaries, each 1.5–5s.

Cuts land within **Δt ≤ 0.1s** of a keypoint. **This is the highest-leverage
single feature for "awe"** — beat-synchronised cutting is most of what separates
a cut that feels professional from one that feels automatic.

With no music supplied, fall back to a speech-rhythm grid (slot boundaries at
sentence ends), which is v1's behaviour.

### Stage 3 — PLAN (prompt → storyboard)

One LLM call. Input: the brief, the slot grid, the **corpus manifest** (asset
list + topic vocabulary + counts — *not* the full index), and a role vocabulary
(`hook`, `claim`, `proof`, `detail`, `turn`, `payoff`, `cta`).

Output: a `role`, `intent`, and `wants` filter per slot.

Passing only the manifest, not the whole index, is what keeps this call small
and what keeps the planner honest — it cannot pre-select a clip it likes, it can
only describe what it needs.

> **Guard, from LAVE:** users found storyboard justifications "grammatically
> correct but somewhat nonsensical artistically." The planner may emit `intent`
> freely, but any *reason* shown to a user must cite a `wants` predicate that
> actually matched. No ungrounded narration.

### Stage 4 — BIND (storyboard × index → bindings)

Per slot, in order of `required` then grid position:

1. **Filter** — hard predicates from `wants` over indexed fields. Cheap, exact.
2. **Rank** — cosine similarity of `intent` against beat embeddings, then
   `w₁·similarity + w₂·interest + w₃·quality − w₄·reuse_penalty`.
3. **Trim** — pick the sub-window of the beat matching slot duration, maximising
   quality and (where a subject is named) subject presence — CutClaw's
   `α·aesthetic + β·presence`.
4. **Assign**, marking the source beat consumed.

**Disjoint allocation** (CutClaw): a beat binds at most once. Reuse is the most
obvious tell of a machine edit, and it is free to prevent.

If no candidate clears the score floor, leave the slot **unbound** and record
why. Do not bind something bad — an honest hole is repairable, a bad bind is
not detectable downstream.

### Stage 5 — COMPILE → EDL

Bindings compile to the **existing v1 typed EDL**, unchanged: `keep`, `cut`,
`reorder`, `caption`, `overlay_text`, `reframe`, `music`. All times source time.

This is the seam that makes v2 tractable: everything below COMPILE already
exists, is tested, and works. v2 is entirely upstream of the renderer.

New ops needed: `image_insert` (already reserved) and `transition`.

---

## 4. Retrieval

Assume it is the weakest link. Every measurement available says so, though no
two are on comparable datasets: VideoAgent reports Recall@1 44–49% on
Shot2Story yet scores Precision 17.86 on CineBench (below plain Gemini's 30.88);
AutoCut, purpose-trained on 700K advertisements, reaches 0.1071 clip-rank
accuracy. Treat all of these as evidence that retrieval is hard, and none of
them as a target.

- **Hybrid, not pure vector.** Hard predicate filter first (exact, explainable),
  embedding rank second. A pure-embedding system cannot answer "no beat has
  pricing *and* speech," which is exactly the message that makes an unbound slot
  actionable.
- **Embed text, not pixels.** Beats already carry `summary + visual +
  transcript`. Text embeddings are cheap, debuggable, and let a user read why
  something matched. Revisit CLIP/ImageBind only if text retrieval measurably
  plateaus.
- **Corpus-wide, asset-blind.** Ranking never prefers a video for being first.
- **Log every bind's top-5 with scores.** This is the dataset for the eval
  harness in §8, and it costs nothing to collect now.

---

## 5. What we keep from v1

Unchanged, and the reason this is a 3-week project and not a rewrite:

| Component | Status |
|---|---|
| Typed EDL + pydantic schema | keep, add 2 ops |
| Source-time rule + caption relocation | keep — becomes more important with multi-asset |
| Deterministic ffmpeg render | keep |
| `derive_beats` from transcript | keep, per asset |
| fact-safe / sync / brand / technical gates | keep, extend |
| `PlanError` agent-readable failures | keep, extend to bind failures |
| Local quality metric | keep |

---

## 6. The gate ladder — the strategic bet

Cardboard's founders, on Launch HN:

> it's hard to have verification loops for things like "does this look good?"

Correct, and unsolved. But **most of what makes an edit embarrassing is not
aesthetic — it is checkable.** So we push everything we can into deterministic
gates and reserve the model only for the residue.

**Tier 0 — structural.** Free, pure functions, always run.
- every `required` slot is bound
- no beat bound twice
- bound duration matches slot duration within tolerance
- cuts land within Δt ≤ 0.1s of a music keypoint
- timeline has no overlap or gap

**Tier 1 — deterministic media.** Runs on the rendered file.
- `sync` — caption text matches the speech under it *(v1, built)*
- `fact-safe` — every claim traces to transcript or allowed facts *(v1, built)*
- `brand-safe` — banned words, required disclaimers *(v1, built)*
- `technical` — duration, caption dwell, loudness *(v1, built)*
- new: no black/frozen frames, no clipped audio, reframe subject in-frame

**Tier 2 — advisory.** LLM judge on aesthetic and narrative coherence. Scores
1–10, **logged, never blocking.** LLM-judge agreement with humans is 80–90% at
500–5000× lower cost, but the literature is explicit that multimodal judges are
not yet reliable enough to automate the decision. A Tier-2 score below threshold
routes to human review; it does not fail the job.

Tiers 0 and 1 are where the differentiation lives. They are cheap, they are
honest, and no competitor we surveyed has them.

---

## 7. Repair loop

Triggered by any Tier 0/1 failure. **Operates on the binding, never on pixels.**

```
unbound required slot
  ├─ 1. relax the weakest wants predicate, re-rank      (cheap, automatic)
  ├─ 2. widen to adjacent beats in the same asset       (CutClaw's neighbourhood expansion)
  ├─ 3. try an image beat with Ken Burns
  ├─ 4. merge the slot into its neighbour, re-time the grid
  └─ 5. surface to the user: "no footage shows X — send one, or I'll drop it"

Tier-1 failure
  ├─ sync fail      → recompute caption from the bound beat's own words
  ├─ loudness fail  → lower music gain_db, re-render audio only
  └─ duration fail  → re-time grid, rebind affected slots only
```

Bounded: **3 repair rounds**, then deliver best-effort with an explicit report
of what is wrong. Never loop silently — 2509.16811's study participants named
latency and the absence of mid-process correction as their top frustrations.

---

## 8. Evaluation

Without this we are guessing. Build it early, it is cheap.

- **Fixture corpus:** 5 jobs — a talking-head review, a silent product shoot, a
  mixed video+images set, a multi-video set, a no-music set.
- **Binding accuracy:** slot → beat, human-labelled once. Report Recall@1 and
  unbound rate, the latter as **ARR** (Adversarial Rejection Rate, per
  CineBench). **Benchmark against our own single-stage baseline, not a published
  figure** — cross-dataset numbers are not comparable. Publish ours regardless;
  nobody else publishes their own failure rate.
- **Gate yield:** how many Tier 0/1 failures per job, and how many the repair
  loop fixes. This is the autonomy ratio your XPRIZE narrative needs.
- **Human rating:** 1–5 on watchability and professionalism, against the
  published baselines (human 4.38 / AI 2.75 on professionalism).

---

## 9. Cost and latency budget

For a representative job — 4 videos × 12 min, 10 images, 45s output:

| Stage | Cost | Latency | Notes |
|---|---|---|---|
| Index (48 min, low-res) | ~$0.05–0.10 | 4–8 min | **once per asset, cached** |
| Whisper (local) | 0 | ~2 min/video, parallel | |
| Grid | 0 | <5s | local DSP |
| Plan | <$0.01 | 5–15s | one call, manifest only |
| Bind | ~0 | <5s | local vector + filter |
| Render | 0 | 30–60s | ffmpeg |
| Gates | <$0.01 | 20–40s | Tier 2 only is billed |
| **Repair round** | ~0 | **~60s** | rebind + re-render only |

**Cost is a non-issue. Latency is the product problem.** First-run is dominated
by indexing; every subsequent iteration is ~1 minute. That asymmetry should be
exposed in the UX: index on upload, in the background, before the user has
finished typing their prompt.

---

## 10. Honest risks

1. **Retrieval may be poor in absolute terms.** Reported figures across the
   literature are low and mutually incomparable (see §4). Our hybrid filter
   should help because the `wants` predicates are exact, but this is a bet.
   §8 exists to measure it early, as an A/B against ourselves.
2. **"Awe" is mostly the music grid.** If beat-sync is wrong, nothing else
   rescues it. Build and verify the grid before anything else in v2.
3. **The planner will hallucinate intent.** LAVE observed it directly. The
   `wants`-must-be-a-real-predicate rule is the mitigation; it needs enforcing in
   the schema, not in a prompt.
4. **Professionalism gap is real and published**: 4.38 human vs 2.75 AI. We
   should target *watchability* (3.94 vs 4.28 — nearly closed) and be honest
   that we do not match a human editor on craft.
5. **Gemini remains unexercised.** Still no credentials. Everything above
   assumes a working Vertex path that has never run. **This is the first thing
   to unblock and it blocks the entire v2.**
6. **Scope.** v2 as written is bigger than three weeks. §11 orders it so that
   each step ships something usable alone.

---

## 11. Build order

Each step is independently shippable. Stop anywhere and you still have a
working product.

**Step 0 — unblock Gemini.** Vertex credentials, run `GeminiUnderstander` on the
Tiguan video, verify `crop_center` improves the reframe we already know is bad.
*Nothing else starts until this works.*

**Step 1 — corpus.** `asset_corpus.json`, per-asset beat index with content-hash
caching, `elvideo index --corpus`. Multi-video, no planner yet.

**Step 2 — music grid.** Keypoint detection → slot grid. Verify cuts land within
0.1s. Ship as `elvideo grid`. **Highest quality-per-effort in the whole plan.**

**Step 3 — storyboard + bind.** The `wants` schema, hybrid retrieval, binding
artifact, unbound reporting. Ship as `elvideo plan --brief`.

**Step 4 — Tier 0 gates + repair.** Slot coverage, no-reuse, beat alignment.
Bounded 3-round repair.

**Step 5 — images.** Zero-duration beats, `image_insert`, Ken Burns.

**Step 6 — eval harness.** Fixture corpus, binding accuracy, gate yield.

**Step 7 — Tier 2 advisory judge.** Last, because it is the least reliable and
the least differentiating.
