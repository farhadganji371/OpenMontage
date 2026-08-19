# Dry Run 0 (retry) — real-footage pipeline smoke test: **PASS**

**Date:** 2026-08-19
**Branch:** `boiler-academy-workflow1` @ `f576df3` (= `main`). Tracked modifications
still only `lib/source_media_review.py` (D1/D2/B6). Nothing committed, nothing
pushed, upstream PR untouched.
**Workspace:** `projects/boiler-academy-dryrun-00/` (gitignored).
**Prior attempt:** stopped correctly — `fallback (1).mp4` audio was digitally
silent (−91 dB). That source stays rejected; see `DRY_RUN_0.md`.

## Source

| | |
|---|---|
| Path | `C:\Users\farha\OneDrive\Farhad Business Hub\02 Boiler Academy\Welcome to Boiler Academy .mp4` |
| sha256 | `ac9fd5a2498a00498990d38d723f67d7ed09d758b83379aad36bbc4f9b02445d` |
| Size / mtime | 21,650,217 bytes / 2026-05-07 16:50:12 (mtime_ns 1778169012063732800) |
| Probe (ingest, schema-valid) | **848×478**, 60.0 fps, h264, 189.52 s, `has_audio: true`, aac, 48 kHz, 2 ch, 913.9 kbps |
| Quality risk (visible, not suppressed) | **`Low resolution (848x478) — may appear pixelated in final output`** — carried into `planning_implications`. The final 1080p container is an *upscale* of 478-line content; the source is not HD and is not claimed to be. |

Integrity after the full run: sha256/size/mtime identical; source folder gained
zero files (checked for frames/transcripts/scenes/srt strays: none).

## Excerpt (non-destructive; source never trimmed in place)

| | |
|---|---|
| Window | **108.95 s → 144.90 s** (35.95 s) |
| Boundaries | starts at the word-timestamped sentence start "At the center of the Boiler Academy is our diagnostic framework." (word "At" @ 109.10, cut −0.15 s lead-in); ends after "…relying only on fault codes." (segment ends 144.46; next speech 145.42) |
| Reason | the one self-contained teaching unit in the video: introduces the diagnostic framework, names F.L.A.M.E., expands the acronym, and explains its on-site purpose. Chosen for **teaching coherence** — sentence-boundary entry/exit, no mid-thought edges. Not chosen for pace, hook, or retention. |
| Derived clip | `assets/video/excerpt_1080.mp4` inside the workspace |

Excerpt transcript (verbatim segments): "…At the center / of the Boiler Academy
is our diagnostic framework. / This framework is called the F.L.A.M.E. method.
That stands for Fault Identification, / Logical Analysis, Assessment of the
Components, Methodical Repair Planning and Execution and / Testing. This method
gives you structure to follow when you are on site, instead of jumping /
straight to the parts or relying only on fault codes."

## Stage results

