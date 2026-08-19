# Boiler Academy — Workflow 1: Long-Form Technical Lesson

**Status:** DESIGN ONLY. No code written, no pipeline created, nothing committed.
**Date:** 2026-08-19
**Basis:** direct inspection of the OpenMontage repository at `f576df3` (post-hardening).

---

## 1. Repository findings

### 1.1 Pipelines that already exist

| Pipeline | Stability | Fit for Boiler Academy | Notes |
|---|---|---|---|
| `hybrid` | **production** | **closest fit** | "source footage plus designed or generated support assets" — exactly the model: real footage primary, graphics supporting. Stages: idea → script → scene_plan → assets → edit → compose → publish. Tools already wired: `transcriber`, `scene_detect`, `audio_enhance`, `frame_sampler`, `subtitle_gen`, `diagram_gen`, `video_trimmer`, `video_stitch`, `color_grade`. |
| `talking-head` | beta | partial | Raw instructor footage → transcript → edit decisions → compose. Its edit-director already documents `silence_cutter` usage and offers `speed_up` mode "less jarring for longer-form". Lacks multi-clip and technical-callout handling. |
| `clip-factory` | beta | **Workflow 2 target** | "Takes long-form content and produces many clips" — the natural consumer of Workflow 1's output. |
| `documentary-montage` | beta | not suitable | Retrieval-first from stock corpora; assumes sourced footage, not owned footage. |
| `screen-demo` | production | not suitable | Screen capture, though its callout vocabulary is instructive. |
| `podcast-repurpose` | beta | not suitable | Audio-led. |

**Conclusion:** `hybrid` is the correct parent. A Boiler Academy workflow should be a *pipeline manifest + director skills* in the existing architecture, not a new engine.

### 1.2 Tools available today (all local, zero cost — verified via registry)

| Need | Tool | Status |
|---|---|---|
| Probe/inspect footage | `video_analyzer`, `audio_probe`, `frame_sampler` | available |
| Shot/scene boundaries | `scene_detect` (`detect_scenes`, `detect_content_changes`) | available |
| Dead-time detection | `silence_cutter` (`silence_detection`, `remove`, `speed_up`, `padding_seconds`) | available |
| Trim / concat / speed | `video_trimmer` (`cut`, `trim`, `speed_adjust`, `concat`) | available |
| Multi-clip assembly | `video_stitch` (validate, stitch, crossfade, PiP, side-by-side; **stream-copy when compatible**) | available |
| Compose / burn subtitles / overlay | `video_compose` (`compose`, `render`, `remotion_render`, `burn_subtitles`, **`overlay`**, `encode`) | available |
| Captions | `subtitle_gen` (srt/vtt/json, word or sentence), `remotion_caption_burn` | available |
| Audio | `audio_enhance`, `audio_mixer` (`full_mix`, loudnorm −16 LUFS, TP −1.5), `audio_energy` | available |
| Diagrams | `diagram_gen` (mermaid, local) | available |
| Grading / faces | `color_grade`, `face_enhance` | available |
| Reframe/crop | `auto_reframe` (aspect conversion, face-tracked crop) | available |
| QA | `visual_qa`, `composition_validator` | available |
| Packaging + **chapters** | `export_bundle` — already has `_format_chapter_time` / `_chapter_lines` and accepts `chapters`, `subtitles_path`, `description`, `tags` | available |
| **Transcription** | `transcriber` (faster-whisper: transcribe, **word_timestamps**, diarization) | **UNAVAILABLE — not installed** |

### 1.3 Contracts and mechanisms already in place

