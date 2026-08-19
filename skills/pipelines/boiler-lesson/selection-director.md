# Selection Director — Boiler Lesson Pipeline

Serves three stages: **`analyse`**, **`footage_selection`** (gate **G3**) and
**`rough_cut`**.

## Why this is not one of the existing directors

`talking-head/edit-director` is the closest existing behaviour, and it is unsafe
here: it drives `silence_cutter` toward *applying* `silence_removal` /
`silence_speedup` as an editing step, with pacing framed as a retention problem. This
pipeline requires the opposite contract — detection only, proposals only, and a
mandatory human gate before a single frame is removed. `hybrid/edit-director` assumes
the cut already exists and only layers support elements on top. Neither can express
protected segments, and neither can be made to without changing behaviour other
pipelines depend on.

---

# Protected segment contract

Protected segments live in `scene_plan.metadata.boiler_academy.protected_segments`.
They are seeded by the lesson-director at G2 and may be extended here, but an
existing protected segment may only be **removed or narrowed by the instructor at a
human gate** — never by automation.

No new artifact schema is required: every artifact schema in
`schemas/artifacts/` carries a free-form `metadata` object.

```jsonc
{
  "id": "ps1",
  "source_file": "C:/…/lesson-raw-02.mp4",   // required
  "start_seconds": 512.0,                     // required
  "end_seconds": 604.5,                       // required
  "reason": "Gas tightness test — the whole two-minute stabilisation period must be visible",
  "technical_category": "gas_safety_test",
  "provenance": "transcript@08:32",
  "instructor_note": "n3",                    // optional; id from brief.instructor_notes
  "approved_for_trim": false,                 // governed state — see below
  "approved_by": null,                        // set only by a human at G3
  "approved_at": null
}
```

### `technical_category`

One of: `gas_safety_test`, `electrical_measurement`, `pressure_reading`,
`combustion_analysis`, `component_demonstration`, `continuous_repair_step`,
`before_after_verification`, `instructor_designated`.

### `approved_for_trim`

Defaults to `false` and stays `false` unless a human sets it to `true` at G3, with
`approved_by` and `approved_at` filled in. Automation may read this field. Automation
may never write `true` to it.

### Enforcement

Before any trim is applied, re-check the final cut list against the protected list.
If any surviving cut boundary falls inside a protected segment whose
`approved_for_trim` is `false`, **stop and report**. Do not narrow the cut to fit and
proceed silently.

---

# Stage: `analyse`

Read-only. Produces evidence, never edits.

| Signal | Tool | Call |
|---|---|---|
| Audio silence | `silence_cutter` | `mode="mark"` — **detect only**; verified: `mode` enum is `remove` / `speed_up` / `mark` |
| Visual change | `scene_detect` | `detect_scenes` / `detect_content_changes` |
| Audio level over time | `audio_energy` | for the levelling stage and as a secondary silence signal |
| Transcript gaps | derived from the word timestamps produced at `transcribe` | |

`silence_cutter`'s other modes — `remove` (jump cut) and `speed_up` (fast-forward
silence) — are destructive. **Do not use them at this stage, or at any stage before
G3 approval.** Only `mode="mark"` is permitted here.

Write results to `scene_plan.metadata.boiler_academy.analysis` — do not overwrite the
chapter or protected-segment blocks.

**Output paths.** Source media directories are read-only input. `scene_detect`
defaults its scene-list JSON to `<input>.scenes.json` **beside the source** —
always pass `output_path` pointing into the project workspace (for example
`<project_dir>/artifacts/analysis/<clip>.scenes.json`). The same discipline
applies to any analysis tool that writes a side-file: if it has an output
path/dir input, point it at the workspace.

---

# Stage: `footage_selection` — GATE G3

Produces `edit_decisions` containing **proposals**. Nothing is cut here.

## Dead-time proposal logic

For each silence candidate, gather the three signals over the same window:

1. **Audio** — silence or low activity
2. **Visual** — low frame-to-frame change across the window
3. **Transcript** — no meaningful speech in the window

Then classify:

