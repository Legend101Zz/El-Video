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

## H2 — The bottleneck is segment granularity, not retrieval strength

**Claim.** Published retrieval numbers are bad because the *unit* being
retrieved is wrong, not because the retrievers are weak. Fix the atom and
retrieval gets easier without a better model.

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

**What it predicts.** Our Recall@1 at beat granularity should beat VideoAgent's
**44–49%** at shot granularity, using nothing more exotic than text embeddings
plus hard predicate filters.

**How to falsify.** Build the eval harness (ARCHITECTURE_V2 §8), label 5 jobs,
measure. If we land at or below 45%, H2 is wrong and retrieval genuinely needs
better models.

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
   concluded they "do not complete real-world post-production tasks"
   effectively. Sobering, and worth quoting internally whenever optimism creeps
   in.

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
5. **Publish our own numbers.** Binding Recall@1, unbound rate, gate yield,
   fraction-usable-without-editing. Against Opus Clip's 60–70% and VideoAgent's
   44–49%.
6. **Reconsider full autonomy.** OpenMontage's traction and AgenticVBench's
   verdict both point at directable-with-gates rather than fire-and-forget. The
   XPRIZE rewards "AI executing key decisions," not zero humans — and a
   confidence-gated escalation is explicitly allowed.

---

## The one thing to test first

**H2, via the eval harness.** Everything else is architecture that can be
rearranged. H2 is a factual claim about whether beat-granularity retrieval beats
shot-granularity retrieval, and it is the load-bearing assumption under the
whole binding design.

Cost: label 5 jobs by hand, measure Recall@1. Maybe a day.

If beats beat 49%, the architecture is sound and we build it out.
If beats land at 30%, no amount of storyboard structure saves us and we need to
rethink retrieval before writing another line.

Do that before Step 3.

---

## Sources added since RESEARCH_2026-07.md

- [SVHighlights: Towards Extremely Long Sport Video Highlight Detection (2606.06926)](https://arxiv.org/html/2606.06926v2)
- [AgenticVBench: Can AI Agents Complete Real-World Post-Production Tasks? (2605.27705)](https://arxiv.org/pdf/2605.27705)
- [CineBench / CineAgents: Instruction-driven Cinematic Video Compilation (2604.10456)](https://arxiv.org/abs/2604.10456)
- [From Long Videos to Engaging Clips (2507.02790)](https://arxiv.org/pdf/2507.02790)
- [AutoCut: End-to-end advertisement video editing (2603.28366)](https://arxiv.org/pdf/2603.28366)
- [IVEBench (2510.11647)](https://arxiv.org/html/2510.11647) · [VEFX-Bench (2604.16272)](https://arxiv.org/abs/2604.16272v2)
- [OpenMontage](https://github.com/calesthio/OpenMontage) · [HKUDS/VideoAgent](https://github.com/HKUDS/VideoAgent) · [GVCLab/CutClaw](https://github.com/GVCLab/CutClaw) · [poseljacob/agentic-video-editor](https://github.com/poseljacob/agentic-video-editor)
- [Opus Clip review, tested with real videos (2026)](https://autoposting.ai/blog/opus-clip-alternative)
