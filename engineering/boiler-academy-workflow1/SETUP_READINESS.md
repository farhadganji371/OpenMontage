# Boiler Academy Workflow 1 — Setup Readiness

**Verdict: SETUP COMPLETE / TECHNICAL VALIDATION DEFERRED**

**Date:** 2026-08-19 · **Branch:** `boiler-academy-workflow1` @ `f576df3` (= `main`)
Nothing committed, nothing pushed, upstream hardening PR untouched.

State: **READY FOR PRODUCTION TRIAL** with **TECHNICAL GOVERNANCE VALIDATION
PENDING** — see `TECHNICAL_DRY_RUN_1_PENDING.md`.

---

## 1. Inventory and classification

### A — REQUIRED FOR SETUP (complete)

| Item | Kind |
|---|---|
| `pipeline_defs/boiler-lesson.yaml` | new — 13 stages, 6 gates |
| `skills/creative/technical-training.md` | new — editorial policy, overrides `long-form.md` |
| `skills/pipelines/boiler-lesson/` × 6 directors | new |
| `styles/boiler-academy.yaml` | new — real brand tokens + 5 marked-unresolved |
| `lib/source_media_review.py` | modified — D1 + D2 + B6 |
| `tools/video/video_compose.py` | modified — B10, version 0.2.1 |
| `tests/lib/test_source_media_review_probe.py` | new — 22 tests |
| `tests/contracts/test_subtitle_style_contract.py` | modified — +5 pixel-placement tests |
| `docs/COMPOSITION_CONTRACTS.md`, `CHANGELOG.md`, `skills/INDEX.md` | modified — docs/discoverability |
| `engineering/boiler-academy-workflow1/*.md|.json` | new — engineering records |

### B — REQUIRED FOR LATER TECHNICAL VALIDATION

Protected-segment behaviour, dead-time positive path, G3/G4 approval cycles,
provenance-backed callouts, technical QA. All **implemented**; awaiting footage.
Enumerated in `TECHNICAL_DRY_RUN_1_PENDING.md`.

### C — OPTIONAL FUTURE IMPROVEMENT

B5 brand assets (§3 below) · B7 sub-HD risk threshold · B8 `_transcribe_if_available`
model hardcoded to `base` · B9 CUDA runtime (transcription is CPU-only) · B11
transcriber crash on audio-less input · 96 kHz AAC resample from the loudnorm chain ·
a bespoke callout renderer **only if** the existing overlay/Remotion/diagram routes
prove insufficient (not built, by instruction).

### D — UNRELATED / DEFERRED

B3 `screen-demo.yaml` manifest failure (pre-existing, untouched) · F1–F5 from the
earlier hardening follow-ups · Workflow 2 (clip factory) — contract only, no code.

**Nothing was added merely to look complete.** Six directors, not ten; `qa` reuses
`meta/reviewer` and `publish` reuses `hybrid/publish-director` unchanged; no new
artifact schema; no callout renderer.

---

## 2. Architecture

Thirteen stages, FFmpeg-led:

`idea` (G1) → `ingest` → `transcribe` → `analyse` → `lesson_plan` (G2) →
`footage_selection` (G3) → `rough_cut` → `enhancements` (G4) → `captions` →
`audio` → `compose` → `qa` (G5) → `publish` (G6)

Principle: **FFmpeg spine, Remotion garnish.** `render_runtime="ffmpeg"` routes
through `_render_via_ffmpeg()` before `_needs_remotion()` is consulted — proven
in every render performed (`_remotion_render` call count: 0). Remotion is reserved
for short graphic segments stitched in; full-duration Remotion is **not** default.

`idea` exists because `tests/contracts/test_runtime_presentation_contract.py`
requires every composing pipeline to carry the runtime-selection contract in a
stage named `idea` or `proposal`. It holds G1, so the gate count stays at six.

## 3. Brand playbook

**Real, discovered values** (from `boiler_academy_email_assets/ba_email_brand.css`
+ its README): navy `#002147`, orange `#FF4500`, hover `#D13C00`, blue `#1E90FF`,
text `#333333`, light `#F3F4F6`. Provenance recorded in the playbook header.

**Unresolved — owner assets still needed** (5 markers in `quality_rules`, none
blocking; the workflow loads and runs):

| ID | Needed | Current safe fallback |
|---|---|---|
| U1 | Brand typeface | `Inter` — neutral placeholder, explicitly **not** claimed as Boiler Academy branding |
| U2 | Logo variant for dark backgrounds / transparent PNG | two raster logos exist outside the repo (`boiler academy logo design/`), no dark variant confirmed |
| U3 | On-card text colour | `#FFFFFF` on navy — a contrast requirement, not a declared brand token |
| U4 | Branded intro/outro sting | none — omitted from output rather than invented |
| U5 | Lower-third / callout treatment spec | navy box + white text, derived from the palette only |

Verified: playbook is schema-valid, `load_playbook("boiler-academy")` succeeds,
and 5 UNRESOLVED markers are present and visible.

## 4. Available-video validation

