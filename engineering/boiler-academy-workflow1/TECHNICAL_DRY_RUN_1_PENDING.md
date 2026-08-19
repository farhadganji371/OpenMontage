# Technical Dry Run 1 — DEFERRED (future acceptance test, not a blocker)

**Status:** Workflow 1 setup is **COMPLETE**. The behaviours below are
**implemented and contract-validated but not behaviourally validated on real
technical footage**, because no genuine technical recording exists yet.

This file is the acceptance test to run when that footage arrives. It does not
block setup completion, production trial on non-technical lessons, or committing
the setup work.

---

## The distinction this record exists to preserve

| | Status |
|---|---|
| **Implementation** — pipeline, gates, contracts, tools, tests | **COMPLETE** |
| **Non-technical behavioural validation** — ingest, transcription, captions, audio, FFmpeg-led compose, source integrity | **VALIDATED** (Dry Run 0, PASS, on real owned footage) |
| **Technical behavioural validation** — protected segments, real cut proposals, G3/G4 approval cycles, provenance-backed callouts | **PENDING** |

Nothing below has been faked, simulated, or marked validated by inference.

---

## The eight behaviours awaiting real footage

| # | Behaviour | Implemented in | Why it cannot be validated yet |
|---|---|---|---|
| 1 | A **genuine protected technical segment** is declared, carried through planning, and survives to the final render at full length | `selection-director.md` protected-segment contract; `scene_plan.metadata.boiler_academy.protected_segments`; QA check "no protected segment is shorter in the output than in the source" | No owned footage contains a measurement, gas/electrical test, or continuous procedure to protect. Declaring one on introductory footage would be fabricating a technical claim. |
| 2 | A dead-time candidate **overlapping a protected segment is discarded**, and the discard is reported | `selection-director.md` fusion table (`discarded` classification) | Requires both a protected segment and a real overlapping candidate to exist in one clip. |
| 3 | A **genuine corroborated dead-time proposal** (all three signals: audio silence + low visual change + transcript gap) | `analyse` stage evidence gathering; `edit_decisions.metadata.boiler_academy.dead_time_proposals` | Dry Run 0's footage was continuously narrated: 0 silences, 0 in-window transcript gaps, 1 scene → correctly **zero** proposals. The zero result proved the logic does not invent candidates; it could not prove the positive path. |
| 4 | An **actual G3 approve/reject/shorten cycle** by the owner, applied to a real cut | `pipeline_defs/boiler-lesson.yaml` (`footage_selection`, `human_approval_default: true`); `lib/checkpoint.py` enforcement | There has never been a cut to approve. Gate *enforcement* is proven (see below); the human decision *cycle* is not. |
| 5 | A **provenance-backed technical callout** (`transcript@MM:SS` / `instructor_note:<id>` / `source_document:<path>`) rendered on real footage | `compose-director.md` callout contract; `video_compose operation="overlay"` | No technical fact exists in the owned footage to cite, and inventing one is the single thing this workflow exists to prevent. |
| 6 | An **actual G4 approval** of individual callouts | `enhancements` stage, `human_approval_default: true` | Depends on 5. |
| 7 | **Continuous measurement/test preservation** — settling time and stable framing kept intact, not trimmed | `technical-training.md` ("settling time is part of the measurement"); protected-segment enforcement | Requires footage containing a measurement that settles. |
| 8 | **Final technical QA on a real boiler procedure** — instructor confirms the lesson is teachable as cut | `qa` stage (G5) review focus | Depends on 1–7. |

---

## Minimum footage required to run this test

**60–90 seconds** is enough for the first pass:

- **1920×1080 or higher** (the two owned clips are 848×478 and 480×848 — both below production quality)
- **real recorded audio** with the instructor speaking (verify: `ffmpeg -i "<file>" -af volumedetect -f null -` → `max_volume` well above −60 dB)
- **one continuous technical procedure** — a measurement, a gas or electrical test, or a component demonstration that must not be trimmed
- **one natural dead-time section if available** — a fumble, a repositioning, a restart (optional; its absence only defers behaviour 3)
- **owner-supplied callout facts in writing** — the value, unit, and component name to display, so provenance can be `instructor_note` rather than inferred

Then, for full Validation #1: **5–10 minutes** across 2–3 clips (talking-to-camera, component close-up, measurement/diagnostic), same audio and resolution requirements, with the protected segments named by the instructor.

## Acceptance criteria

1. Ingest reports true resolution/fps/audio and honest quality risks.
2. `large-v3` transcript recovers the technical vocabulary (component names, fault codes, units) accurately enough to caption without correction, or the glossary map fixes what it misses.
3. At least one protected segment is declared with a `technical_category` and survives to the final render at full source length.
4. Every dead-time proposal cites its three signals and is classified; any overlapping a protected segment is `discarded` and reported.
5. G3 is presented to the owner with totals (source duration, proposed removal, resulting duration, counts per classification) and **no frame is cut before approval**.
6. Every callout carries non-`unverified` provenance and is individually approved at G4.
7. Final render: FFmpeg-led (`_remotion_render = 0`), 1920×1080, ≈−16 LUFS, decode-clean, captions readable and not colliding.
8. Source files byte- and timestamp-identical; nothing written beside them.
9. The instructor confirms the lesson is teachable as cut.

---

## What *is* already proven (so this test starts from a known-good base)

- **Gate enforcement is real, not declarative.** `lib/checkpoint.py` refuses to write a gated stage `completed` without `human_approved=True` — verified directly for G1, G3 and G4, each raising `CheckpointValidationError: GATE VIOLATION`. Stage prerequisites are enforced too (`transcribe` refused to advance while `idea`/`ingest` were incomplete).
- **All six gates are declared** in `pipeline_defs/boiler-lesson.yaml` and resolve through `checkpoint._stage_requires_approval`.
- **The non-technical production path works end to end on real owned footage** (Dry Run 0: PASS).
- **The proposal logic is conservative on real material** — it returned zero cuts where zero were justified.
- **Source media is provably read-only** (D1/D2/B6), and canonical captions are pixel-verified in all three positions (B10).

## Related open item

**B11** — `transcriber.execute()` raises `IndexError: tuple index out of range` (from the PyAV demuxer) on a file with **no audio stream**, instead of returning a failed `ToolResult`. Found on `F.L.A.M.E. Metode.mp4`. It does **not** produce a fake transcript, and the pipeline is guarded: `ingest` records `has_audio`, and the ingest-director instructs the `transcribe` stage to skip sources without an audio track. A proper fix (return `ToolResult(success=False, ...)` on a missing audio stream, with a regression test) is a separate owner-approved change.
