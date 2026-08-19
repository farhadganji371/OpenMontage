# Boiler Academy Production Operations — implementation record

**Date:** 2026-08-20 · **Branch:** `boiler-academy-production-operations` @ base `f1f82db`
Nothing committed, nothing pushed. Both production pipelines untouched (verified: no
file under `pipeline_defs/boiler-{lesson,social}.yaml`, `skills/pipelines/boiler-{lesson,social}/`,
`lib/` or `backlot/` modified).

## What was built (7 new files + INDEX)

| File | Role |
|---|---|
| `scripts/boiler_academy.py` | Operator CLI: `new` / `status` / `social`. Starts, discovers, tracks, hands off. Never runs production, never approves, never touches sources. |
| `config/boiler-academy.yaml` | Operator defaults; five lesson-type labels over one pipeline; owner-controlled validation flags. |
| `skills/pipelines/boiler-academy-operations.md` | The agent's operator skill: resolve → resume from governed state → one allowed stage → review sheet → stop. |
| `docs/templates/gate-review-lesson.md` | G1–G6 review sheets (G3 shows protected/discarded before removals). |
| `docs/templates/gate-review-social.md` | G1–G4 review sheets (G3 shows tier, `tier1_available` + reason, frame evidence). |
| `docs/BOILER_ACADEMY_OPERATIONS.md` | Owner guide, permanent terminology, honest invocation (`python scripts/boiler_academy.py …`; alias optional). |
| `tests/contracts/test_boiler_academy_operations.py` | 43 contract tests. |
| `skills/INDEX.md` | Discoverability entry (modified). |

## Key mechanics

- **Delivery = verifiable pointers (OPS-4).** `build_delivery_record` records
  type, project/lesson id, canonical path (project-relative when inside, labelled
  absolute otherwise), SHA-256, size, media spec, approval status, timestamp,
  parent identity. `verify_delivery_record` re-hashes on every read →
  `valid` / `stale` / `missing`. `MANIFEST.md` regenerates from the records.
  **No media is ever copied**; no symlinks/hardlinks.
- **Social handoff.** Refuses unless the lesson's final gate is `completed` with
  `human_approved=True` (exit 3). Hashes the master; if a delivery record exists
  and is stale or mismatched, **stops** rather than accepting a different file.
  Builds `workflow2_input.json` from lesson artifacts with every field labelled
  `from_lesson_artifact` / `computed_at_intake` / `absent` (+ consequence);
  absent protected segments ⇒ `protected_segment_screening: manual`. Refuses a
  parent with no transcript ("never re-transcribes").
- **Approval safety.** AST-verified: the CLI contains no assignment, keyword
  argument, or literal dict write of `human_approved` (only the read in
  `gate_state`), and neither imports nor calls `write_checkpoint`. Backlot has no
  `do_POST` (asserted by test — OPS-1 held).
- **Resume.** The CLI holds zero state; `status` re-derives everything from
  `projects/` per run, proven across a fresh OS process. `awaiting_human`
  surfaces as **ACTION REQUIRED** with the board command.
- **Validation flags.** Config-only, `PENDING`; the CLI source contains no
  `VALIDATED` string (asserted); technical lessons print the banner at intake,
  and the templates repeat it on the affected gates.

## Dry runs (temp projects; fixtures used the governed `write_checkpoint` path and are labelled as fixtures, not real approvals)

| Run | Result |
|---|---|
| **A `new`** | `ba-condensate-blockage-diagnosis` created; `pipeline_type=boiler-lesson`; canonical layout + `approvals/` + `delivery/`; `intake.json` with source path+SHA; **zero media under the project**; source byte/mtime identical and its folder listing unchanged; banner shown for `technical`; one-line instruction printed. |
| **B `status`** | Table with TYPE/STAGE/LESSON/DELIVERY; `ACTION REQUIRED` on the `awaiting_human` project with the exact board command; validation footer always present; strictly read-only (mtime-proven in tests). |
| **C `social`** | Unapproved parent → STOP, exit 3, no project created. Approved parent → project created, master SHA recorded (`b734cf…`), transcript reused, six absent fields listed with consequences, screening=manual, parent byte-identical after. **Tamper test:** master replaced → `status` flips delivery to **stale**, `social` STOPs (exit 3) and names both hashes. |
| **D resume** | Fresh process rediscovers all projects and the awaiting gate. No secondary state. |
| **E Backlot** | `list_projects` finds both; board state renders the **13-stage** lesson rail and **10-stage** social rail from the manifests; renders surface; `awaiting_human` visible. **Zero Backlot changes needed.** |

## Test-side fixes during implementation (implementation unchanged)

My first approval-safety assertion was a substring match and flagged the CLI's
legitimate *reads* of `human_approved`; a regex attempt then flagged an f-string
that merely displays the value. Both were my test's imprecision, not CLI
defects — replaced with AST analysis that forbids assignments/kwargs/dict-writes
while permitting reads, and treats `write_checkpoint` the same way (its only
occurrence is the docstring explaining where approval *does* live).

## Validation

| Check | Result |
|---|---|
| Operations contract tests | **43 passed** |
| contracts + lib + backlot suites | **1190 passed, 8 skipped** |
| Full repository | **1677 passed, 12 skipped, 0 failed** (+43 over 1634) |
| Manifests | boiler-lesson 13/6 ✓ · boiler-social 10/4 ✓ · only pre-existing `screen-demo` fails (B3) |
| Playbooks | both Boiler Academy playbooks valid; only pre-existing `anime-ghibli` invalid (F1) |
| Skill refs | 0 missing across both pipelines + operations skill |
| `git diff --check` | clean |

## Open items

- **OPS-1 (accepted):** approvals stay on the chat/agent path; Backlot read-only.
- **OPS-3:** invocation stays `python scripts/boiler_academy.py …`; packaging a
  console script is a later decision; alias documented as optional.
- Delivery pointer for the **lesson** is currently written on first `social` run
  (when finality is proven and the master hashed). The operator skill also
  instructs the agent to write it at G6 — either path yields the same record.
- Validation flags remain PENDING until the deferred technical validations pass.
