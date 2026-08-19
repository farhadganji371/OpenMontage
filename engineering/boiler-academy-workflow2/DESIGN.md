# Boiler Academy — Workflow 2: Social Clip Factory

**Status:** DISCOVERY AND DESIGN ONLY. Nothing implemented, nothing committed, nothing pushed.
**Branch:** `boiler-academy-workflow2`, created from the accepted Workflow 1 HEAD
`35ddcb667dac30ed6c19e3af1e36a754f3b7b643`.
**Workflow 1 is a frozen dependency.** This design does not modify it.

---

## 1. What was inspected

| Area | Finding |
|---|---|
| `pipeline_defs/clip-factory.yaml` | 7 stages (idea → script → scene_plan → assets → edit → compose → publish), 5 gates, `beta`. The long-form → many-clips pipeline. Closest existing fit. |
| `skills/pipelines/clip-factory/*` | 8 directors. Script-director mines the transcript for hooks; scene-director plans per-clip framing; edit-director owns hook timing; publish-director does per-platform metadata. |
| `pipeline_defs/hybrid.yaml`, `talking-head.yaml` | Source-footage pipelines; already the basis of Workflow 1. Nothing further to take for social. |
| `lib/media_profiles.py` | **`YOUTUBE_SHORTS`, `INSTAGRAM_REELS`, `TIKTOK` all exist at 1080×1920**; `INSTAGRAM_FEED` 1080×1080. No 4:5 profile. |
| `tools/video/auto_reframe.py` | **available.** `ASPECT_PRESETS` = portrait 9:16, square 1:1, landscape 16:9, cinematic 21:9, **vertical_4_5**. Capabilities: `aspect_ratio_conversion`, `face_tracked_crop`, `smart_reframe`, `center_crop`. |
| `tools/analysis/face_tracker.py` | **UNAVAILABLE** — needs `mediapipe` + `opencv-python`. Without it `auto_reframe` falls back to **center-crop** (documented in its own install text). |
| `video_compose` | `compose_target = {width, height, fit: "pad"\|"cover"}` in `edit_decisions.metadata` gives any aspect without a named profile. `fit: "cover"` = scale-to-fill + centre-crop; `fit: "pad"` = letterbox. |
| `video_trimmer` | `cut` / `speed` / `concat`. Frame-accurate cutting. |
| `video_stitch` | Concat/crossfade/PiP; copy path when compatible. |
| `subtitle_gen` | SRT/VTT/JSON, `max_chars_per_line`, `max_words_per_cue`, `corrections`, `highlight_style` (`none`/`word_by_word`/`karaoke`). |
| `remotion_caption_burn` | **available.** `words_per_page`, `font_size`, `highlight_color`, `overlays`, `force_ffmpeg` — word-level emphasis for mobile captions without building anything. |
| Canonical subtitle contract | `video_compose` 0.2.1 after B10: `position` → SSA Alignment `bottom-center: 2, center: 10, top-center: 6`, pixel-verified. `font_size`/`vertical_margin` in video pixels, PlayRes-converted. |
| `audio_energy` | `energy_profile`, **`best_window`**, `find_music_offset`. Usable as one candidate-ranking signal. |
| `scene_detect`, `silence_cutter`, `frame_sampler`, `video_analyzer` | All available; same tools Workflow 1 uses. |
| `export_bundle` | `package_export`, `write_publish_log`; accepts `platform`, `title`, `description`, `tags`, `hashtags`, `chapters`, `subtitles_path`. `platform` is a free string label. |
| `visual_qa` | `extract_review_frames`, `probe_video`, `check_audio_levels`. |
| `lib/checkpoint.py` | Gate enforcement proven in Workflow 1: a gated stage cannot be written `completed` without `human_approved=True`; stage prerequisites enforced independently. |
| `clip_search` / `direct_clip_search` | **Stock-footage search, not hook extraction.** Irrelevant here. |
| Artifact schemas | All carry a free-form `metadata` object; `edit_decisions.render_runtime` enum already includes `ffmpeg`. |

## 2. What clip-factory already provides

Genuinely reusable thinking: transcript-as-search-surface, ranked candidate list, self-contained-clip requirement, clean in/out points that don't start or end mid-sentence, per-clip subtitle offsets, batch consistency (same hook zone / subtitle zone / brand area across a series), per-platform publish metadata, and N-independent-deliverables orchestration.