- **`source_media_review` artifact** (`schemas/artifacts/source_media_review.schema.json`) — purpose-built for owned footage: per-file `technical_probe` (duration/resolution/fps/codec/audio), `content_summary`, `transcript_summary`, `representative_frames`, **`quality_risks`**, **`usable_for`**, plus `planning_implications`. This is the ingest contract; nothing new is needed.
- **`AGENT_GUIDE` routing** already distinguishes *reference-driven* ("make me something like this") from **source-footage** ("edit this footage") → `source_media_review`. Boiler Academy is squarely the second.
- **Overlay compositing on real footage** — `video_compose` `operation="overlay"` composites timed image/video assets at `x`,`y` between `start_seconds`/`end_seconds` with `opacity`. This is the callout/label/arrow mechanism that does **not** require re-rendering the lesson through React.
- **Remotion scene types** for cards/graphics: `text_card`, `hero_title`, `callout` (info/warning/tip/quote), `comparison`, `stat_card`, `kpi_grid`, plus overlays `section_title`, `stat_reveal`. Video cuts support `source_in_seconds` trimming and `animation` (zoom-in, ken-burns, pan) — punch-in exists but see §3.
- **Human approval gates** are declarative per stage (`human_approval_default`) and enforced in `lib/checkpoint.py` (a gated stage cannot be written `completed` without `human_approved=True`). Checkpoints archive to `history/`; `decision_log` is append-only.
- **Render profiles** — `YOUTUBE_LANDSCAPE` 1920×1080 @30 crf 18 (primary target) and `YOUTUBE_4K` 3840×2160 already defined in `lib/media_profiles.py`.

### 1.4 Long-form assumptions found

- **No hard duration cap** anywhere in the compose path. The only `max_duration` limits are in `video_downloader` (600 s, for *downloading* reference videos — irrelevant to local ingest) and `visual_qa` (an optional assertion you pass in).
- **`skills/creative/long-form.md` exists but is retention-optimised, not training-first.** It prescribes "pattern interrupt every 45–90 seconds", "burst sequence of 5–10 rapid cuts every 2–3 minutes", "B-roll cut every 30–60 s of talking head", and a 8–15 min "sweet spot". **This directly conflicts with the Boiler Academy brief** and must be explicitly overridden, not inherited.
- **`_needs_remotion()` returns `True` for essentially every composition** — including pure video cuts — when `render_runtime="remotion"`. Remotion then re-renders every frame in headless Chrome via `<OffthreadVideo>`. This is the single biggest long-form risk (§7).
- The FFmpeg path (`operation="compose"`) **stream-copies** (`-c:v copy`, `-c:a copy`) and only re-encodes when a subtitle filter or a profile resize/fps change forces it. `video_stitch` likewise copies when clips are compatible and only re-encodes with `auto_normalize`.

---

## 2. Gap analysis