| Source | Used for | Result |
|---|---|---|
| `Welcome to Boiler Academy .mp4` (848×478, 60 fps, aac, 189.5 s) | Full non-technical path | **Dry Run 0 PASS** — real voice, `large-v3` transcript (26 seg / 326 words, CPU int8, 117.7 s), captions, −16.2 LUFS, FFmpeg-led 1080p padded output, source untouched. Re-verified after B10 with canonical `top-center` and no override. Low-resolution risk recorded honestly. |
| `F.L.A.M.E. Metode.mp4` (1920×1080, 30.3 fps, **no audio stream**, 35.1 s) | Silent-media ingest | **PASS** — correct video metadata; `has_audio: false`, `audio_codec: ""`, `channels: 0`; 4 representative frames; summary reads "without audio"; **no fake transcript, no fake audio**; source identical. Direct transcription **raises** rather than inventing output (B11). |
| `fallback.mp4` (480×848 **portrait**, 31.58 fps, aac, 16.4 s) — hands-on close-up | Ingest / orientation / resolution / continuity only | **PASS** — portrait orientation correctly detected; low-resolution risk raised; 4 frames; audio present but **no speech detected**; single continuous handheld shot. **No measurement, diagnosis, component identity, protected claim or callout was created** — none is supplied by the source. |
| `fallback (1).mp4` (1920×888, aac but −91 dB **digital silence**) | — | **REJECTED** as a source; not retried, not modified. |

## 5. Gate implementation — verified, not asserted

All six declared in the manifest and resolved by `checkpoint._stage_requires_approval`:

| Gate | Stage | `human_approval_default` |
|---|---|---|
| G1 source scope | `idea` | true |
| G2 lesson plan | `lesson_plan` | true |
| G3 footage selection/cuts | `footage_selection` | true |
| G4 technical enhancements/callouts | `enhancements` | true |
| G5 final QA | `qa` | true |
| G6 publish | `publish` | true |

**Enforcement proven behaviourally.** Attempting to write `completed` without
`human_approved=True` raised `CheckpointValidationError: GATE VIOLATION` for G1,
G3 and G4. Stage prerequisites are enforced independently (`transcribe` refused
to advance while `idea`/`ingest` were incomplete).

**Honest scope statement:** G3/G4 **framework is implemented and
contract-validated**; their **real technical behavioural validation is pending
Technical Dry Run 1**. Gate *enforcement* is proven; the *human decision cycle on
real technical cuts and callouts* is not, because no such footage exists.

## 6. Workflow 2 handoff

Contract only — no Shorts/Reels/TikTok logic anywhere. `publish` writes
`projects/<lesson-id>/handoff/workflow2_input.json` exposing: approved final video
path + sha256 + duration/resolution/fps, transcript with word timestamps,
subtitles path, chapters (with `flame_stage`), key moments, candidate hooks
(instructor's actual words only), protected segments, source provenance, branding
metadata, and lesson/source identifiers. Full shape in
`skills/pipelines/boiler-lesson/executive-producer.md`.

## 7. Long-form performance contract

`LONG_FORM_PERFORMANCE.md` — finalised, no invented benchmarks. Covers 5/10/20/40-minute
lessons: what scales linearly with duration (transcription at the measured 0.42×
real time, analysis passes, each full-duration encode, disk), what scales with
frame count (Remotion — the path avoided), what scales with cut count, which
operations stream-copy (concat; `-c:v copy` when no filter/profile forces
otherwise) and which force an encode (frame-accurate segment cuts, subtitle burn,
overlays, resize), the Remotion boundary, and duplicate-encode traps. Worst case is
three full-duration encodes; one or two are typical. **Full-duration Remotion =
NOT DEFAULT** is preserved and proven.

## 8. Test totals

| Suite | Result |
|---|---|
| Workflow 1 targeted (source-media probe + empty, subtitle style + margin, runtime-presentation, video_compose QA) | **128 passed** |
| Pipeline manifests | 14 loaded; only pre-existing `screen-demo` fails (B3, untouched) |
| Playbooks | only pre-existing `anime-ghibli` invalid (F1); `boiler-academy` valid + loadable, 5 UNRESOLVED markers |
| `boiler-lesson` skill references | 10/10 resolve |
| **Full repository suite** | **1582 passed, 12 skipped, 0 failed** |
| `git diff --check` | clean |

## 9. Generated / local-only evidence

`projects/boiler-academy-dryrun-00/` — 106 MB, **gitignored** (`projects/` in
`.gitignore`, verified with `git check-ignore`). Contains the excerpt master,
two final renders, the levelled WAV, frames, transcripts and analysis JSON. Kept
locally as validation evidence; nothing generated can reach a commit.

Small committable provenance kept: `engineering/boiler-academy-workflow1/SOURCE_PROVENANCE.json`
(1.4 KB) — sha256/size/mtime of all four owner sources, so a future run can prove
they are still untouched.

**Source-folder cleanliness:** 0 strays in the Boiler Academy folder, 0 in
Downloads. No owner recording was deleted, edited or moved.