## 3. Reusable unchanged

- **Tools:** `video_trimmer`, `video_compose`, `auto_reframe`, `subtitle_gen`, `remotion_caption_burn`, `audio_mixer`, `audio_energy`, `scene_detect`, `frame_sampler`, `visual_qa`, `export_bundle`, `video_stitch`.
- **Profiles:** `YOUTUBE_SHORTS` / `INSTAGRAM_REELS` / `TIKTOK` (1080×1920) and `INSTAGRAM_FEED` (1080×1080) — no new profile needed for the primary target.
- **Contracts:** the canonical subtitle contract (post-B10), `compose_target`, `lib/checkpoint.py` governance, every existing artifact schema.
- **Skills:** `meta/reviewer` (QA), `meta/checkpoint-protocol`.
- **Workflow 1 policy:** `skills/creative/technical-training.md` remains binding for *technical meaning*, even though its pacing rules do not apply here (§9).

## 4. Conflicts with Boiler Academy requirements

| # | Conflict | Where | Resolution |
|---|---|---|---|
| C1 | **clip-factory re-transcribes the source from scratch** (`required_tools: [transcriber]` at `script`). | `clip-factory.yaml`, script-director | Workflow 2 consumes Workflow 1's **approved** transcript. Re-deriving it invites drift between what the lesson was approved as and what the clip claims. |
| C2 | **"Optimize The First 2-3 Seconds"** — front-load the hook, "no setup for setup's sake". | `clip-factory/edit-director.md` | Legitimate for distribution, but must never move a safety warning away from the instruction it qualifies, nor open on a conclusion whose premise was cut. Constrained by §9. |
| C3 | **Energy-based selection** — "selecting too many calm, same-energy clips" is listed as a failure. | `clip-factory/script-director.md` | A calm, careful measurement explanation is exactly what Boiler Academy should clip. Energy is one signal, never a filter. |
| C4 | **"OpenMontage does not yet have first-class auto-reframe"** — stale. | `clip-factory/scene-director.md` | `auto_reframe` exists and is available. But `face_tracker` is unavailable, so face-tracked crop silently degrades to centre-crop — the reframing policy must gate on that (§10). |
| C5 | No notion of **protected segments** or **technical provenance**. | all clip-factory directors | New Boiler Academy policy (§9). |
| C6 | clip-factory has **no immutable-parent contract**. | pipeline-wide | Workflow 2 must treat the approved lesson as read-only and verify its SHA-256 before use. |
| C7 | **The Workflow 1 handoff writer does not exist.** `workflow2_input` appears only as a documented contract in the boiler-lesson manifest and EP skill — no code writes it. | discovery | §13. Workflow 2 must build the handoff from Workflow 1's real artifacts, not assume the file. |

## 5. Proposed stages — pipeline `boiler-social`

Nine stages, four gates. Derived from clip-factory's shape, re-cut for an approved-lesson input.

| # | Stage | In | Out | Gate |
|---|---|---|---|---|
| 1 | `intake` | Workflow 1 lesson + artifacts | `brief` (verified parent, platform mix, clip-count target) | **G1** |
| 2 | `candidates` | transcript, chapters, key moments, protected segments | `script` (ranked candidate windows with evidence) | — |
| 3 | `selection` | ranked candidates | `script` (approved subset, hooks, editorial titles) | **G2** |
| 4 | `framing` | selected clips + sampled frames | `scene_plan` (per-clip aspect, reframe mode, safe zones) | **G3** |
| 5 | `assets` | per-clip transcript slices | `asset_manifest` (per-clip SRT, title/CTA cards) | — |
| 6 | `edit` | scene_plan + assets | `edit_decisions` (per-clip cuts, captions, overlays, `render_runtime: ffmpeg`) | — |
| 7 | `compose` | edit_decisions | `render_report`, per-clip MP4s | — |
| 8 | `qa` | rendered clips | `final_review` | — |
| 9 | `publish` | approved clips | `publish_log` + per-platform bundle | **G4** |

Why nine and not clip-factory's seven: `intake` is new (parent verification is the whole safety basis) and candidate *generation* is split from candidate *selection* so the human approves a shortlist rather than rubber-stamping a ranking. Why not Workflow 1's thirteen: there is no ingest/transcribe/analyse work — that was done and approved upstream — and no lesson-planning stage.

## 6. Human gates — four, with rationale