| # | Purpose | Result |
|---|---|---|
| 1 | Read-only ingest | **PASS** — `review_source_media` with `project_dir`; artifact `source_media_review_welcome.json` schema-valid |
| 2 | Metadata | **PASS** — full video+audio probe above (D1 fix live) |
| 3 | Representative frames | **PASS** — 4 frames in `artifacts/source_review_frames/Welcome to Boiler Academy _32e450c988/` (B6 fix live) |
| 4 | large-v3 transcription | **PASS** — CPU forced (`CUDA_VISIBLE_DEVICES=""` + tool's own fallback: `cublas64_12.dll not found` recorded); device `cpu`/`int8`; 184.4 s audio in **117.7 s wall**; language `en` |
| 5 | Word timestamps | **PASS** — 26 segments, 326 words; excerpt boundary located from word timing |
| 6 | Silence evidence | **PASS** — `silence_cutter mode="mark"` (−35 dB / ≥0.8 s): **0 segments** on the excerpt (continuous narration) |
| 7 | Visual-change evidence | **PASS** — `scene_detect method="content"`: **1 scene** (single continuous studio shot); output routed to workspace `artifacts/analysis/excerpt.scenes.json` |
| 8 | Transcript-gap evidence | **PASS** — gaps ≥0.8 s inside the excerpt: **NONE** (full-file gaps 92.5→93.5, 144.46→145.42, 152.28→153.48 all outside the window) |
| 9 | Honest structure | **PASS** — introductory content mapped to topic chapters, `flame_stage: null` (no diagnostic procedure is performed; F.L.A.M.E. is *described*, not executed): ch1 0.30–48.64 Welcome & who it's for; ch2 48.64–101.88 The problem with guess-based fault-finding; ch3 108.95–144.46 The F.L.A.M.E. framework (the excerpt); ch4 145.42–183.76 Learning hub contents & how to start |
| 10 | Real voice preserved | **PASS** — the instructor's own recorded audio is the only voice; no TTS tool invoked anywhere |
| 11 | Training-first stability handling | **PASS** — one stable shot, zero silences, zero gaps → **zero cut candidates**; no pattern interrupt, no B-roll cadence, stability treated as content |
| 12 | Captions | **PASS** — `subtitle_gen` from the real transcript (10 cues, 42 chars/line, 9 words/cue); canonical contract carried font/size/colours/box/margin. See finding B10 below for the alignment quirk and the sanctioned override used |
| 13 | Audio processing | **PASS** — `audio_mixer` mix + loudnorm (I=−16, LRA=11, TP=−1.5) on the instructor's own track; measured on final: **I = −16.2 LUFS, LRA 3.6 LU, true peak −8.0 dBTP** |
| 14 | FFmpeg-led composition | **PASS** — every render call routed `_render_via_ffmpeg` (counters: initial run ff=2/rem=0; caption re-render ff=1/rem=0; **total ff=3, remotion=0**) |
| 15 | No full-duration Remotion | **PASS** — `_remotion_render` never called; no Remotion asset was needed for this smoke test (title/end cards deliberately omitted — minimal treatment preferred) |
| 16 | Source integrity | **PASS** — byte/timestamp identical; folder clean |

G3: **NO CUTS PROPOSED / NO DESTRUCTIVE EDIT REQUIRED** — zero corroborated
dead-time candidates existed, and none was manufactured.

## Output

| | |
|---|---|
| Path | `projects/boiler-academy-dryrun-00/renders/dryrun0_final.mp4` |
| Spec | 1920×1080, 30 fps, H.264 yuv420p, AAC stereo, 35.97 s, 20.3 MB |
| Geometry | source AR 848:478 (≈1.774) vs 16:9 (≈1.778) → `scale=1920:1080:force_original_aspect_ratio=decrease` + centred `pad` (≈2 px pillars per side) + `setsar=1`, fps 30. **No stretch, no crop** — aspect preserved by deliberate padding |
| Encode passes | 3 full-excerpt encodes at crf 18 (excerpt cut/normalise; final subtitle burn ×2 — the second burn replaced the first after the B10 discovery), plus the audio loudnorm chain. AAC output at 96 kHz (side effect of the loudnorm chain's internal resample; noted, harmless) |
| Post-render self-review | `final_review: pass` |
| Decode check | clean (`ffmpeg -v error` silent) |
| Captions on frame | verified visually: navy `#002147` box, white text, **top-center**, clear of the source's own burned-in captions at the bottom |

## New shared-source finding — **B10** (not fixed here; dry run used the sanctioned override)

**`video_compose.SUBTITLE_POSITION_ALIGNMENT` maps canonical positions to ASS
*numpad* alignment values, but this ffmpeg build (9.0, libass) parses
`force_style` Alignment in *SSA legacy* notation.** The two systems agree at
`2` = bottom-center — which is why every earlier render (the whole hardening
validation used bottom-center) was correct — but diverge elsewhere. Proven by
pixel probe on synthetic 1920×1080 frames:

| force_style value | Intended (numpad) | Rendered |
|---|---|---|
| `Alignment=8` | top-center | **middle-left** (x 50–496, y 526–552) |
| `Alignment=6` | — (SSA top-center) | **top-center** (cx 959, y 47–74) |
| `Alignment=2` | bottom-center | bottom-center (cx 959, y 1005–1031) |

Consequences: canonical `position: "top-center"` renders mid-left and
`position: "center"` (numpad 5 = SSA top-left flag +1) would render top-left on
this build. The first Dry Run 0 final exhibited exactly this (caption box
mid-left); it was caught by frame inspection.

**Resolution inside the dry run (no source change):** the Rev 2A layered
contract's explicit-override layer — `inputs["subtitle_style"] = {"alignment": 6}`
— which by design beats the canonical enum. The final render uses it, and the
resulting frame is verified top-center.

**Recommended fix (owner decision, separate change):** map canonical positions
to SSA values (`bottom-center: 2, center: 10, top-center: 6`) or emit `\an`
overrides per cue; add pixel-verified placement tests for *all three* positions
(the existing suite pixel-verifies only bottom placement — that gap is how B10
survived Rev 2A). Also re-check `skills/pipelines/talking-head/compose-director.md`
guidance after the fix.

## Workspace inventory (all generated files inside the project)

`artifacts/`: source_media_review(_welcome).json, source baselines,
source_review_frames (both sources), transcripts (both sources),
captions/excerpt.srt, analysis/excerpt.scenes.json, qa_frames(+v2).
`assets/`: video/excerpt_1080.mp4, audio/narration_mix.wav.
`renders/`: dryrun0_final.mp4 (+ .final_review_frames). Plus project.json,
events.jsonl.

## Still requiring genuine technical footage (unchanged — Dry Run 1 scope)

- a protected technical segment (measurement / gas or electrical test /
  continuous procedure) exercised end-to-end, including the discard of any
  overlapping dead-time candidate
- a technical callout with instructor-supplied provenance through gate G4
- at least one genuine corroborated dead-time proposal stopped at G3 for a real
  owner decision
- the full governed pipeline run (G1–G6 checkpoints written through
  `lib/checkpoint.py`) rather than a smoke-test script

## Verdict

**DRY RUN 0: PASS** — all sixteen purposes proven on real owned footage, zero
fabricated content, zero destructive edits, source byte-identical, and one real
shared-source defect (B10) discovered, pixel-diagnosed, worked around through
the sanctioned override layer, and recorded for a proper fix.
