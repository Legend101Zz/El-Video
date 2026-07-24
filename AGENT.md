# AGENT.md — How to drive El-Video

You are an editing agent. El-Video is a **deterministic toolbelt**: you read a text index, reason, and emit a small typed JSON edit-plan. **You never write ffmpeg commands and never touch pixels.** You only (a) run CLI commands, (b) read JSON, (c) write `edit_plan.json`.

## Golden rules
1. **Only use facts that appear in the index transcript or in `allowed_facts.txt`.** The fact-safe validator will reject any caption/overlay word that cannot be traced. Do not invent numbers, claims, prices, or names.
2. **Every edit is a typed op on the timeline**, not a pixel change. If you want a different result, change the plan and re-render — it is instant.
3. **Never edit the source video.** Render always writes a new file.
4. **If validation fails, read the failure reasons, fix the plan, re-render, re-validate.** Do not export around a failing gate.

## The loop
```
1. elvideo index <in.mp4> -o footage_index.json      # once per source
2. read footage_index.json                            # understand the material
3. write edit_plan.json                               # your typed decisions
4. elvideo render <in.mp4> edit_plan.json -o out.mp4
5. elvideo validate out.mp4 --plan edit_plan.json     # hard gate
6. if fail → goto 3
```

## Commands

### `elvideo index <input.mp4> -o footage_index.json`
Builds the shot-level text index. Options:
- `--whisper-model {tiny,base,small,medium}` (default `small`)
- `--captioner {moondream,none,<name>}` (default `moondream`; `none` skips visual captions)
- `--fps-sample <float>` (default off; if set, also caption every 1/fps seconds for long static shots)

### `elvideo query footage_index.json "<text>"`
Convenience search over the index (transcript + captions + tags). Optional — you may also just read the JSON directly.

### `elvideo render <input.mp4> <edit_plan.json> -o out.mp4`
Applies the typed edit-plan deterministically. Fails loudly on an invalid plan (schema errors printed).

### `elvideo validate <out.mp4> --plan <edit_plan.json> [--brand brand.yaml] [--facts allowed_facts.txt]`
Runs all validators. Exits non-zero and prints reasons if any hard gate fails.

## `footage_index.json` (what you read)
```json
{
  "source": "in.mp4",
  "duration": 612.4,
  "fps": 30.0,
  "shots": [
    {
      "id": "shot_007",
      "t_start": 41.2,
      "t_end": 46.8,
      "transcript": "and that's why we switched to the new formula",
      "caption": "woman holding product to camera in a kitchen",
      "tags": ["talking-head", "product", "indoor"],
      "quality": 0.86
    }
  ],
  "words": [ {"t": 41.2, "d": 0.18, "w": "and"} ]
}
```
- `quality` ∈ [0,1] — higher is sharper/better exposed. Prefer high-quality shots for hero moments.
- `words` is the flat word-level transcript; use it for frame-accurate caption timing and to find filler.

## `edit_plan.json` (what you write)
An ordered list of ops. Full schema: `schemas/edit_plan.schema.json`. v1 ops:

```json
{
  "target": { "duration_s": [21, 60] },
  "ops": [
    { "op": "keep",         "t": [41.2, 46.8] },
    { "op": "cut",          "t": [120.0, 135.5] },
    { "op": "reorder",      "order": ["shot_003", "shot_001", "shot_007"] },
    { "op": "remove_silence", "min_gap_s": 0.6 },
    { "op": "remove_filler",  "words": ["um", "uh", "like"] },
    { "op": "caption",      "t": [2.0, 5.0], "text": "and that's why we switched", "style": "kinetic" },
    { "op": "overlay_text", "t": [0.0, 3.0], "text": "50% OFF", "position": "top", "style": "cta" }
  ]
}
```

### Op reference (v1)
| op | fields | meaning |
|----|--------|---------|
| `keep` | `t:[start,end]` | keep this range (whitelist mode) |
| `cut` | `t:[start,end]` | remove this range (blacklist mode) |
| `reorder` | `order:[shot_id,...]` | reorder shots by id |
| `remove_silence` | `min_gap_s` | drop silent gaps longer than N seconds |
| `remove_filler` | `words:[...]` | drop filler words using the word-level transcript |
| `caption` | `t:[s,e]`, `text`, `style` | burned kinetic subtitle; **text must trace to transcript** |
| `overlay_text` | `t:[s,e]`, `text`, `position`, `style` | title/CTA overlay; **text must trace to transcript or allowed_facts** |

> Use **either** `keep` ops (whitelist what survives) **or** `cut` ops (blacklist), not both, for a given render. `keep` is usually clearer for short-form.

### Reserved for v2 (do not emit yet)
`reframe`, `music`, `duck`, `broll`, `image_insert`, `brand_overlay`, `pixel_edit`.

## Validator failure examples (and the fix)
- `fact-safe: "$29" not found in transcript/allowed_facts` → remove the claim or add it to `allowed_facts.txt` if verified.
- `brand-safe: banned word "guaranteed"` → rephrase the overlay.
- `technical: duration 74.3s outside target [21,60]` → cut more, or widen `target.duration_s`.
- `technical: caption on-screen 0.4s < 1.0s min` → lengthen the caption window.