| Gate | Stage | Approves | Why it must be human |
|---|---|---|---|
| **G1** | `intake` | which approved lesson, verified by SHA-256; platforms; clip count | Prevents clipping an unapproved or superseded lesson. Cheap, and it anchors provenance for everything downstream. |
| **G2** | `selection` | **every candidate clip, its hook text, and its editorial title** | The single safety-critical gate. This is where a clip could misrepresent the teaching. Merged selection + hook approval because they are one judgement: "is this clip honest and self-contained?" |
| **G3** | `framing` | per-clip aspect, crop/reframe mode, what is guaranteed visible | A crop can hide the component being demonstrated. Only a human can say the crop still teaches. |
| **G4** | `publish` | final clips, captions, titles, descriptions, CTA | Last check before anything leaves the building. |

`assets`, `edit`, `compose`, `qa` are ungated: they execute decisions already approved at G2/G3, and QA findings route back rather than forming their own gate.

Workflow 1's six gates are **not** copied. G1(scope)→G1, G2(lesson plan)→absorbed upstream, G3(cuts)→G2, G4(callouts)→G2/G3, G5(QA)→folded into G4, G6(publish)→G4. Four gates is the minimum that still puts a human in front of every decision that can misrepresent the teaching.

## 7. Candidate-selection logic

Evidence-based, never vibes. For each window, gather:

| Signal | Source | Role |
|---|---|---|
| Chapter boundaries | Workflow 1 `scene_plan` chapters | A chapter is the natural self-contained unit |
| Key moments | Workflow 1 handoff `key_moments` | Pre-identified measurement / fault_code / safety_check / demonstration / explanation |
| Sentence boundaries | approved transcript word timestamps | Clips must not start or end mid-sentence |
| Semantic completeness | transcript | Does the window contain both the claim *and* its supporting reasoning? |
| Scene stability | `scene_detect` | A window spanning many cuts is harder to reframe |
| Audio energy | `audio_energy` `energy_profile` / `best_window` | One ranking input only — never a filter (C3) |
| Protected-segment overlap | Workflow 1 `protected_segments` | Determines the trim policy (§9) |
| Duration fit | 30–90 s | Windows outside the band are trimmed only at sentence boundaries, never mid-thought |

**Ranking** is a transparent score with per-signal contributions recorded in the artifact, so a reviewer can see *why* a clip ranked where it did. Never a black box.

**Self-containment test** (all must hold): the clip states its own subject; no unresolved pronoun referring outside the window; any conclusion's premise is inside the window; any safety caveat attached to an instruction travels with it.

## 8. Hook policy

| Type | Definition | Allowed |
|---|---|---|
| **A — Extractive hook** | The instructor's **actual words**, quoted verbatim from the approved transcript, with a `transcript@MM:SS` reference | **Yes — preferred.** Verified by string-matching the transcript, not by recall. |
| **B — Editorial title** | A truthful summary written by the team, visually presented as a **title/label**, never in quotation marks, never attributed to the instructor | **Yes**, when it makes no technical claim absent from the clip |
| **C — Fabricated quote** | Any wording presented as something the instructor said that they did not say — including tightened paraphrase, "cleaned-up" grammar inside quote marks, or a merged quote spliced from two places | **Never** |

Rules: an A hook must match the transcript substring exactly (leading/trailing punctuation aside); trimming an A hook must not invert or strengthen its meaning ("this *can* cause…" must never become "this causes…"); a B title must be visually distinguishable from speech (no quote marks, brand-styled card); every hook carries `hook_type` and provenance in the output contract. Uncertainty stays uncertain — hedged statements keep their hedge.

## 9. Technical-context safety policy

Workflow 2 is distribution-first for **pacing and presentation**, and training-first for **meaning**. `skills/creative/technical-training.md` continues to bind on:

- no invented measurements, fault causes, gas-safety conclusions, wiring instructions, manufacturer specifications or component identification;
- provenance on every on-screen technical element;
- uncertainty preserved.

Its *pacing* rules (no pattern interrupts, no cadence targets) do **not** apply — tighter pacing, dead-time removal and stronger openings are legitimate here.

**Prohibited transformations** — each is a hard reject at G2:

