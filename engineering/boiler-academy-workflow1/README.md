# Boiler Academy Workflow 1 — implementation record

**Status:** built, validated, **uncommitted**. Nothing pushed. The four accepted
hardening commits are untouched. Work now sits on the local branch
`boiler-academy-workflow1`, created from `f576df3`.

One tracked file is modified — `lib/source_media_review.py`, the D1/D2 defect
correction. Everything else is additive.

| Record | What it covers |
|---|---|
| [`DESIGN.md`](DESIGN.md) | The accepted architecture (Phase 1–5 design). See correction below. |
| [`STT_ENABLEMENT.md`](STT_ENABLEMENT.md) | Owner Decision A — faster-whisper install, hardware, CUDA finding, model choice |
| [`LONG_FORM_PERFORMANCE.md`](LONG_FORM_PERFORMANCE.md) | Owner Decision B — encode budget, stream-copy vs encode, duration scaling, routing proof |
| [`DEFECT_CORRECTION_D1_D2.md`](DEFECT_CORRECTION_D1_D2.md) | D1/D2 root causes, corrections, regression tests, owned-footage before/after |
| [`DEFECT_CORRECTION_B6.md`](DEFECT_CORRECTION_B6.md) | B6 — read-only source guarantee: evidence routed to the project workspace |
| [`DEFECT_CORRECTION_B10.md`](DEFECT_CORRECTION_B10.md) | B10 — SSA alignment semantics, pixel-verified position contract |
| [`DRY_RUN_0_RETRY.md`](DRY_RUN_0_RETRY.md) | Dry Run 0 PASS on the Welcome video (B10 discovered here) |
| [`DRY_RUN.md`](DRY_RUN.md) | Phase 8 — what was proven on real footage, why the dry run stops at READY FOR FOOTAGE, and two pre-existing defects found |

## Files created (all new, none tracked yet)

```
pipeline_defs/boiler-lesson.yaml                        13 stages, 6 human gates
skills/creative/technical-training.md                   editorial policy; overrides long-form.md
skills/pipelines/boiler-lesson/executive-producer.md     orchestration + Workflow 2 handoff contract
skills/pipelines/boiler-lesson/idea-director.md          G1 — scope + runtime/renderer_family lock
skills/pipelines/boiler-lesson/ingest-director.md        ingest + transcribe
skills/pipelines/boiler-lesson/lesson-director.md        G2 — chapters / F.L.A.M.E.
skills/pipelines/boiler-lesson/selection-director.md     G3 — protected segments + dead-time proposals
skills/pipelines/boiler-lesson/compose-director.md       G4 — callouts, captions, audio, FFmpeg spine
styles/boiler-academy.yaml                              brand playbook (real tokens + 5 unresolved)
engineering/boiler-academy-workflow1/*.md               these records
projects/boiler-dryrun/                                 dry-run working dir (gitignored)
```

## Correction to `DESIGN.md`

The design named `video_compose._needs_remotion()` as the dominant long-form risk.
That function does return `True` for every cut, but `_render()` checks
`render_runtime` **first** and routes `"ffmpeg"` to `_render_via_ffmpeg()` before
`_needs_remotion()` is ever consulted. The risk is fully addressed by pipeline-local
routing; no global change is needed. Proven, not assumed — see
`LONG_FORM_PERFORMANCE.md` §1.

The design also proposed `tools/video/callout_render.py`. It was **not built**, per
the owner's instruction to prove the existing routes first. The compose-director
records the three existing routes that must be shown insufficient before any new
renderer is proposed.

## Known follow-ups (not actioned — shared source is out of scope for this phase)

| # | Item |
|---|---|
| ~~B1~~ | **FIXED** — video probe now authoritative via ffprobe. See `DEFECT_CORRECTION_D1_D2.md`. |
| ~~B2~~ | **FIXED** — `strategy="timestamps"`, correct result key, per-file output dirs. See `DEFECT_CORRECTION_D1_D2.md`. |
| B3 | `pipeline_defs/screen-demo.yaml` fails manifest validation — `Additional properties are not allowed ('production_modes' was unexpected)`. Pre-existing; unrelated to this work. |
| B4 | `skills/INDEX.md` does not list `creative/technical-training.md` or the boiler-lesson directors. Deliberately not edited so that no tracked file changes before review. One-line-per-skill addition when this work is committed. |
| B5 | `styles/boiler-academy.yaml` carries five UNRESOLVED brand tokens (typeface, logo variants, on-card text colour, intro/outro sting, callout treatment) awaiting owner assets. |
| ~~B6~~ | **FIXED** — evidence (frames + transcript side-files) now under `<project_dir>/artifacts/`; no-workspace and unwritable-workspace cases skip with explicit warnings, never write beside the source. See `DEFECT_CORRECTION_B6.md`. |
| B7 | Low-resolution threshold does not flag sub-HD sources such as 960×540. Repository-wide policy question. |
| B8 | `_transcribe_if_available` is hardcoded to the `base` model. Not on the Workflow 1 path. |
| ~~B10~~ | **FIXED & CLOSED** — canonical subtitle position map used ASS numpad values where the force_style path parses SSA legacy; now `bottom-center: 2, center: 10, top-center: 6`, pixel-verified for all three positions. See `DEFECT_CORRECTION_B10.md`. |
| B9 | CUDA runtime libraries absent — faster-whisper runs on CPU. Non-blocking optimisation; no CUDA packages installed, by instruction. |

## Validation run

| Check | Result |
|---|---|
| `pipeline_defs/boiler-lesson.yaml` against the manifest schema | **VALID** — 13 stages, 6 gates |
| `styles/boiler-academy.yaml` against the playbook schema + `load_playbook` | **VALID** |
| All 10 skill references resolvable | **PASS** — none missing |
| All 18 tools the pipeline requires | **available** |
| `tests/contracts/` (includes the governance tripwire that now covers this pipeline) | **1008 passed, 7 skipped** |
| D1/D2/B6 regression tests | **22 passed** (`tests/lib/test_source_media_review_probe.py`) |
| Full repository suite (required — shared source changed) | **1577 passed, 12 skipped, 0 failed** |
| `git diff --check` | clean |
| TypeScript | not run — no `.ts`/`.tsx` touched |
| Tracked files modified | **1** — `lib/source_media_review.py` |
