# Research findings — agentic video editing, July 2026

Compiled for the CUTWORK v2 architecture. Every finding here changed a decision
in `ARCHITECTURE_V2.md`; anything that didn't is omitted.

Target being designed for: **user supplies several videos (each ≤15 min) plus
images, writes a prompt, gets a finished edit.**

---

## The eight findings that drove the design

### 1. Invert the pipeline: storyboard first, retrieve second

VideoAgent ([2606.23327](https://arxiv.org/abs/2606.23327)) runs
**shot planning → visual retrieval → fine-grained trimming**. The planner writes
a storyboard in natural language describing the shots it *wants*, and only then
matches those descriptions against available footage via cross-modal embeddings.

This is the single most important structural finding. Everything else about
multi-asset input follows from it: once the plan is a list of *wanted shots*
rather than *chosen timestamps*, adding a second video, a third, or a folder of
stills changes nothing about the planner — only the candidate pool it binds
against.

CutClaw ([2603.29664](https://arxiv.org/abs/2603.29664)) independently arrives at
the same shape: a Playwriter agent emits shot specifications
`p_i = (duration, source_scene, semantic_description)` before any footage is
selected.

**Design consequence:** the plan is split into a *storyboard* (what the edit
wants) and a *binding* (which real beat fills each slot).

### 2. Retrieval is the bottleneck, and it is not close

VideoAgent's own numbers: **Recall@1 44–49%**, **IoU 19–27%** on Shot2Story;
47.13% recall / 19.75% IoU on their VideoRepurpose benchmark. This is the
best-published number for exactly the task we are building.

**Design consequence:** do not architect as though retrieval works. Assume ~50%
of slots bind wrongly on the first pass. The system needs (a) a repair loop,
(b) explicit unfilled-slot reporting, and (c) a human override path. Treating
retrieval as reliable is the fastest way to ship something embarrassing.

### 3. The index's fidelity ceiling is the agent's capability ceiling

LAVE ([2402.10294](https://arxiv.org/abs/2402.10294), IUI 2024 — note: IUI, not
CHI as our dossier records) ran an 8-participant study. The most-praised feature
was **semantic retrieval over footage**. The worst failure was **trimming**:

> the LLM could not reliably extract segments based on visual properties not
> captured in the textual frame captions (brightness, motion)

The agent could not act on what the index did not record. Users also reported
storyboard justifications that were "grammatically correct but somewhat
nonsensical artistically" — hallucinated narrative logic.

**Design consequence:** index every property the agent will be asked to filter
on — motion, exposure, faces present, speech present, framing — not just a
caption. And never let the agent narrate a *reason* that isn't grounded in an
index field.

### 4. Two-tier segmentation at 480p / 1fps, then a refinement pass

The prompt-driven agentic editing system
([2509.16811](https://arxiv.org/abs/2509.16811)) segments into **15-minute
blocks for global narrative and 5-minute scenes for detail**, downsampled to
**480p at 1 fps**, with guided memory compression between tiers and a
**cross-granularity fusion** pass that reconciles the two.

The ablation is the important part: removing the refinement pass dropped their
detail score from **M=4.46 to M=2.39** — back to raw-Gemini level. The
refinement pass is not polish, it is most of the value.

Their 15-minute block size is exactly our stated per-video cap. That is a
convenient coincidence: **one video = one global block.**

### 5. Low media resolution is a ~3× cost lever, and it is enough

Gemini bills video at **100 tokens/second at low media resolution vs 300 at
standard**; reported cost lands near **$0.11 per hour of footage** on Flash, and
batch mode roughly halves it again.

Cross-checked against finding 4: 2509.16811 got expert-rated indexes at 480p/1fps,
which is *below* what low-resolution Gemini gives you. So the cheap setting is
not a compromise — it is the setting the published work used.

**Rough economics for our target job** (say 4 videos × 12 min = 48 min):
~48 × 60 × 100 ≈ 288k tokens for a full-fidelity pass. Under a cent to a few
cents on Flash. Indexing cost is not a design constraint; **latency is.**

### 6. Music is the temporal skeleton, and it is where "awe" comes from

CutClaw anchors every cut to musical keypoints — downbeats, pitch changes,
spectral energy shifts — within a **perceptual threshold of Δt ≤ 0.1s**, and
plans shot durations *from the audio structure* before selecting footage.

Ablation: removing audio context dropped AV Harmony from **86.5 → 77.2**, the
largest single ablation effect in the paper. Their user study (25 participants,
2,000 opinions) gave CutClaw ~50% preference, more than double the runner-up.

**Design consequence:** the music track is not decoration added at the end. It
generates the storyboard's slot durations. This is the highest-leverage single
feature for making output feel professionally cut.

### 7. A Reviewer with backtracking is cheap and it works

CutClaw's Editor runs a ReAct loop (retrieve → trim → commit) and a **Reviewer
agent** gates every commit on protagonist presence, non-overlap, duration
fidelity, and perceptual quality, returning structured feedback that makes the
Editor backtrack.

Notably the Reviewer ablation is *small* (visual quality 77.6 → 76.0) while the
Editor ablation is larger (instruction following 70.0 → 65.6). The reviewer
catches tail failures rather than driving average quality — which is exactly
what a **hard gate** should do, and exactly what El-Video's validators already
are.

CutClaw also enforces **disjoint resource allocation**: no source scene may fill
two slots. Cheap constraint, prevents the most obvious tell of a machine edit.

### 8. "Does this look good?" is the admitted open problem — and our opening

From the Cardboard (YC W26) Launch HN thread, the founders' own words:

> it's hard to have verification loops for things like "does this look good?"

They also said they deliberately **ask the user many questions up front** rather
than forcing a fixed workflow.

Meanwhile 2509.16811's Study 3 found human-edited video still beats AI on
professionalism (**M=4.38 vs 2.75**) while scoring comparably on genre alignment
(4.25 vs 4.66) and watchability (3.94 vs 4.28). The gap is *craft*, not
*relevance*.

And their Study 4 participants' top frustrations were **latency, no preview, and
no way to correct mid-process.**

**Design consequence, and the strategic bet:** we cannot verify beauty. But most
of what makes an edit *embarrassing* is not aesthetic — it is checkable.
Caption/audio desync, invented claims, a clip reused twice, a shot that runs
past the beat, a slot left unfilled, loudness out of spec. Push every one of
those into a deterministic gate. Reserve the LLM judge for the thin aesthetic
residue. That inverts Cardboard's stated weakness into our strength, and
El-Video already has the gate architecture built.

---

## Secondary findings

- **Scene graphs for very long video** — EGAgent
  ([2601.18157](https://arxiv.org/abs/2601.18157)) indexes entities and
  relationships rather than frames, hitting 57.5% on EgoLifeQA. Overkill at our
  ≤15 min cap; revisit if we ever ingest hours.
- **RAG-based B-roll insertion** — Co-Edit (IJHCI 2026) retrieves B-roll to back
  a narration line. Directly applicable to the user-supplied-images case.
- **Training-free temporal grounding** — MarkIt
  ([2604.25886](https://arxiv.org/abs/2604.25886)) does grounding with a frozen
  VLM plus prompting, no fine-tuning. Relevant because it keeps us off local
  training entirely.
- **LLM-as-judge agreement** is 80–90% with humans at 500–5000× lower cost, but
  current multimodal LLMs are "not yet strong enough to provide fully automated,
  reliable human-like evaluations." Use as an advisory score, never a hard gate.
- **Tool routing** — SPAgent ([2411.18983](https://arxiv.org/abs/2411.18983))
  decomposes an edit and routes sub-tasks to specialised models. VideoAgent's
  30+ agent DAG with textual-gradient optimisation is the maximal version;
  at our scope it is over-engineering.
- **Browser rendering is a trap at our stage** — Cardboard bet on
  WebCodecs/WebGL2 and drew detailed criticism about cross-browser reliability
  and sub-pixel text jitter. Server-side ffmpeg remains correct for us.

---

## What nobody has solved

Worth knowing, because these are the honest gaps rather than opportunities to
hand-wave:

1. **Instruction following on creative intent.** Best reported is ~70 (CutClaw)
   on their own metric. "Make it feel nostalgic" does not reliably work anywhere.
2. **Latency.** Every multi-agent system reports it as the top user complaint.
   VideoAgent's 23–56s is orchestration only, excluding indexing and render.
3. **Mid-process correction.** No published system lets a user intervene
   mid-run. This is a product opportunity, not a research one.
4. **Aesthetic verification.** Open, per Cardboard and per the LLM-judge
   literature.

---

## Sources

- [LAVE: LLM-Powered Agent Assistance and Language Augmentation for Video Editing (2402.10294)](https://arxiv.org/abs/2402.10294)
- [Prompt-Driven Agentic Video Editing System (2509.16811)](https://arxiv.org/abs/2509.16811)
- [VideoAgent: All-in-One Framework for Video Understanding and Editing (2606.23327)](https://arxiv.org/abs/2606.23327)
- [CutClaw: Agentic Hours-Long Video Editing via Music Synchronization (2603.29664)](https://arxiv.org/abs/2603.29664) · [code](https://github.com/GVCLab/CutClaw)
- [Agentic Very Long Video Understanding / EGAgent (2601.18157)](https://arxiv.org/abs/2601.18157)
- [SPAgent (2411.18983)](https://arxiv.org/abs/2411.18983)
- [MarkIt: Training-Free Visual Markers for Precise Video Temporal Grounding (2604.25886)](https://arxiv.org/pdf/2604.25886)
- [Co-Edit: Human-AI Collaborative Video Editing With RAG-Based B-Roll Narrative (IJHCI)](https://www.tandfonline.com/doi/full/10.1080/10447318.2026.2695433)
- [Launch HN: Cardboard (YC W26) — Agentic video editor](https://news.ycombinator.com/item?id=47170174)
- [Launch HN: Mosaic (YC W25) — Agentic Video Editing](https://news.ycombinator.com/item?id=45980760)
- [Gemini API pricing breakdown, June 2026](https://developer.puter.com/tutorials/gemini-api-pricing/)
