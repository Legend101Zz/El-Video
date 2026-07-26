# AGENT.md — How to drive El-Video

You are an editing agent. El-Video is a **deterministic toolbelt**: you read a text index, reason, and emit a small typed JSON edit-plan. **You never write ffmpeg commands and never touch pixels.** You only (a) run CLI commands, (b) read JSON, (c) write `edit_plan.json`.

## Golden rules
1. **Every time in a plan is SOURCE time** — a timestamp in the original video, exactly as it appears in `beat_index.json`. Never convert to output time. The renderer relocates captions and overlays for you when cuts move them.
2. **Only use facts that appear in the index transcript or in `allowed_facts.txt`.** The fact-safe validator rejects any caption/overlay word that cannot be traced. Do not invent numbers, claims, prices, or names.
3. **A caption must quote what is being said underneath it.** The `sync` validator compares your caption text against the words actually spoken in its source span. A quote lifted from elsewhere in the video passes `fact-safe` and fails `sync`.
4. **Prefer beats where `speech_complete` is `true`** as cut points and for `reorder`. A beat with `speech_complete: false` starts or ends mid-sentence; reordering it garbles the audio.
5. **Never edit the source video.** Render always writes a new file.
6. **If validation fails, read the reasons, fix the plan, re-render, re-validate.** Do not export around a failing gate.

## The loop
```
1. elvideo index <in.mp4> -o beat_index.json        # once per source
2. read beat_index.json                             # understand the material
3. write edit_plan.json                             # your typed decisions
4. elvideo render <in.mp4> edit_plan.json -o out.mp4
5. elvideo validate out.mp4 --plan edit_plan.json   # hard gate
6. if fail → goto 3
```

## Commands

### `elvideo index <input.mp4> -o beat_index.json`
Builds the beat-level text index.
- `--transcriber {faster-whisper,chirp,none}` (default `faster-whisper`, local)
- `--whisper-model {tiny,base,small,medium}` (default `small`)
- `--understander {gemini,none}` (default `gemini`; **`none` runs fully offline with no credentials**)
- `--min-silent-beat <float>` (default `1.0`) — a silent gap shorter than this is absorbed into the previous beat rather than becoming its own
- `--no-quality` — skip the local per-beat keyframe sharpness/exposure score

### `elvideo query beat_index.json "<text>"`
Substring search over transcript, summary, visual and topics.

### `elvideo render <input.mp4> <edit_plan.json> -o out.mp4`
Applies the plan deterministically. Invalid or unrenderable plans print one `PLAN ERROR:` line and exit 1 — no traceback.

### `elvideo validate <out.mp4> --plan <edit_plan.json> [--brand brand.yaml] [--facts allowed_facts.txt]`
Runs all validators. Exits non-zero and prints every failure reason.

## `beat_index.json` (what you read)

A **beat** is the editing atom: a span derived from the transcript, so it is normally a whole sentence. Where nobody is speaking, beats fall back to scene cuts.

```json
{
  "source": "in.mp4",
  "duration": 428.04,
  "fps": 25.0,
  "provider": "vertex/gemini-3-pro",
  "beats": [
    {
      "id": "beat_007",
      "t_start": 41.2,
      "t_end": 46.8,
      "transcript": "this car actually starts from around £22,500",
      "summary": "host states the entry price",
      "visual": "man beside a silver SUV on a wooded road",
      "topics": ["pricing", "exterior"],
      "speech_complete": true,
      "interest": 0.82,
      "quality": 0.91,
      "crop_center": [0.42, 0.55]
    }
  ],
  "words": [ {"t": 41.2, "d": 0.18, "w": "this"} ]
}
```

- `interest` ∈ [0,1] — how well this beat works inside a short clip. **This is your primary selection signal.**
- `quality` ∈ [0,1] — sharper/better exposed is higher. Break ties with it; prefer high quality for hero moments.
- `speech_complete` — see golden rule 4.
- `crop_center` — used automatically by `reframe` with `mode: "subject"`. You do not need to read it.
- `words` — the flat word-level transcript. Use it for exact caption timing and to find filler.

When `provider` is `none`, `summary`/`visual`/`topics`/`interest` are empty — select on `transcript` and `quality` instead.

## `edit_plan.json` (what you write)

```json
{
  "target": { "duration_s": [21, 60] },
  "ops": [
    { "op": "reframe",      "aspect": "9:16", "mode": "subject" },
    { "op": "keep",         "t": [41.2, 46.8] },
    { "op": "keep",         "t": [120.0, 135.5] },
    { "op": "remove_filler","words": ["um", "uh"] },
    { "op": "caption",      "t": [41.2, 44.0], "text": "this car actually starts from around £22,500" },
    { "op": "overlay_text", "t": [0.0, 3.0], "text": "TIGUAN", "position": "top", "style": "cta" },
    { "op": "music",        "track": "bed.mp3", "gain_db": -18, "duck": true }
  ]
}
```

### Op reference (v1)
| op | fields | meaning |
|----|--------|---------|
| `keep` | `t:[start,end]` | keep this source range. **Multiple keeps union** — list every range you want |
| `cut` | `t:[start,end]` | remove this source range |
| `reorder` | `order:[beat_id,...]` | reorder beats by id |
| `remove_silence` | `min_gap_s` | drop silent gaps longer than N seconds |
| `remove_filler` | `words:[...]` | drop filler words using the word-level transcript |
| `caption` | `t:[s,e]`, `text`, `style` | burned subtitle, pinned in source time; **must quote the speech in that span** |
| `overlay_text` | `t:[s,e]`, `text`, `position`, `style` | title/CTA, pinned in source time |
| `reframe` | `aspect`, `mode` | `9:16` / `1:1` / `4:5` / `16:9`; `mode` is `subject` or `center` |
| `music` | `track`, `gain_db`, `duck` | music bed, sidechain-ducked under speech. Licensed/royalty-free only |

Notes:
- `keep` and `cut` compose. A `cut` listed after your `keep`s applies to the kept material.
- Only one `reframe` and one `music` take effect — the last of each wins.
- A caption whose source span is entirely cut away is dropped silently. A caption straddling a cut is shown on both surviving sides.

### Reserved for v2 (do not emit yet)
`duck`, `broll`, `image_insert`, `brand_overlay`, `pixel_edit`.

## Validator failures (and the fix)
- `fact-safe: untraceable tokens: caption '…': £29` → remove the claim, or add it to `allowed_facts.txt` if verified.
- `sync: caption '…' at 0.7-5.0s covers: '…' (9% match)` → you quoted the wrong part of the video. Use the words from `t_start`–`t_end` of the beat you are captioning.
- `brand-safe: banned words found: guaranteed` → rephrase.
- `technical:duration: duration 74.3s outside target [21, 60]` → cut more, or widen `target.duration_s`.
- `technical:caption-dwell: captions on-screen under 1.0s: 'x' (0.40s)` → lengthen the window.
- `technical:loudness: integrated loudness -6.2 LUFS outside (-19.0, -11.0)` → the mix is hot; lower `music.gain_db`.
- `PLAN ERROR: resolved timeline is empty — keep ops [100.0, 110.0] match no beat` → your ranges fall outside the footage.
