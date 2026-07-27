# Hypothesis — what actually determines whether this works

**Date:** 2026-07-26
**Follows:** `RESEARCH_2026-07.md`, `ARCHITECTURE_V2.md`
**Status:** falsifiable claims with cheap tests, not conclusions

---

## The reframe

Every system surveyed — academic and shipped — optimises **average output
quality**. The measurements say that is the wrong target.

Opus Clip, tested on clean single-speaker footage, finds **7 of 10 clips that
match manual selection**, and **60–70% of generated clips are usable with light
or no editing**. Those are respectable numbers. And yet the recurring user
verdict is:

> by the time I finish fixing the things that don't look right in the clip,
> I've spent as much, if not more, time than I would have creating the clip by
> myself in Premiere

A 70%-good edit is worth approximately zero, because the user must *watch the
whole thing* to discover which 30% is wrong. **The cost is not the errors. The
cost is the search for the errors.**

This is the same thing 2509.16811's Study 4 participants said (latency, no
preview, no mid-process correction) and the same thing Cardboard's founders
admitted ("hard to have verification loops for 'does this look good?'"), from
the other end.

**So the metric that determines whether this is a product is not quality. It is
cleanup cost — and cleanup cost is dominated by *localisation*, not by error
rate.**

Everything below follows from taking that seriously.

---

## H1 — Legible failure beats higher average quality

**Claim.** An edit that is 60% right but says exactly which decisions are weak
and why is worth more than one that is 75% right and opaque.

**Why I believe it.** Cleanup cost ≈ (time to *find* each error) × (number of
errors). Current tools drive the second term down and ignore the first. If the
system emits `slot 3: unbound — no beat has topics=pricing AND has_speech=true`,
the find-cost for that error is zero.

**What it predicts.** Users will accept a *lower* automated fill rate if the
gaps are named. Given a choice between "here is your video" and "here is your
video, slots 3 and 7 are weak, here's why", they take the second.

**How to falsify.** Ship both to five people. If nobody looks at the report,
H1 is wrong and we should just chase quality.

**Already supported by:** this is what the Storyboard/Bind/Prove split buys, and
it costs nothing extra to emit — the binding artifact exists anyway.

---

## H2 — Retrieve coarse, trim fine *(revised — see §Corrections)*

**Claim.** Published retrieval numbers are bad partly because the *unit* being
retrieved is wrong. Retrieve at beat granularity, then trim to frames *within*
the chosen beat. Using one granularity for both stages is the mistake.

> **Revised after a second reading pass.** The original claim was "a coarser
> atom is simply better." HIVE (2507.02790) reports the opposite pressure: its
> scene-level segmentation "may reduce the flexibility of editing" compared to
> shot-level. Both are true, acting on different stages — coarse helps
> *finding*, fine helps *trimming*. VideoAgent and CutClaw both split it exactly
> this way, which the first pass under-weighted. The architecture does not
> change (ARCHITECTURE_V2 §3 Stage 4 is already filter → rank → trim); only the
> justification does.
>
> See also **Correction 3**: the deeper bottleneck is neither granularity nor
> retriever strength, but **long-context retention**.

**Evidence, three independent sources pointing the same way:**

1. **SVHighlights (2606.06926)** finds clip-level scoring "lacks the broader
   context needed to identify highlights in long-form videos." Their fix,
   **TF-SELECTOR, is training-free**: shot boundaries → merge adjacent shots
   sharing semantic content *via transcripts* → score whole segments using
   captions + transcript + audio volume. It beats trained VTG baselines
   (+2.50 HIT@1, +2.95 IoU). VTG baselines score only **13.75–24.06 HIT@1** on
   long video.
2. **Our own measurement.** Deriving beats from the transcript instead of scene
   cuts took speech-completeness from **9% → 96%** on the Tiguan video, 117
   shots → 31 beats. Same footage, same models, better atom.
3. **LAVE (2402.10294)** failed at trimming specifically because the index
   lacked the properties users asked about. Not a retrieval failure — an
   indexing failure.

TF-SELECTOR's method is, independently, almost exactly `derive_beats`. That is
the strongest external validation this project has.

**What it predicts.** ~~Our Recall@1 at beat granularity should beat
VideoAgent's 44–49% at shot granularity.~~ **See Correction 1 — that target was
invalid.** Revised prediction: on *our own* labelled set, two-stage
beat-retrieve-then-frame-trim beats single-stage shot retrieval on the same
footage with the same models. Compare against ourselves, not a foreign dataset.

