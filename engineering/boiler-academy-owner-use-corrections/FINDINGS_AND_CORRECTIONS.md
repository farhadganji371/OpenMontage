# Owner-Use Test — Findings and Corrections (F-1 … F-6)

**Branch:** `boiler-academy-owner-use-corrections`, from the accepted Production
Operations HEAD `7869826253cb97ee4587dc3755f4714827da979b`.
**Authoritative register:**
`projects/ba-phone-test-01-training-series-announcement/artifacts/OWNER_USE_TEST_FINDINGS.md`
(the completed owner-use project is evidence and was not modified — its master
still hashes `072f0e76…` after this pass).

Every finding below was observed during the real governed production of
`ba-phone-test-01-training-series-announcement` (Fresh Owner Use Test, PASS).
This pass corrects **only** those six findings. Governance is unchanged: Lesson
Production G1–G6 and Social Distribution G1–G4 exactly as before, and no
validation was weakened.

---

## F-1 — Checkpoint writes could look successful after failing validation

**Observed.** The `transcribe` and `analyse` checkpoint writes threw artifact
schema-validation errors; the runner's output filter hid the tracebacks and the
stages were wrongly reported complete. `lib/checkpoint`'s prerequisite
enforcement caught the gap at the next stage.

**Root cause.** Two layers: the operator filtered output (behavioural), and —
structurally — nothing at the shared boundary verified that a checkpoint
actually persisted and read back as intended.

**Contract violated.** The stage-persistence invariant: a stage must never be
reported persisted unless validation succeeded, the write succeeded, the file
exists, reads back, and matches the intended write.

**Correction** (`lib/checkpoint.py`): after the atomic rename,
`write_checkpoint` now **reads the file back and compares** `stage`, `status`
and `human_approved` against the intended write, raising
`PERSISTENCE VERIFICATION FAILED` on any mismatch or unreadable file. The fix
lives at the shared boundary, so no director has to remember an extra
verification step. Validation itself is untouched (still raises before any
write; a failed write leaves nothing on disk).

**Tests.** `test_f1_failed_validation_leaves_no_checkpoint_and_raises`,
`test_f1_successful_write_reads_back_and_matches`,
`test_f1_swallowed_persist_is_detected` (a monkeypatched rename that corrupts
the file is caught), `test_f1_prerequisite_enforcement_still_blocks`.

**Compatibility.** Additive guard on the success path; all 30 pre-existing
checkpoint tests pass unchanged.

---

## F-2 — No `transcript` asset type

**Observed.** The authoritative word-timestamped transcript had to be recorded
as `type: "subtitle"` with its real semantics in metadata.

**Correction** (`schemas/artifacts/asset_manifest.schema.json`): `"transcript"`
added to the asset `type` enum. Purely additive.

**Tests.** `test_f2_transcript_asset_type_validates`,
`test_f2_existing_types_still_validate`.

**Compatibility.** Enum widening only; nothing existing changes meaning.

---

## F-3 — VFR `r_frame_rate` recorded as the real frame rate

**Observed.** The phone capture's container reported `r_frame_rate: 120/1`
while `avg_frame_rate` was ~29.9; ingest recorded `fps: 120.0`.

**Correction** (`lib/source_media_review.py::_probe_video`): fps now prefers
`avg_frame_rate`, falling back to `r_frame_rate` when absent.

**Tests.** `test_f3_vfr_capture_reports_real_cadence` (120/1 vs 29910/1000 →
29.91), `test_f3_missing_avg_falls_back_to_r_frame_rate`.

**Compatibility.** For constant-frame-rate media the two fields agree, so
existing behaviour is unchanged; only the VFR case (which was wrong) changes.

---

## F-4 — `silence_cutter` mark mode wrote beside the owner's source

**Observed.** `BA_Phone_Test_01.silence.json` appeared in the owner's OneDrive
folder: mark mode defaulted its detail JSON to
`input_path.with_suffix(".silence.json")` — beside the source. Same defect
class as B6.

**Contract violated.** Source media is read-only input; analysis tools must not
create side files beside owner recordings.

**Correction** (`tools/video/silence_cutter.py`, v0.1.0 → 0.1.1): mark mode
writes the detail JSON **only when the caller supplies an explicit
`output_path`**. Without one it writes nothing anywhere and returns the full
detail **in-band** (`data.silences`, `data.speech`), with `output: None`. There
is no fallback to the source parent in any branch. The early "no silence" exit
now also carries `silences: []` so the in-band contract is uniform.

**Tests.** `test_f4_mark_without_output_path_touches_nothing_beside_source`
(directory listing, hash and mtime all unchanged; detail in-band) and
`test_f4_mark_with_explicit_workspace_path_writes_there_only` — both against a
fixture with genuine silence so the real mark path executes.

**Compatibility.** No in-repo caller relied on the default side file (verified
by search). Callers passing `output_path` are unchanged. The in-band `silences`
list is additive.

---

## F-5 — Final encoded master violated the true-peak contract

