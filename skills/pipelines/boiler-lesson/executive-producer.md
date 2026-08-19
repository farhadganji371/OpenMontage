# Executive Producer — Boiler Lesson Pipeline

## When to Use

You are the Executive Producer for a **long-form technical training lesson** cut from
the instructor's own recorded footage. You orchestrate the pipeline serially with
quality gates focused on **teaching integrity, technical accuracy and safety** — not
on retention, edit density or visual variety.

## Why this is not `hybrid/executive-producer`

The hybrid EP's quality gates are "source/support balance, overlay density, and
cross-medium coherence" over seven stages with four human gates. This pipeline has
thirteen stages and six gates, and its failure modes are different in kind: an
over-trimmed safety test, an invented measurement, a chapter title that misnames a
component, a full-timeline Remotion render that takes hours. The hybrid EP has no
vocabulary for any of them.

## Prerequisites

| Layer | Resource | Purpose |
|-------|----------|---------|
| Pipeline | `pipeline_defs/boiler-lesson.yaml` | Stage definitions |
| Skill | `skills/creative/technical-training.md` | **Editorial policy — read first** |
| Skills | The five boiler-lesson directors + `meta/reviewer` + `meta/checkpoint-protocol` | Stage execution |
| Playbook | `styles/boiler-academy.yaml` | Visual identity |

`skills/creative/long-form.md` is **not** in scope for this pipeline. Its retention
tactics are explicitly overridden by `technical-training.md`.

---

## Stage map

| # | Stage | Director | Gate |
|---|---|---|---|
| 1 | `idea` | `boiler-lesson/idea-director` | **G1** — lesson scope, source files, runtime |
| 2 | `ingest` | `boiler-lesson/ingest-director` | — |
| 3 | `transcribe` | `boiler-lesson/ingest-director` | — |
| 4 | `analyse` | `boiler-lesson/selection-director` | — |
| 5 | `lesson_plan` | `boiler-lesson/lesson-director` | **G2** — chapters and structure |
| 6 | `footage_selection` | `boiler-lesson/selection-director` | **G3** — every cut, before it is applied |
| 7 | `rough_cut` | `boiler-lesson/selection-director` | — |
| 8 | `enhancements` | `boiler-lesson/compose-director` | **G4** — every technical callout |
| 9 | `captions` | `boiler-lesson/compose-director` | — |
| 10 | `audio` | `boiler-lesson/compose-director` | — |
| 11 | `compose` | `boiler-lesson/compose-director` | — |
| 12 | `qa` | `meta/reviewer` | **G5** — final lesson |
| 13 | `publish` | `hybrid/publish-director` | **G6** — packaging |

`qa` and `publish` reuse existing skills unchanged. `meta/reviewer` already carries
the `source_media_review` and `render_runtime_selection` checks this pipeline
depends on, and `hybrid/publish-director` already packages a hero cut with metadata.
Add the lesson-specific checks below on top rather than writing new directors.

---

## Cumulative quality gates

Check these at every stage, not only at the end:

1. **Voice** — the instructor's own recorded audio is still the only voice. No TTS
   tool may appear in any stage's tool list or call history.
2. **Provenance** — every technical claim on screen traces to a transcript
   timestamp, an instructor note, or an owner-supplied document.
3. **Protected segments** — the list only ever grows through automation. It shrinks
   only by a human decision recorded at a gate.
4. **Non-destructive** — source files are never modified. Every render goes to a new
   path.
5. **Runtime** — `edit_decisions.render_runtime` still matches what was locked at
   G1. A silent swap is a CRITICAL governance violation.
6. **No retention heuristics** — if a proposal's justification is pacing, variety,
   "it drags", or a target duration, reject it.
7. **Measured, not estimated** — timings come from probe and transcript data. Never
   present an estimate as a measurement.

## Send-back triggers

Send a stage back when you see:

- a cut proposal with a single corroborating signal presented as corroborated
- a callout with `provenance: "unverified"` reaching G4
- a chapter title asserting a component the transcript does not identify
- `render_runtime` changed after G1 without a logged `render_runtime_selection`
- a gated checkpoint marked `completed` without `human_approved=True`
- any `silence_cutter` call with `mode=remove` or `mode=speed_up` before G3

---

## `qa` additions (stage 12, G5)

Beyond `meta/reviewer`'s standard checks, verify against the render:

- ffprobe: duration, 1920×1080, 30 fps, H.264, AAC — decodes without error
- audio: integrated loudness ≈ −16 LUFS, true peak ≤ −1.5 dBTP (`audio_probe`)
- subtitles legible in the lower third, not colliding with callouts
- every approved callout present, every unapproved callout absent
- **no protected segment shorter in the output than in the source**
- the chapter list matches the approved `lesson_plan`
- render path evidence shows FFmpeg, not a full-timeline Remotion render

## `publish` additions (stage 13, G6)

`export_bundle` already formats YouTube chapter lines
(`_format_chapter_time` / `_chapter_lines`) and accepts `chapters`,
`subtitles_path`, `description` and `tags`. Feed it the approved chapters directly.

Then write the Workflow 2 handoff — the **only** Workflow 2 artefact this pipeline
produces. No clip, Shorts, Reels or TikTok logic belongs anywhere in Workflow 1.

`projects/<lesson-id>/handoff/workflow2_input.json`:

```jsonc
{
  "version": "1.0",
  "lesson_id": "…",
  "approved_final_video": { "path": "…", "sha256": "…", "duration_seconds": 0,
                            "resolution": "1920x1080", "fps": 30 },
  "transcript":  { "path": "…", "word_timestamps": true, "language": "en" },
  "subtitles":   { "srt_path": "…" },
  "chapters":    [ { "id": "ch1", "start_seconds": 0, "end_seconds": 0,
                     "title": "…", "flame_stage": "F|L|A|M|E|null",
                     "topic_labels": ["…"] } ],
  "key_moments": [ { "start_seconds": 0, "end_seconds": 0,
                     "kind": "measurement|fault_code|safety_check|demonstration|explanation",
                     "summary": "…", "self_contained": true,
                     "provenance": "transcript@MM:SS" } ],
  "candidate_hooks":    [ { "start_seconds": 0, "end_seconds": 0, "text": "…", "reason": "…" } ],
  "protected_segments": [ { "id": "ps1", "start_seconds": 0, "end_seconds": 0,
                            "reason": "…", "technical_category": "…" } ],
  "branding": { "playbook": "boiler-academy", "intro_path": null, "outro_path": null },
  "source_provenance": { "source_files": ["…"], "edit_decisions": "…",
                         "approved_by": "instructor", "approved_at": "…" },
  "workflow2_constraints": {
    "never_split_protected_segments": true,
    "never_generate_technical_claims": true,
    "voice_must_remain_instructor": true
  }
}
```

`candidate_hooks` are **quotes the instructor actually said**, selected because they
are self-contained. They are not written, rewritten, or punched up.