**How to falsify.** Build the eval harness (ARCHITECTURE_V2 §8), label 5 jobs,
and run the two-stage config (B) against a single-stage shot baseline (A) over
identical footage. If B ≈ A, the split is not earning its complexity. Judge on
the A/B delta, not an absolute threshold — see Correction 1 for why absolute
targets borrowed from other datasets are meaningless here.

**This is the riskiest claim in the document and the cheapest to test. Test it first.**

---

## H3 — Preview the *binding*, not the render

**Claim.** The universal latency complaint is not really about seconds. It is
about *when you find out*. Because binding is text, the user can see and correct
the whole edit before ffmpeg runs.

**Why it matters.** Every published system reports latency as the top
frustration, and none offers mid-process correction. But the expensive stage
(render, 30–60s) sits *after* the stage where all the decisions are made
(binding, <5s). Showing the binding turns a 60-second wrong answer into a
5-second correctable one.

Nobody surveyed does this — because in every other architecture the plan is an
internal agent state, not an artifact. Ours is a file.

**What it predicts.** A user shown the binding will correct 1–2 slots before
rendering, and the first render will then be acceptable. Iterations-to-accept
drops from ~3 to ~1.

**How to falsify.** If users ignore the binding view and just render, the
artifact is developer ergonomics, not product.

---

## H4 — Beat-sync is the largest quality gain per unit of effort, and it needs no model

**Claim.** Cutting on musical keypoints is most of the perceived difference
between "automatic" and "professionally cut", and it is pure DSP.

**Evidence.** CutClaw's audio-context ablation is their largest single effect:
**AV harmony 86.5 → 77.2**. Their user study (25 participants, 2,000 opinions)
gave them ~50% preference, double the runner-up. Their shipped defaults are
concrete: `AUDIO_MIN_SEGMENT_DURATION = 3.0s`, `AUDIO_MAX_SEGMENT_DURATION =
5.0s`, `VIDEO_FPS = 2`.

*(Note: our ARCHITECTURE_V2 §3 specified 1.5–5s slots and 1fps. CutClaw's
shipped values are 3–5s and 2fps. Adopt theirs as the default — they have user
studies behind them and we do not.)*

**What it predicts.** Adding the music grid alone, with no other change, moves
human ratings more than any model upgrade we could make.

**How to falsify.** Render the same edit with and without beat-anchored cuts,
blind A/B with 5 people. If nobody prefers the beat-synced version, the effect
doesn't survive contact with our footage.

---

## H5 — Deterministic gates cover more of "bad" than anyone assumes

**Claim.** The aesthetic-verification problem is real but *small*. Most of what
makes an edit embarrassing is mechanically checkable.

**Test.** Take 20 genuinely bad AI edits, classify each failure as
*deterministically checkable* (desync, reuse, overrun, unbound, loudness, black
frame, claim not in transcript) or *irreducibly aesthetic* (bad taste, wrong
mood, no rhythm).