| # | Capability | Existing support | Reusable component | Gap | Classification / recommended action |
|---|---|---|---|---|---|
| 1 | Ingest one or many local files | `source_media_review` artifact; `video_analyzer`, `audio_probe` | both | none | **EXISTING / REUSE** — add an `ingest` stage that writes `source_media_review` |
| 2 | Preserve instructor's real voice | Source audio is kept; `audio_enhance`, `audio_mixer` | both | none — just never invoke TTS | **EXISTING / REUSE** — manifest omits `tts_selector` entirely |
| 3 | Detect/remove dead time | `silence_cutter` (detect / remove / speed_up / padding) | tool | it has no notion of "technically necessary silence" | **EXISTING / EXTEND** — use **detection-only**, emit candidates, never auto-apply (§6) |
| 4 | Organise into chapters | `scene_detect` + transcript; `export_bundle` chapter lines | both | no lesson-structure artifact | **NEW WORKFLOW LOGIC** — `lesson_plan` expressed inside the existing `scene_plan` artifact |
| 5 | Preserve demonstrations (no over-cutting) | — | — | `long-form.md` actively prescribes the opposite | **NEW SMALL COMPONENT** — `skills/creative/technical-training.md` that supersedes `long-form.md` for this pipeline |
| 6 | Captions/subtitles | `subtitle_gen`, `remotion_caption_burn`, `video_compose burn_subtitles` (+ Rev 2A canonical contract) | tools | **needs word timings → `transcriber`** | **EXISTING / EXTEND** — install `faster-whisper` (local, free, the repo's own declared default) |
| 7 | Chapter/title cards | Remotion `hero_title`, `text_card`, `section_title` overlay | components | must be rendered as short segments, not a full re-render | **EXISTING / REUSE** via §3 hybrid render |
| 8 | Component labels | `video_compose operation="overlay"` (timed PNG at x/y) | tool | labels must be authored as PNGs | **NEW SMALL COMPONENT** — a label/callout PNG generator (Pillow, already a dependency) |
| 9 | Arrows/callouts | same as 8; `CalloutBox` for full-frame | tool | same | **NEW SMALL COMPONENT** (same generator) |
| 10 | Zoom/punch-in | Remotion `animation` on video cuts; `auto_reframe` crop | tools | Remotion path re-renders everything | **EXISTING / EXTEND** — prefer FFmpeg `crop/scale` on the isolated segment |
| 11 | Diagrams/wiring graphics | `diagram_gen` (mermaid, local) | tool | mermaid is weak for wiring diagrams | **EXISTING / REUSE** + allow instructor-supplied images |
| 12 | Measurement/value callouts | overlay + `stat_reveal` | tools | values must come from transcript/instructor, never invented (§ safety) | **NEW WORKFLOW LOGIC** — provenance-checked callouts |
| 13 | Fault-code callouts | same as 12 | tools | same | **NEW WORKFLOW LOGIC** |
| 14 | B-roll / image insertion | Remotion image cuts; `direct_clip_search` (Pexels/Pixabay, keyless) | tools | none | **EXISTING / REUSE** — optional, used sparingly |
| 15 | Audio levelling/cleanup | `audio_enhance`, `audio_mixer full_mix` (−16 LUFS, TP −1.5) | tools | none | **EXISTING / REUSE** |
| 16 | Branded intro/outro | `video_stitch` concat; Remotion `hero_title` | tools | brand assets don't exist yet | **NEW SMALL COMPONENT** — one-off intro/outro render, then reused as files |
| 17 | Consistent visual treatment | `styles/*.yaml` playbooks (schema-validated) | playbook loader | no Boiler Academy playbook | **NEW SMALL COMPONENT** — `styles/boiler-academy.yaml` |
| 18 | 1920×1080 primary | `YOUTUBE_LANDSCAPE` profile | profile | none | **EXISTING / REUSE** |
| 19 | Optional higher resolution | `YOUTUBE_4K` profile | profile | 4K through Remotion is impractical at length | **EXISTING / REUSE**, FFmpeg spine only |
| 20 | Preserve source quality | FFmpeg `-c:v copy`; `video_stitch` copy path | tools | Remotion-first policy defeats it | **NEW WORKFLOW LOGIC** — lock `render_runtime: "ffmpeg"` for the spine (§3) |

### 2.1 Assumptions unsuitable for this use case

| Assumption | Where | Why it breaks Boiler Academy | Mitigation |
|---|---|---|---|
| Retention-first editing | `skills/creative/long-form.md` | Prescribes cutting every 30–90 s and burst sequences; a 4-minute continuous gas-valve test is a *feature*, not a retention problem | New training-first skill that explicitly supersedes it for this pipeline |
| "Remotion-first for everything" | `video_compose._needs_remotion()` | 40 min @30 fps = 72,000 frames through headless Chrome. Measured locally: ~0.108 s/frame → **≈2.2 h** render, plus full re-encode of instructor footage | Lock `render_runtime: "ffmpeg"` for the lesson spine; use Remotion only for short graphic segments |
| Short-timeline habits in artifacts | `script.total_duration_seconds`, scene windows | No schema *limit* exists (verified), but director skills assume 20–90 s pieces; word-budget checks (`words/150 wpm`) are narration-planning tools that make no sense for transcribed real speech | Boiler Academy directors derive timing from the **measured transcript**, never from a word budget |
| Silence == waste | `silence_cutter` defaults (`remove`, 0.5 s) | Would cut the pause while a manometer stabilises | Detection-only + human gate |
| Single source file | most footage pipelines | Multi-clip shoots are normal here | `source_media_review.files[]` is already an array; `video_stitch` validates compatibility |
| TTS narration | most pipelines default to `tts_selector` | Instructor's real voice is mandatory | Omit TTS from `tools_available` |
| Subtitles need `transcriber` | all footage pipelines | It is **unavailable** on this machine | Install `faster-whisper` (local, free) |

---

## 3. Proposed architecture — `boiler-lesson` pipeline

**Design principle: FFmpeg spine, Remotion garnish.**
The lesson's continuous instructor footage is assembled and preserved by FFmpeg (stream-copy wherever possible). Remotion renders only short, self-contained graphic segments (title cards, chapter cards, diagram screens, intro/outro) which are then stitched in. Callouts/labels/arrows composite onto real footage via `video_compose operation="overlay"`, not by re-rendering the lesson.

This keeps a 40-minute lesson at minutes of render time instead of hours, and avoids re-encoding the instructor's footage more than once.

### Stages

| # | Stage | Inputs | Outputs (canonical artifact) | Existing components | Human gate | Failure / rollback |
|---|---|---|---|---|---|---|
| 1 | `ingest` | local file paths | `source_media_review` | `video_analyzer`, `audio_probe`, `frame_sampler` | **YES** — confirm which files are in scope | Read-only; re-run freely |
| 2 | `transcribe` | ingested media | transcript JSON (word timestamps) in `asset_manifest` | `transcriber` (faster-whisper) | no | Deterministic; cache per file, re-run on failure |
| 3 | `analyse` | media + transcript | analysis block in `scene_plan.metadata` | `scene_detect`, `silence_cutter` (**detect only**), `audio_energy` | no | Read-only; no media written |
| 4 | `lesson_plan` | transcript + analysis + instructor brief | `scene_plan` (chapters, F.L.A.M.E. or topic structure) | director skill only | **YES** — the pedagogical spine | Artifact-only; re-plan without touching media |
| 5 | `footage_selection` | `scene_plan` + analysis | `edit_decisions` (keep/drop/trim per segment, with reasons) | `video_trimmer` (planning), `silence_cutter` candidates | **YES — mandatory before any destructive trim** | Artifact-only; nothing cut yet |
| 6 | `rough_cut` | approved `edit_decisions` | rough-cut MP4 + `asset_manifest` entry | `video_trimmer`, `video_stitch` (copy path) | no | Writes to `assets/video/`; source files never modified |
| 7 | `enhancements` | rough cut + `lesson_plan` | callout/label/diagram PNGs, graphic segments | `diagram_gen`, callout generator (new), Remotion `hero_title`/`text_card` for cards | **YES** — technical accuracy of every callout | Assets only; discard and regenerate |
| 8 | `captions` | transcript + rough cut | `subtitles.srt` | `subtitle_gen` | no | Regenerable |
| 9 | `audio` | rough cut audio | levelled mix | `audio_enhance`, `audio_mixer full_mix` | no | Non-destructive; original audio retained |
| 10 | `compose` | all of the above | `render_report` + `final_review`, final 1080p MP4 | `video_compose` (`overlay` → `compose`/`burn_subtitles`), `video_stitch`, `composition_validator` | no (gate is upstream) | Renders to a new path; prior renders never overwritten |
| 11 | `qa` | final MP4 | `final_review` | `visual_qa`, `audio_probe`, `frame_sampler` | **YES** — final sign-off | Report-only |
| 12 | `publish` | approved MP4 | `publish_log` + Workflow-2 handoff | `export_bundle` (chapters, subtitles, description) | **YES** | Local packaging only; no upload |

### Why this ordering differs from the example given
- `transcribe` is promoted to its own early stage because *everything* downstream (chapters, selection, callout provenance, captions) depends on it.
- `footage_selection` is separated from `rough_cut` so approval happens **before** anything is cut — the brief's key safety requirement.
- `branding` is not a stage: intro/outro are rendered once and reused as files, stitched during `compose`.

---

## 4. Proposed file structure (nothing created yet)

```
pipeline_defs/boiler-lesson.yaml                 # manifest: stages, gates, tools, review_focus
skills/pipelines/boiler-lesson/
    executive-producer.md                        # cumulative state, long-form specific checks
    ingest-director.md                           # source_media_review, multi-clip handling
    transcribe-director.md                       # faster-whisper settings, accuracy policy
    analyse-director.md                          # scene/silence/energy interpretation
    lesson-director.md                           # F.L.A.M.E. vs chapter structure
    selection-director.md                        # keep/drop rules, demonstration protection
    enhancement-director.md                      # callouts, labels, diagrams, provenance rules
    compose-director.md                          # FFmpeg spine + Remotion garnish, profiles
    qa-director.md                               # technical + pedagogical QA
    publish-director.md                          # export bundle, Workflow 2 handoff
skills/creative/technical-training.md            # SUPERSEDES long-form.md for this pipeline
styles/boiler-academy.yaml                       # playbook (schema-validated)
tools/video/callout_render.py                    # NEW small tool: label/arrow/measurement PNGs
schemas/artifacts/                               # NO new artifact schemas required
```

**No new artifact schemas.** `source_media_review`, `scene_plan`, `asset_manifest`, `edit_decisions`, `render_report`, `final_review`, `publish_log` cover everything; lesson-specific structure lives in their `metadata` blocks (free objects) exactly as the hardening work did.

---

## 5. Human approval gates

| Gate | Stage | What is being approved | Why it must be human |
|---|---|---|---|
| G1 | `ingest` | which clips are in scope, which are unusable | Only the instructor knows which take was the good one |
| G2 | `lesson_plan` | chapter structure / F.L.A.M.E. mapping | Pedagogical order is a teaching decision |
| G3 | **`footage_selection`** | **every cut before it is applied** | **Non-negotiable** — prevents destructive trimming of technically necessary footage |
| G4 | `enhancements` | every technical callout, label, measurement, fault code | Safety-critical: no unverified technical claim may reach a student |
| G5 | `qa` | final lesson | Last chance before publication |
| G6 | `publish` | packaging/metadata | Standard |

Gates are declared `human_approval_default: true` in the manifest and enforced by `lib/checkpoint.py`, which refuses to write a gated stage `completed` without `human_approved=True`.

---

## 6. Editing policy (training-first) — to live in `technical-training.md`

- **Silence is evidence until proven otherwise.** `silence_cutter` runs in **detection mode only**; each candidate becomes a proposal with duration, position and surrounding transcript. Nothing is applied without G3.
- **Protected-segment rule.** A segment is protected from trimming when the transcript or instructor marks it as a measurement, safety check, gas-pressure/soundness test, live-electrical step, or a continuous procedure. Protected segments may be *labelled* but not shortened without explicit approval.
- **Dead time** = camera fumbling, repeated takes, long pre-roll/post-roll, instructor stepping away, unintelligible audio, obvious mistakes. Detected by silence + low visual change + transcript gaps *together*, never by silence alone.
- **No edit-density targets.** No pattern interrupts, no burst sequences, no B-roll cadence. `long-form.md`'s retention tactics are explicitly out of scope for this pipeline.
- **Cut only for:** dead time, mistakes, redundancy, or a chapter boundary.
- **Safety:** the workflow never generates technical measurements, fault causes, gas-safety conclusions, wiring instructions, manufacturer specs or component identifications. Every callout must cite its provenance — a transcript timestamp or instructor-supplied note. Anything uncertain is flagged for review, and the source content is retained unmodified.

---

## 7. Long-form performance / render considerations

| Concern | Measured / observed | Mitigation |
|---|---|---|
| Remotion render cost | ~0.108 s/frame locally (882 frames ≈ 95 s). 10 min ≈ 18,000 frames ≈ **32 min**; 40 min ≈ 72,000 frames ≈ **2.2 h** | FFmpeg spine; Remotion only for graphic segments (seconds, not minutes) |
| Quality loss | Remotion re-encodes every frame of instructor footage | FFmpeg `-c:v copy` on the spine; single re-encode only where a filter is unavoidable |
| Props payload | Remotion props are JSON in memory; a long timeline with per-callout entries grows large | Callouts composited by FFmpeg overlay, not carried as props |
| Memory | headless Chrome over tens of thousands of frames | Avoided by the spine design; graphic segments are short |
| Composition tail | `Root.tsx calculateMetadata` adds **+1 s** padding to every Remotion composition | Only affects graphic segments; account for it when stitching |
| `--concurrency` | exposed by the composer | Only relevant to graphic segments |
| Disk | one rough cut + one final + intermediates per lesson (GB-scale at 1080p) | Project workspace under `projects/`, already gitignored |
| Stitch compatibility | `video_stitch` fails fast on mismatched clips unless `auto_normalize` | Normalise once at ingest if the shoot mixes formats/fps |
| 4K | `YOUTUBE_4K` exists | Spine-only; do not attempt 4K through Remotion at length |

---

## 8. Validation #1 — controlled real-footage test

**Input:** 5–10 minutes of raw Boiler Academy footage — ideally 2–3 clips including one talking-to-camera segment, one component close-up, and one measurement/diagnostic moment. Include at least one genuine mistake/dead-time section and one continuous technical demonstration.

**Expected output:** a 5–10 minute 1920×1080 lesson.

**Prerequisite (one install):** `pip install faster-whisper` — local, free, offline, and the repository's own declared default STT path. No other new dependency. Zero paid APIs.

**Proves:**
1. multi-clip local ingest → `source_media_review` with real probe data
2. instructor's real voice preserved end to end (no TTS anywhere in the manifest)
3. transcription with word timestamps
4. dead-time proposals generated, **and a protected demonstration correctly left intact**
5. chapter structure approved at G2
6. cuts approved at G3 before anything is trimmed
7. subtitles burned via the Rev 2A canonical contract (`position`, `font_size` in video px, `vertical_margin`)
8. at least one technical callout with cited provenance
9. branded intro/outro stitched
10. audio levelled to −16 LUFS with true-peak ≤ −1.5 dBTP
11. final 1080p H.264 render, ffprobe-verified, decode-clean

**Acceptance criteria:** final duration within the plan's approved range; no protected segment shortened without approval; every callout traceable to transcript or instructor note; audio in spec; subtitles legible in the lower third with no centre-band collision; instructor confirms the lesson is teachable.

**Explicitly not in scope for Validation #1:** AI-generated visuals, music beds, 4K, multi-language, Workflow 2 clips.

---

## 9. Workflow 2 handoff contract

Workflow 1's `publish` stage emits a single handoff file — `projects/<lesson-id>/handoff/workflow2_input.json` — so the future Shorts/Reels workflow never re-derives anything:

```jsonc
{
  "version": "1.0",
  "lesson_id": "…",
  "approved_final_video": { "path": "…/renders/final.mp4", "sha256": "…",
                            "duration_seconds": 0, "resolution": "1920x1080", "fps": 30 },
  "transcript": { "path": "…", "word_timestamps": true, "language": "en" },
  "subtitles": { "srt_path": "…" },
  "chapters": [ { "start_seconds": 0, "end_seconds": 0, "title": "…",
                  "flame_stage": "F|L|A|M|E|null", "topic_labels": ["…"] } ],
  "key_moments": [ { "start_seconds": 0, "end_seconds": 0, "kind": "measurement|fault_code|safety_check|demonstration|explanation",
                     "summary": "…", "self_contained": true, "provenance": "transcript@MM:SS" } ],
  "candidate_hooks": [ { "start_seconds": 0, "end_seconds": 0, "text": "…", "reason": "…" } ],
  "protected_segments": [ { "start_seconds": 0, "end_seconds": 0, "reason": "gas soundness test — do not truncate" } ],
  "branding": { "playbook": "boiler-academy", "intro_path": "…", "outro_path": "…" },
  "source_provenance": { "source_files": ["…"], "edit_decisions": "…/artifacts/edit_decisions.json",
                         "approved_by": "instructor", "approved_at": "…" },
  "workflow2_constraints": { "min_clip_seconds": 30, "max_clip_seconds": 90,
                             "never_split_protected_segments": true,
                             "never_generate_technical_claims": true }
}
```

`export_bundle` already accepts `chapters` and `subtitles_path` and formats YouTube chapter lines, so it can produce the human-facing half of this in the same step.

---

## 10. Implementation steps in dependency order

1. **Install `faster-whisper`** (local, free) and verify `transcriber` flips to `available`; transcribe one real clip and inspect word timestamps.
2. **Author `styles/boiler-academy.yaml`** and validate against `schemas/styles/playbook.schema.json`.
3. **Write `skills/creative/technical-training.md`** — the editorial policy in §6, explicitly superseding `long-form.md` for this pipeline.
4. **Write `pipeline_defs/boiler-lesson.yaml`** — 12 stages, gates G1–G6, tools per stage, `review_focus`/`success_criteria`; validate against `schemas/pipelines/pipeline_manifest.schema.json`.
5. **Write the director skills** (ingest → publish), each with its quality bar and gate reminder.
6. **Build `tools/video/callout_render.py`** — a small local tool producing transparent PNG labels/arrows/measurement badges from the playbook palette (Pillow only), consumed by `video_compose operation="overlay"`. Add contract tests.
7. **Produce brand assets** — intro/outro rendered once via Remotion, stored as files.
8. **Dry-run on a short clip** (60–90 s) to shake out plumbing before the real validation.
9. **Run Validation #1** on 5–10 minutes of real footage, honouring every gate.
10. **Add the Workflow-2 handoff writer** to `publish-director` and validate the JSON against the contract in §9.
11. **Record results** in an engineering record, exactly as the hardening work did.

Steps 1–5 involve **no rendering** and can be reviewed as pure text/contract changes.

---

## 11. Risks and blockers

| Risk | Severity | Mitigation |
|---|---|---|
| `transcriber` unavailable — blocks captions, chapters, selection and provenance | **BLOCKER** | One local install (`faster-whisper`), free and offline; needs owner approval since it adds a dependency |
| Remotion-first policy silently used for the spine | **High** | Lock `render_runtime: "ffmpeg"` in the manifest and assert it in `qa` |
| `long-form.md` inherited by an agent and applied to lessons | **High** | The new `technical-training.md` must be named in the manifest's `required_skills` and state the override explicitly |
| Over-aggressive silence removal damaging a demonstration | **High** | Detection-only + G3 approval + protected-segment rule |
| Fabricated technical content | **High (safety)** | Provenance requirement on every callout; uncertain → flag, never generate |
| Mixed clip formats breaking stitch | Medium | Normalise at ingest; `video_stitch validate` before assembly |
| Long renders / disk usage | Medium | FFmpeg spine; render to new paths; workspace already gitignored |
| Whisper transcription errors on technical jargon (part names, fault codes) | Medium | `subtitle_gen` accepts a `corrections` map — seed it with a Boiler Academy glossary |
| `talking-head`/`hybrid` are beta/production but untested at 40 min | Medium | Validation #1 at 5–10 min first; scale after |
| Scope creep into Workflow 2 | Low | §9 contract only; no Shorts logic in Workflow 1 |

---

## 12. Readiness

**READY TO START — subject to two owner decisions:**

1. **Approve installing `faster-whisper`** (local, free, offline; the repository's own declared default STT). Without it there is no transcript, and captions, chapters, selection and callout provenance all fail. There is no local alternative in the repo; `azure_stt` requires a paid key.
2. **Confirm the FFmpeg-spine architecture** (§3) rather than composing the whole lesson in Remotion — this is the difference between minutes and hours of render time, and between one re-encode and a full re-encode of the instructor's footage.

Everything else can proceed with existing, already-verified local tooling.