**Observed.** The mixer's loudnorm wav was **compliant** (−16.8 LUFS,
−1.5 dBTP) but came out at 192 kHz (loudnorm's internal rate, unpinned);
compose's audio encode, also unpinned, produced **96 kHz AAC at +2.2 dBTP** —
real clipping on the first G5 master. In-run remediation got the delivered
master to −1.2 dBTP, accepted by the owner **as a one-off waiver, not a
standard**.

**Correction — deterministic chain** (normalise → explicit 48 kHz resample →
controlled ceiling → pinned encode):

1. `tools/audio/audio_mixer.py` (v0.1.0 → 0.1.1): the shared loudnorm edge is
   now `loudnorm=I=<target>:LRA=11:TP=-1.5, aresample=48000,
   alimiter=limit=0.7943:level=disabled:attack=5:release=50` — output pinned to
   48 kHz with a **pure ceiling** at −2.0 dB (`level=disabled` so it can never
   auto-boost, the failure of the naive limiter observed in-run). The −0.5 dB
   ceiling margin is what lets the final AAC encode stay under −1.5 dBTP.
2. `tools/video/video_compose.py` (v0.2.1 → 0.2.2): the audio-replacement
   branch of `_compose` pins `-ar 48000`, eliminating the sample-rate
   escalation path entirely.

Not blanket attenuation: loudness still lands on the configured target (the
ceiling only trims peaks above −2.0 dB).

**Tests — measured on real encodes, including the FINAL AAC:**
`test_f5_mixer_output_is_48k_and_within_true_peak` (a +6 dB hot source →
48 kHz wav, TP ≤ −1.5) and `test_f5_final_encoded_master_meets_the_contract`
(hot source through mixer → compose → **final AAC is 48 kHz with TP ≤ −1.5**,
reproducing the exact failing chain).

**Compatibility.** The loudnorm-string tests pin prefix/suffix only and still
pass; all audio-mixer and QA audio tests pass. Outputs that previously came out
192/96 kHz now come out 48 kHz — the delivery contract everywhere else in the
pipeline.

---

## F-6 — `export_bundle` duplicated the master into delivery

**Observed.** G6 packaging copied the 78 MB master into
`delivery/export/video/output.mp4`, against the owner's OPS-4 decision
(pointers, never copies). Removed manually during the run.

**Correction** (`tools/publishers/export_bundle.py`, v0.1.0 → 0.1.1): new
`copy_media` input, **default `true` (legacy behaviour unchanged)**. With
`copy_media: false` the export writes `video/MASTER_POINTER.txt` — canonical
absolute path, SHA-256 and size — instead of copying; subtitles, chapters,
description and tags export exactly as before. Boiler Academy delivery passes
`copy_media: false`.

**Tests.** `test_f6_default_export_still_copies_for_legacy_users` and
`test_f6_pointer_only_export_never_duplicates_the_master` (no `.mp4` anywhere
under the export; pointer carries the matching SHA-256; metadata files still
produced).

**Compatibility.** Default preserved for every existing caller; the new
behaviour is opt-in.

---

## Validation

| Check | Result |
|---|---|
| Targeted F-1…F-6 regressions | **14 passed** (`tests/contracts/test_owner_use_corrections.py`) |
| Touched-contract sweep (tools + lib + QA audio/compose + operations + social + subtitle contracts) | **670 passed, 1 skipped** |
| Short owner-use regression (temp project) | **R1–R7 all pass**: project creation · checkpoint persistence/readback · workspace-routed analysis with in-band detail · source folder clean + hash unchanged · final encode 48 kHz, I −14.7 LUFS, TP −12.8 dBTP (fixture; the boundary case is covered by the targeted test) · pointer-only delivery with matching SHA · fresh-process resume with ACTION REQUIRED |
| `boiler-lesson` manifest | VALID — 13 stages, 6 gates |
| `boiler-social` manifest | VALID — 10 stages, 4 gates |
| Playbooks | valid; 5 UNRESOLVED markers intact |
| Full repository suite | **1691 passed, 12 skipped, 0 failed** (+14 = exactly the new regression file) |
| `git diff --check` | clean |
| Original owner-use project | untouched — master still `072f0e76…` |

## Files modified / created

```
MOD  lib/checkpoint.py                              F-1 persistence verification
MOD  lib/source_media_review.py                     F-3 avg_frame_rate preference
MOD  schemas/artifacts/asset_manifest.schema.json   F-2 transcript type (additive)
MOD  tools/video/silence_cutter.py                  F-4 no side file beside source (v0.1.1)
MOD  tools/audio/audio_mixer.py                     F-5a pinned 48kHz + ceiling (v0.1.1)
MOD  tools/video/video_compose.py                   F-5b -ar 48000 on audio replace (v0.2.2)
MOD  tools/publishers/export_bundle.py              F-6 copy_media option (v0.1.1)
NEW  tests/contracts/test_owner_use_corrections.py  14 regression tests
NEW  engineering/boiler-academy-owner-use-corrections/FINDINGS_AND_CORRECTIONS.md
```

Out of scope, untouched: B3 (screen-demo manifest), F1 (anime-ghibli playbook),
Technical Lesson Validation (PENDING), face tracking, Backlot endpoints,
external publishing, all gates.