**Prediction.** ≥70% land in the checkable bucket. If so, a Tier-0/Tier-1 gate
ladder captures most of the value and the LLM judge stays advisory — which is
where the literature says it belongs anyway (80–90% human agreement, but
"not yet strong enough to provide fully automated, reliable human-like
evaluations").

**How to falsify.** If the split is 50/50 or worse, aesthetic judgement is
load-bearing and we need a much stronger Tier 2.

---

## The open-source landscape

What exists, how it works, and how well — from reading the repos, not the
marketing.

| Project | Approach | Notable | How well |
|---|---|---|---|
| **[OpenMontage](https://github.com/calesthio/OpenMontage)** | Agent-skill architecture: Python `tools/` + YAML `pipeline_defs/` + markdown `skills/` teaching a *coding assistant* to direct. 7 stages: research→proposal→script→scene_plan→assets→edit→compose | **11.6k stars in 2 months.** Scored provider selection over 7 dimensions; approval gates; JSON checkpoints with decision logs; post-render self-review via ffprobe + frame extraction | Generation-first, not footage-first. Explicitly **cannot run autonomously** — human approval gates throughout |
| **[HKUDS/VideoAgent](https://github.com/HKUDS/VideoAgent)** | 30+ agents in an optimised DAG; Intent → Storyboard → Tool/Planning | Storyboard agent decomposes into fine-grained sub-queries. ImageBind + CLIP retrieval | **0.95 "workflow success" is composition success, not quality.** Real retrieval: **Recall@1 44–49%, IoU 19–27%**. Needs 4 API keys + 8GB GPU + multi-GB downloads |
| **[GVCLab/CutClaw](https://github.com/GVCLab/CutClaw)** | Screenwriter → Editor → Reviewer over a music skeleton. LiteLLM gateway | Music keypoints as rigid anchors (Δt≤0.1s); disjoint scene allocation; per-video deconstruction cached | Beats baselines on AV harmony 86.5 vs 79.3. README admits **"very slow runtime."** CUDA/Decord recommended |
| **[poseljacob/agentic-video-editor](https://github.com/poseljacob/agentic-video-editor)** | Director → Trim Refiner → Editor → Reviewer, Gemini + FFmpeg. **Uses `footage_index.json` and an `EditPlan`** | Declarative YAML retry gates (metric, threshold, max_retries, feedback target); **style templates** specifying segment duration, pacing, text placement, mood | Convergent with El-Video almost exactly. **No benchmarks or failure rates reported** |
| **FunClip** (Alibaba) | ASR → user selects transcript span → cut | Deliberately not agentic. Human picks | Reliable because it doesn't decide anything |
| **NarratoAI / MoneyPrinterTurbo** | Script→TTS→stock footage→assemble | Generation from a topic, not editing footage | Different problem |
| **Opus Clip** (closed) | Long→short repurposing at scale | The commercial bar | **7/10 clips match manual selection; 60–70% usable with light editing.** Misses comedic timing, cuts jokes before the punchline |

### What I take from the landscape

1. **Four independent teams converged on plan→retrieve→trim→review.** We are not
   inventing the pipeline and should not pretend to. What is unclaimed is making
   the intermediate artifacts *inspectable and checkable*.
2. **Nobody publishes failure rates for their own editor.** VideoAgent publishes
   retrieval numbers (and they are poor). CutClaw publishes ablations. Neither
   publishes "what fraction of outputs were usable." Opus Clip's 60–70% comes
   from third-party review, not the vendor. **Publishing ours would be
   differentiating on its own.**
3. **The most-starred project (OpenMontage) is the one that gave up on
   autonomy** and made human approval gates first-class. 11.6k stars says the
   market wants a *directable* tool, not an autonomous one. That is evidence for
   H1 and H3.
4. **`poseljacob/agentic-video-editor` has style templates and we don't.**
   Segment duration, pacing, text placement, mood as a reusable YAML object.
   That is a cheap, obvious win — steal it.
5. **AgenticVBench (2605.27705)** evaluated agents on real post-production and
   found large gaps to human performance. See §Corrections for the actual
   numbers — they are worse than this line originally implied, and they are
   measured on our exact harness.

---

## Corrections — second reading pass, 2026-07-26

The first pass read five papers in full and cited several more from search
snippets alone. This pass read the ones that had been cited without being read.
Two of them contradict first-pass claims.

### Correction 1 — the H2 benchmark target was invalid

The first pass set H2's target as "beat VideoAgent's Recall@1 of 44–49%."

**CineBench (2604.10456) evaluates VideoAgent directly, and it scores worst of
every method tested** — below plain Gemini:

| Method | Precision | F1 | TCS | ESR | ARR | CQ |
|---|---|---|---|---|---|---|
| Claude | 16.24 | 20.29 | 18.61% | 63.84% | 12.31% | 8.21 |
| Gemini | 30.88 | 41.59 | 37.41% | 74.11% | 23.85% | 8.67 |
| LAVE | 38.22 | 44.60 | 35.37% | 70.34% | 40.28% | 8.53 |
| MetaGPT | 43.71 | 55.73 | 46.21% | 85.93% | 52.31% | 8.85 |
| VideoAgent | 17.86 | 18.84 | 21.35% | **47.60%** | 63.31% | 7.34 |
| **CineAgents** | **62.43** | **64.13** | **52.09%** | **92.76%** | **87.23%** | **9.01** |

44–49% and 17.86 are numbers on incompatible datasets; neither is a meaningful
target for us. **Do not benchmark against a foreign dataset.** Build our own
labelled set, publish our own number, and report it as ours alone.

CineBench itself is well-constructed and worth knowing: 500+
instruction-compilation pairs from 70+ films, instructions written by
professional editors after viewing the complete film, Cohen's κ = 0.61.

### Correction 2 — H2 was too coarse

Folded into H2 above. Short version: HIVE reports that scene-level segmentation
*reduces editing flexibility* versus shot-level, which is the opposite pressure
to the one H2 originally claimed. Resolution: retrieve coarse, trim fine.

### Correction 3 — the real bottleneck is context retention, not retrieval

**AgenticVBench (2605.27705)** is the most actionable finding in either pass.
100 tasks across Assembly (18), Repair (18), Sequencing (28) and **Repurpose
(36 — our exact task)**. Evaluated across **7 frontier models × 5 harnesses**,
and the harnesses are **Claude Code, Codex CLI, Gemini CLI, OpenCode,
OpenClaw** — the exact setup this project runs on.

| Family | Best agent | Human | Gap |
|---|---|---|---|
| Assembly | 0.38 | 0.81 | 43pp |
| Repair | 0.30 | ~0.55 | 25pp |
| Sequencing | ~0.32 | ~0.75 | 43pp |
| **Repurpose** | **0.30** | **0.95** | **65pp** |

Repurpose — long video into a short deliverable — is the **worst** of the four.

Failure taxonomy for Repurpose:

| Failure mode | Share |
|---|---|
| **Long-context information loss** | **83%** |
| Temporal reasoning errors | 11% |
| Modality misalignment | 10% |
| Hallucinated grounding | 6% |

**83% of failures on our exact task are the agent losing track of what it saw** —
not retrieval, not planning, not taste.

This is the strongest available argument *for* this architecture. A persisted
external text index that the agent reads in small pieces structurally removes
the dominant failure mode, because the agent never holds the video in context at
all. It also reframes H2: the bottleneck was never really granularity or
retriever strength, it is **context retention**, and a file on disk is the fix.

Also worth measuring: **within-model harness variation reaches 20pp** on
Assembly. The harness matters nearly as much as the model.

### New support for H1

CineBench devotes **30% of its samples to an adversarial set** testing whether a
system will refuse factually impossible requests, scored as **Adversarial
Rejection Rate**. CineAgents 87.23%, MetaGPT 52.31%, LAVE 40.28%, Gemini 23.85%,
Claude 12.31%.

**Our "unbound slot" is exactly adversarial rejection.** H1 now has a published,
measured, differentiating metric behind it rather than only an argument. Report
unbound-rate as ARR and compare against that spread.

### Other findings from this pass

- **HIVE (2507.02790) ablation: highlight detection is the single biggest
  component.** VEI 4.01 → **2.74** without it, versus 3.38 without boundary
  selection and 3.51 without pruning. In our schema that is the `interest`
  field — currently **0.0 on every beat** because Gemini has never run. Another
  reason Step 0 is the blocker.
- **HIVE vs human:** VEI 4.01 vs 6.35; naive end-to-end baselines scored
  0.54–1.14. Structure closes most of the gap to naive, not to human.
- **HIVE limitation:** "not compatible with editing techniques such as
  flashbacks or non-linear storytelling."
- **AutoCut (2603.28366) is not agentic** — a trained model (RQVAE tokenisation,
  700K ads, FAISS retrieval). Its **Clips Rank Accuracy is 0.1071**. A
  purpose-trained model on 700K advertisements achieves ~11% clip-ranking
  accuracy. Sobering calibration for anyone expecting retrieval to be easy. Its
  cost figure is striking: **$0.015 vs $2.50 per 100 videos** against a GPT-4o
  pipeline.
- **CineAgents' two named failure modes** are useful vocabulary: *contextual
  collapse* (shot captions redundant or inaccurate, model loses broader context)
  and *temporal fragmentation* (matching isolated content, producing clips with
  no narrative flow).
- **SPAgent (2411.18983)** — read at last. Three phases: decoupled intent
  recognition → principle-guided route planning → capability-based model
  selection. No hard numbers available. Lower value than its prominence in the
  dossier suggests; deprioritise.

### Honest status of the reading

**Read in full, numbers extracted (9):** LAVE, 2509.16811, VideoAgent, CutClaw,
SVHighlights, AgenticVBench, CineBench/CineAgents, HIVE, AutoCut.

**Abstract only (2):** EGAgent, SPAgent.

**Cited but never read (8):** Co-Edit, IVEBench, VEFX-Bench, JAVEdit, UniVBench,
VideoWeaver, LVSum, MarkIt (PDF extraction yielded no numbers). These should be
read or dropped from the citation lists — they are currently carrying more
authority than the reading behind them justifies.

---

## What changes in ARCHITECTURE_V2

Concrete amendments, in priority order:

1. **Adopt CutClaw's shipped constants** — slots 3–5s (not 1.5–5s), sample at
   2fps (not 1fps). They have user studies; we have a guess.
2. **Add style templates** (from `agentic-video-editor`): a YAML object holding
   segment duration, pacing, text placement, mood. The storyboard planner reads
   it. Cheap, reusable per client, and it is the beginning of the "taste encoded
   as evals" moat the dossier calls for.
3. **Make the binding preview a first-class CLI surface**, not a debug dump —
   `elvideo plan --explain`. This is H3 and it is nearly free.
4. **Add TF-SELECTOR-style segment merging**: merge adjacent beats sharing
   semantic content before scoring. We already merge on transcript; extend to
   merge on topic continuity.
5. **Publish our own numbers.** Binding Recall@1, unbound rate (report it as
   **ARR**, per CineBench), gate yield, fraction-usable-without-editing. Compare
   against our own single-stage baseline — *not* against VideoAgent's 44–49%,
   which Correction 1 shows is not a comparable figure. Opus Clip's third-party
   60–70%-usable is the only external number worth holding ourselves to, because
   it measures the thing users actually feel.
6. **Reconsider full autonomy.** OpenMontage's traction and AgenticVBench's
   verdict both point at directable-with-gates rather than fire-and-forget. The
   XPRIZE rewards "AI executing key decisions," not zero humans — and a
   confidence-gated escalation is explicitly allowed.

---

## The one thing to test first

**H2, via the eval harness — but as an A/B against ourselves, not against a
published number.** Everything else is architecture that can be rearranged. H2
is the load-bearing assumption under the whole binding design.

Build one labelled set (5 jobs, 10 slot queries each, correct beat hand-marked)
and run **two** retrieval configurations over the identical footage, index and
models:

- **A — single-stage:** retrieve at shot granularity, use the shot as-is.
- **B — two-stage:** retrieve at beat granularity, then trim to frames inside
  the chosen beat.

Report Recall@1 and unbound rate for both. Cost: about a day.

- **B clearly beats A** → the architecture is sound, build Step 3 out.
- **B ≈ A** → the two-stage split is not earning its complexity; simplify.
- **Both are poor in absolute terms** → retrieval needs rethinking before more
  code. For calibration on what "poor" means: AutoCut, a model purpose-trained
  on 700K advertisements, achieves **0.1071** clip-rank accuracy. Do not assume
  a high absolute number is reachable.

Do that before Step 3.

**Second priority, and cheaper: measure context retention.** Correction 3 says
83% of failures on this task are long-context information loss. Test it directly
— ask the agent factual questions about beat 27 of a 15-minute video, once with
the index on disk and once with the video in context. If the index wins clearly,
that is the single most defensible claim this project has, and it is a
half-day's work.

---

## Sources added since RESEARCH_2026-07.md

- [SVHighlights: Towards Extremely Long Sport Video Highlight Detection (2606.06926)](https://arxiv.org/html/2606.06926v2)
- [AgenticVBench: Can AI Agents Complete Real-World Post-Production Tasks? (2605.27705)](https://arxiv.org/html/2605.27705v1)
- [CineBench / CineAgents: Instruction-driven Cinematic Video Compilation (2604.10456)](https://arxiv.org/html/2604.10456v1)
- [HIVE: From Long Videos to Engaging Clips (2507.02790)](https://arxiv.org/html/2507.02790v1)
- [AutoCut: End-to-end advertisement video editing (2603.28366)](https://arxiv.org/html/2603.28366v1)
- [SPAgent (2411.18983)](https://arxiv.org/abs/2411.18983) — abstract only
- [IVEBench (2510.11647)](https://arxiv.org/html/2510.11647) · [VEFX-Bench (2604.16272)](https://arxiv.org/abs/2604.16272v2)
- [OpenMontage](https://github.com/calesthio/OpenMontage) · [HKUDS/VideoAgent](https://github.com/HKUDS/VideoAgent) · [GVCLab/CutClaw](https://github.com/GVCLab/CutClaw) · [poseljacob/agentic-video-editor](https://github.com/poseljacob/agentic-video-editor)
- [Opus Clip review, tested with real videos (2026)](https://autoposting.ai/blog/opus-clip-alternative)