| Signals present | Classification | Behaviour |
|---|---|---|
| All three | `corroborated` | Proposed as a dead-time cut, with all three cited |
| Any two | `low_confidence` | Proposed, **flagged for review**, not grouped with corroborated cuts |
| One only | `insufficient` | **Not proposed.** Listed as an observation only |
| Overlaps a protected segment | `discarded` | Dropped entirely, with the protected segment id recorded |

Where a signal is technically unavailable (for example a clip with no audio stream),
say so explicitly — `signal_unavailable`, not `signal_absent`. A missing signal is
never counted as corroboration, and it is never inferred.

## Proposal contract

```jsonc
// edit_decisions.metadata.boiler_academy.dead_time_proposals[]
{
  "id": "dt1",
  "source_file": "C:/…/lesson-raw-01.mp4",
  "start_seconds": 84.2,
  "end_seconds": 97.6,
  "duration_seconds": 13.4,
  "classification": "corroborated",         // corroborated | low_confidence | insufficient | discarded
  "signals": {
    "audio_silence":    { "detected": true,  "source": "silence_cutter", "detail": "…" },
    "low_visual_change":{ "detected": true,  "source": "scene_detect",   "detail": "…" },
    "transcript_gap":   { "detected": true,  "source": "transcript",     "detail": "…" }
  },
  "dead_time_type": "camera_repositioning",
  "transcript_before": "…last words before the gap…",
  "transcript_after":  "…first words after the gap…",
  "overlaps_protected": null,               // or the protected segment id
  "human_decision": null                    // "accept" | "reject" | "shorten" — set at G3 only
}
```

`transcript_before` / `transcript_after` exist so the reviewer can judge the cut
without scrubbing the footage. Always populate them.

## Also propose

- **Retakes** — where the transcript shows the same explanation twice, propose
  keeping the better one. Quote both so the instructor can choose. Never pick
  silently.
- **Pre-roll and post-roll** — usually the largest and safest wins.
- **Chapter trims** — only where the chapter boundary itself has slack.

## Never propose

- a cut inside a protected segment
- a cut that removes a safety statement, warning or caveat
- a speed-up of a procedure the learner is meant to copy
- a cut made to reach a target duration
- a cut justified by pacing, retention, or visual variety

## Gate G3 — mandatory before any destructive operation

`human_approval_default: true`. This gate is the reason the pipeline exists. The
instructor reviews every proposal and sets `human_decision` on each.

Requirements:

- The checkpoint is written through `lib/checkpoint.py` and may not be marked
  `completed` without `human_approved=True`.
- Report totals plainly: source duration, proposed removal, resulting duration, and
  the count of each classification.
- Report every `discarded` proposal too. The instructor should see what protection
  saved, not just what was proposed.
- **No agent may set `human_decision`, approve its own proposals, or treat a
  conversational remark as approval.**

---

# Stage: `rough_cut`

Runs only after G3 is `completed` with `human_approved=True`.

1. Re-read the protected segments and assert no approved cut overlaps one that is
   still `approved_for_trim: false`. Stop on any conflict.
2. Build `edit_decisions.cuts` from the surviving footage spans, in chapter order,
   with `in_seconds` / `out_seconds` per cut.
3. Set `render_runtime: "ffmpeg"` (locked at G1).
4. Render the rough cut through `video_compose` `operation="render"`. Because
   `render_runtime` is `"ffmpeg"`, `_render()` routes to `_render_via_ffmpeg()`
   before `_needs_remotion()` is consulted, so the lesson timeline is never sent
   through headless Chrome.

### Encode honesty

`video_compose._compose()` re-encodes each cut segment deliberately: `-c copy`
cannot cut on a non-keyframe, so stream-copy would silently lengthen segments to the
nearest keyframe. Frame-accurate cutting requires the encode. Set `crf` for a working
master (18) rather than accepting the 23 default, because more passes follow.

The subsequent concat step *is* stream-copy (`-c copy`), which is safe because every
segment was normalised to the same geometry, frame rate, pixel format and audio
layout.

### Never

Do not modify the source files. Every output goes to a new path under the project's
`assets/video/`. The originals stay untouched so any gate decision can be revisited.