1. Removing context that changes a diagnostic conclusion.
2. Separating a safety warning from the instruction it qualifies.
3. Splicing measurements into a misleading sequence (a clip must not imply a reading was taken under conditions it wasn't).
4. Inventing values or specifications.
5. Turning a hedged statement into a definite one.
6. Fabricating or merging a quote.
7. Altering the instructor's stated technical conclusion.

**Protected-segment interaction** — the precise rule:

| Case | Policy |
|---|---|
| Clip window **fully contains** a protected segment | Allowed. The protected segment must appear **at full length, unaltered** — no internal trim, no speed change, no cut inside it. |
| Clip window **partially overlaps** a protected segment | **Rejected by default.** A half-shown measurement is the misleading case the policy exists to prevent. It may only proceed if the human at G2 explicitly extends the window to contain the whole segment, or explicitly excludes it entirely. |
| Clip window is **entirely inside** a protected segment | Allowed only if the excerpt is self-contained and does not truncate a reading mid-settle. Flagged for G2. |
| **Reframing** a protected segment | The crop must keep every element needed to read the procedure (§10). If it cannot, the clip is rejected or falls back to a padded treatment. |
| **Speed changes** inside a protected segment | **Never.** |

A clip that touches a protected segment records the interaction explicitly in its output metadata — never silently.

## 10. Vertical / reframing strategy

**Primary target: 9:16, 1080×1920** (`YOUTUBE_SHORTS` / `INSTAGRAM_REELS` / `TIKTOK` — identical geometry, so one render serves all three; only metadata differs). Secondary: 1:1 (`INSTAGRAM_FEED`), 4:5 via `auto_reframe`'s `vertical_4_5` or `compose_target`, 16:9 passthrough. **No 4:5 media profile exists** — use `compose_target`.

**Never stretch.** Aspect is changed only by cropping or padding.

Conservative hierarchy, most-preserving first:

| Tier | Method | Use when | Tooling |
|---|---|---|---|
| **1 — Intelligent reframe** | `auto_reframe` face-tracked crop | Talking-head, subject moves, **and `face_tracker` is available** | `auto_reframe` + `face_tracker` |
| **2 — Static crop** | Fixed crop window, chosen against sampled frames | Subject stays put; everything essential inside the window | `auto_reframe` centre-crop, or `compose_target` `fit: "cover"` |
| **3 — Padded / blurred background** | Full landscape frame inside vertical, background fill | Wide shots, screen recordings, multi-element demos | `compose_target` `fit: "pad"` |
| **4 — Keep landscape** | Publish 16:9, or don't publish this clip | Nothing vertical is honest | — |

**Blocking constraint:** `face_tracker` is **unavailable** (needs `mediapipe` + `opencv-python`), and `auto_reframe` degrades to **centre-crop silently**. Tier 1 is therefore not currently reachable. The pipeline must **assert** face-tracking availability before claiming an intelligent reframe, and drop to Tier 2/3 with the reason recorded — never present a centre-crop as a tracked reframe.

**Must never be cropped out:** measurement displays and gauges; the component being demonstrated; hands and tools needed to follow the procedure; on-screen labels or captions the explanation depends on. Enforcement is human at G3, supported by `frame_sampler` stills from the clip's own window (start/middle/end) with the proposed crop drawn on — not judged from the first frame alone.

## 11. Caption strategy

Reuse the corrected canonical contract — **no new caption engine**.

- **Source:** slice the approved transcript; re-time to clip-relative zero. Never re-transcribe (C1).
- **Engine A — `video_compose` burn** with canonical fields (`font`, `font_size` in video px, `color`, `outline_color`, `background`, `position`, `vertical_margin`). Post-B10, `top-center`/`center`/`bottom-center` are pixel-verified.
- **Engine B — `remotion_caption_burn`** when word-level emphasis is wanted: `words_per_page`, `highlight_color`, `font_size`, `overlays`. Short clips, so the Remotion cost is bounded (§ performance).
- **Mobile sizing:** larger than Workflow 1's 40 px — a 1080×1920 frame wants roughly 56–72 px. Exact value set once at implementation and held constant across the batch.
- **Line wrapping:** intentional breaks at semantic boundaries via `max_chars_per_line`, not libass auto-wrap.
- **Safe zones:** platform UI overlays the bottom ~15 % and top ~10 % of a 9:16 frame. Captions sit in the middle-lower band; the exact margin is a `vertical_margin` value fixed per platform and recorded.
- **Collision:** if the source has burned-in captions (as Boiler Academy's Welcome video does), new captions move to the opposite band — checked on real frames, as in Dry Run 0.
- **Glossary:** reuse Workflow 1's `corrections` map so a fault code spelled correctly in the lesson stays correct in the clip.

## 12. Branding and CTA

**Reuse only the discovered tokens:** navy `#002147`, orange `#FF4500`, hover `#D13C00`, blue `#1E90FF`, text `#333333`, light `#F3F4F6`. **The five UNRESOLVED items (typeface, dark-background logo variant, on-card text colour, intro/outro sting, lower-third spec) remain unresolved and must not be invented.** A social playbook variant may adjust caption scale and safe zones; it inherits everything else from `styles/boiler-academy.yaml`.

Restraint is the rule: logo small and static in a fixed corner; orange reserved for safety emphasis only, never decoration; no music, no sound effects, no synthetic voice; no zoom-punch montage, no meme framing. This is technical training, not a trailer.

**CTA policy** — authored separately from teaching content, never spliced into it:

- Options: "Watch the full lesson", "Continue in Boiler Academy", "Learn the full F.L.A.M.E. method".
- A CTA may occupy a **tail card after** the teaching content ends, or a **static lower corner** that does not cover the demonstration.
- **A CTA must never truncate or interrupt a technical explanation.** If the clip needs its full duration, the CTA goes in the description instead, not on screen.
- No CTA inside a protected segment.

## 13. Workflow 1 input contract — what actually exists

**Critical finding: the handoff writer does not exist.** `workflow2_input` appears only as a documented shape in `skills/pipelines/boiler-lesson/executive-producer.md` and as a success criterion in `pipeline_defs/boiler-lesson.yaml`. No code writes the file.

| Field | Status |
|---|---|
| approved final lesson path | **Concrete** — `render_report` / `final_review` |
| final lesson SHA-256 | **Must be computed** by Workflow 2 at `intake` |
| transcript with timestamps | **Concrete** — `artifacts/transcripts/*_transcript.json` (proven in Dry Run 0: 26 segments, 326 word timestamps) |
| subtitles | **Concrete** — generated `.srt` |
| chapters | **Contract only** — `scene_plan.metadata.boiler_academy.chapters`; shape defined, never populated by a real run |
| key moments | **Contract only** — defined in the handoff shape |
| candidate hooks | **Contract only** |
| protected segments | **Contract only** — shape fully specified in the selection-director; no real run has produced one |
| source provenance | **Concrete** — `SOURCE_PROVENANCE.json` pattern established |
| branding metadata | **Concrete** — `styles/boiler-academy.yaml` |
| lesson / source identifiers | **Concrete** — `project.json` |

**Resolution that keeps Workflow 1 frozen:** Workflow 2's `intake` reads Workflow 1's **artifacts directly** and *constructs* the handoff object itself, using `handoff/workflow2_input.json` when present and falling back to the artifacts when not. Absent optional blocks (chapters, key moments, protected segments) are recorded as **absent**, never invented — and their absence downgrades what Workflow 2 may claim: with no protected-segment list, every candidate touching a measurement must be reviewed manually at G2 rather than auto-screened.

## 14. Workflow 2 output contract

Per clip, in `render_report.metadata.boiler_social.clips[]` and mirrored into `publish_log`:

```jsonc
{
  "clip_id": "c01",
  "parent_lesson_id": "…", "parent_lesson_sha256": "…",
  "parent_source_start_seconds": 612.4, "parent_source_end_seconds": 668.9,
  "final_duration_seconds": 56.5,
  "transcript_excerpt": "…verbatim from the approved transcript…",
  "hook": { "type": "extractive" | "editorial",
            "text": "…", "provenance": "transcript@10:12" },
  "editorial_title": "…",
  "aspect_ratio": "9:16", "output_resolution": "1080x1920",
  "reframe": { "mode": "face_tracked" | "static_crop" | "padded" | "landscape_kept",
               "reason": "face_tracker unavailable — static crop verified at G3",
               "guaranteed_visible": ["…"] },
  "captions": { "engine": "video_compose" | "remotion_caption_burn",
                "font_size_px": 64, "position": "bottom-center",
                "vertical_margin_px": 220, "safe_zone_note": "…" },
  "protected_segments": [ { "id": "ps1", "interaction": "fully_contained",
                            "unaltered": true } ],
  "technical_provenance": [ { "element": "…", "provenance": "transcript@10:20" } ],
  "cta": { "type": "tail_card" | "corner" | "description_only", "text": "…" },
  "output_path": "…", "output_sha256": "…",
  "qa": { "status": "pass", "checks": ["…"] },
  "publish_approval": { "approved": false, "approved_by": null, "approved_at": null,
                        "platforms": ["youtube_shorts", "instagram_reels", "tiktok"] }
}
```

## 15. New artifact schema — **not required**

Every artifact schema carries a free-form `metadata` object; `brief`, `script`, `scene_plan`, `asset_manifest`, `edit_decisions`, `render_report`, `final_review` and `publish_log` cover the stage outputs. `edit_decisions.render_runtime` already permits `ffmpeg`. This is the same conclusion Workflow 1 reached, and it held through implementation.

## 16. Directors to add — five, each justified

| Director | Stages | Why an existing one cannot serve |
|---|---|---|
| `boiler-social/executive-producer` | all | clip-factory's EP has no immutable-parent verification, no protected-segment vocabulary and no hook-type policy; its quality gates are batch consistency and hook speed. |
| `boiler-social/intake-director` | `intake` | **No equivalent exists anywhere.** Verifies the parent lesson by SHA-256, assembles the handoff from Workflow 1 artifacts, and records which optional blocks are absent. |
| `boiler-social/candidate-director` | `candidates`, `selection` | clip-factory's script-director **re-transcribes** (C1) and penalises calm clips (C3). This one consumes the approved transcript and applies the A/B/C hook policy and self-containment test. |
| `boiler-social/framing-director` | `framing` | clip-factory's scene-director says auto-reframe doesn't exist (C4) and has no must-stay-visible rule. This one owns the four-tier hierarchy and the face-tracker availability assertion. |
| `boiler-social/compose-director` | `assets`, `edit`, `compose` | clip-factory's edit-director front-loads hooks unconditionally (C2). This one carries the prohibited-transformation list, caption engine choice, and FFmpeg-first routing. |

**Reused unchanged:** `meta/reviewer` for `qa`, `meta/checkpoint-protocol`, and `skills/creative/technical-training.md` for technical meaning. A sixth director (publish) is **not** proposed — `clip-factory/publish-director` already does per-platform metadata and posting order, and its guidance does not conflict.

## 17. Validation plan on available footage

| Material | Proves | Cannot prove |
|---|---|---|
| **Dry Run 0 excerpt** (36 s, 1920×1080, real voice, captions, −16.2 LUFS) | Full clip path on an approved-lesson-like input: extraction, 9:16 reframe, mobile captions, branding, audio, output integrity | Nothing technical — it is a framework explanation |
| **`Welcome to Boiler Academy .mp4`** (189 s, 848×478) | Multi-candidate generation from a real transcript, chapter-based windows, self-containment test, hook extraction (A-type) against real wording, sub-1080p risk handling | Protected segments (none exist in it) |
| **`F.L.A.M.E. Metode.mp4`** (35 s, 1920×1080, **no audio**) | Graceful handling of a silent source: no captions, no fabricated hook, honest rejection as a clip candidate | Anything speech-based |
| **Short close-up** (16 s, 480×848 **portrait**, no speech) | Portrait-native handling, reframe tier selection when the source is already vertical, low-resolution risk | Any technical claim — none is supplied |

This validates clip extraction, vertical formatting, captions, branding, audio, reframing, source integrity and social output — exactly as scoped.

## 18. Deferred technical-social validation

Mirrors Workflow 1's deferral. Requires a real diagnostic lesson with protected segments:

1. A clip **fully containing** a protected measurement, rendered with it unaltered.
2. A **partial overlap** correctly **rejected** at G2, and the rejection reported.
3. A safety warning kept with its instruction under aggressive trimming.
4. An A-type extractive hook verified against a technical statement.
5. A reframe that keeps a gauge/display readable — and a rejection when it cannot.
6. Context-preservation review on a real diagnostic conclusion.
7. G2/G3 human approve/reject cycles on real technical clips.

Blocked by the same missing footage as Technical Dry Run 1, and to be run after it.

## 19. Implementation plan

1. `styles/boiler-academy-social.yaml` (or a social block in the existing playbook) — caption scale, safe zones; inherits brand tokens; unresolved items stay unresolved.
2. `skills/creative/social-distribution.md` — the distribution-first policy that *coexists with* `technical-training.md`: it relaxes pacing, and explicitly does **not** relax meaning.
3. `pipeline_defs/boiler-social.yaml` — 9 stages, 4 gates; validate against the manifest schema; satisfy the runtime-presentation contract test (needs an `idea`/`proposal`-named planning stage or an equivalent — resolve exactly as `boiler-lesson` did, by naming the planning stage `idea` and letting it carry G1).
4. The five directors.
5. Handoff reader/constructor in `intake-director` (no Workflow 1 change).
6. Contract tests: hook-type classification, protected-segment interaction rules, reframe-tier selection incl. the face-tracker assertion, caption safe-zone placement (pixel-verified, as B10 taught), parent SHA verification.
7. Dry run on the Dry Run 0 excerpt → one 9:16 clip.
8. Multi-candidate run on the Welcome video.
9. Engineering records.

Steps 1–4 are text/contract only and reviewable without rendering.

## 20. Files that would be created/modified

```
NEW  pipeline_defs/boiler-social.yaml
NEW  skills/creative/social-distribution.md
NEW  skills/pipelines/boiler-social/executive-producer.md
NEW  skills/pipelines/boiler-social/intake-director.md
NEW  skills/pipelines/boiler-social/candidate-director.md
NEW  skills/pipelines/boiler-social/framing-director.md
NEW  skills/pipelines/boiler-social/compose-director.md
NEW  styles/boiler-academy-social.yaml
NEW  tests/contracts/test_boiler_social_contract.py
NEW  engineering/boiler-academy-workflow2/*.md
MOD  skills/INDEX.md            (discoverability, as Workflow 1 did)
```

No new artifact schema. No change to Workflow 1 files. No new tool unless validation proves one necessary.

## 21. Blockers and unresolved decisions

| # | Item | Impact | Proposed resolution |
|---|---|---|---|
| **W2-1** | **`face_tracker` unavailable**; `auto_reframe` silently centre-crops | Tier-1 intelligent reframe unreachable; a centre-crop could be mistaken for tracked | Assert availability and record the actual mode. Installing `mediapipe` + `opencv-python` is an **owner decision** (local, free) — not assumed here. |
| **W2-2** | **Workflow 1 handoff writer does not exist** (C7) | Chapters / key moments / protected segments are contract-only | `intake` constructs the handoff from artifacts and records absent blocks. Alternatively add the writer to Workflow 1 later — but that unfreezes it, so **not** proposed now. |
| **W2-3** | No approved technical lesson exists | §18 deferred | Same deferral as Technical Dry Run 1. |
| **W2-4** | Sub-1080p sources upscale badly to 1080×1920 | Welcome video is 848×478; close-up is 480×848 | Record the risk; use for mechanism validation only, never as published output. |
| **W2-5** | Platform safe-zone margins not empirically measured | Captions could sit under platform UI | Measure once against real platform screenshots at implementation, or adopt conservative margins and record them as provisional. |
| **W2-6** | clip-factory's stale auto-reframe claim (C4) | A fresh agent reading it plans around a missing capability | Out of scope here; flag as a follow-up rather than editing another pipeline's director. |
| **W2-7** | B11 (transcriber raises on audio-less media) | `F.L.A.M.E. Metode.mp4` would crash a naive transcribe call | Workflow 2 never transcribes — it consumes Workflow 1's transcript. Unaffected. |

## 22. Performance

FFmpeg is the full-timeline renderer for every clip. Per clip: one frame-accurate cut+scale/crop encode, then one caption/overlay encode — **two full-clip passes** at 30–90 s each, which is trivial. `render_runtime: "ffmpeg"` in `edit_decisions` routes past `_needs_remotion()` exactly as in Workflow 1. Remotion is permitted only for short title/CTA cards and for `remotion_caption_burn` when word-level emphasis is chosen — bounded by clip length, and never the default for the clip body.

## 23. Readiness

**READY TO IMPLEMENT** — subject to one owner decision (**W2-1**: whether to install `mediapipe` + `opencv-python` to enable face-tracked reframing, or accept Tier 2/3 only) and acknowledgement of **W2-2** (Workflow 2 constructs the handoff itself so Workflow 1 stays frozen).

Neither blocks starting: steps 1–4 of §19 are text and contract work that can proceed immediately under Tier 2/3 assumptions.
