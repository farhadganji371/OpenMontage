# Boiler Academy Production Operations

Day-to-day operating guide for the two Boiler Academy production systems.

| System | What it makes | Pipeline |
|---|---|---|
| **Boiler Academy Lesson Production** | A finished long-form lesson from your own recorded footage | `boiler-lesson` |
| **Boiler Academy Social Distribution** | 30–90s vertical clips from an approved lesson | `boiler-social` |

Two acceptance tests are still outstanding and are shown in every status output:

- **Technical Lesson Validation: PENDING**
- **Technical Social Validation: PENDING**

They do not block normal production. See
`engineering/boiler-academy-workflow1/TECHNICAL_DRY_RUN_1_PENDING.md` and
`engineering/boiler-academy-workflow2/TECHNICAL_SOCIAL_VALIDATION_PENDING.md`.

---

## The three commands

There is **no installed `boiler-academy` shell command.** Invoke the script
directly from the repository root:

```bash
python scripts/boiler_academy.py new
python scripts/boiler_academy.py status
python scripts/boiler_academy.py social <lesson-project-id>
python -m backlot open [<project-id>]
```

Optional convenience — a shell alias, entirely up to you:

```bash
alias boiler-academy='python /c/Users/farha/OpenMontage/scripts/boiler_academy.py'
```

## A normal lesson, start to finish

**1. Start it.**

```bash
python scripts/boiler_academy.py new \
  --title "Condensate Blockage Diagnosis" \
  --type technical \
  --source "D:/footage/lesson-a.mp4" \
  --source "D:/footage/lesson-b.mp4"
```

Omit any flag and you are asked for it. Only three things are required: title,
source footage, lesson type. Everything measurable — duration, resolution,
audio, quality risks, chapters — is left to the pipeline, which measures rather
than guesses.

Lesson types are **operator labels over one pipeline**, not five pipelines:
`technical`, `general-training`, `talking-head`, `platform-update`, `mixed`.

It prints a summary and one instruction. That instruction is the whole prompt:

```
Run Boiler Academy Lesson Production for project ba-condensate-blockage-diagnosis.
```

**2. Give that line to the production agent.** It reads the project, resumes
from wherever the project actually is, runs the next allowed stage, and stops at
each gate.

**3. Review.** `python -m backlot open <project-id>` shows the live board —
stages, gates, assets, renders, history. Each gate also writes a readable sheet
to `<project>/approvals/G<n>-<stage>.md`.

**4. Approve in the conversation.** Approvals are recorded only by the agent,
through the governed checkpoint path. The CLI cannot approve, and the board is
read-only by design.

**5. Delivery.** After the final gate, `delivery/lesson-master.json` records a
**pointer** to the master — canonical path, SHA-256, size, spec, approval status
— and `delivery/MANIFEST.md` reports it as VALID / STALE / MISSING every time it
is read. **The media is never copied.**

## Making social clips

```bash
python scripts/boiler_academy.py social ba-condensate-blockage-diagnosis
```

This refuses to run unless the lesson's final gate is approved. It then hashes
the approved master, builds the parent contract from the lesson's own artifacts,
creates the social project, and prints:

```
Run Boiler Academy Social Distribution for project ba-condensate-blockage-diagnosis-social.
```

Fields the lesson never produced (chapters, key moments, candidate hooks,
protected segments) are recorded as **absent** with their consequence — never
invented. Absent protected segments set screening to **manual**, meaning every
candidate touching a measurement is reviewed by hand.

The approved lesson is never modified, and it is never re-transcribed.

## Seeing what needs you

```bash
python scripts/boiler_academy.py status
```

```
PROJECT                  TITLE                 TYPE    STAGE   LESSON       DELIVERY  UPDATED           ACTION
ba-overnight-gate-test   Overnight Gate Test   lesson  idea    in progress  none      2026-08-20 00:17  ACTION REQUIRED
ba-condensate-blockage…  Condensate Blockage…  lesson  complete final       valid     2026-08-20 00:15

1 project(s) awaiting your decision:
  - ba-overnight-gate-test  (idea)    python -m backlot open ba-overnight-gate-test

Technical Lesson Validation: PENDING  ·  Technical Social Validation: PENDING
```

`status <project-id>` gives the detail view: stages, gates, delivery validity,
the related social project.

`status` is strictly read-only. It keeps no database — everything is re-derived
from `projects/` on every run, the same disk state Backlot reads.

## If something stops

Nothing is lost, and nothing restarts from scratch.

| What happened | What to do |
|---|---|
| Terminal or computer closed | `status`, then give the agent the same instruction. It resumes from the next stage. |
| Agent session ended mid-stage | The stage's checkpoint is `in_progress`; the agent resumes from `partial_progress` rather than redoing finished work. |
| Stopped at a gate overnight | The checkpoint stays `awaiting_human`. `status` shows ACTION REQUIRED. The agent re-presents that gate. |
| You rejected a gate | The agent revises and re-presents. The superseded checkpoint is archived in `history/`. |
| A render failed | Re-run the same instruction; the agent picks up from the failed stage. |
| A source file moved | `status` still works; the agent stops and names the missing file. |
| The master changed after delivery | `status` shows the deliverable **stale**, and `social` refuses to run. Re-verify the lesson first. |

## What each part does

| Part | Role |
|---|---|
| `scripts/boiler_academy.py` | Starts projects, tracks state, prepares handoffs. **Never runs production, never approves, never touches sources.** |
| The production agent | Executes stages by reading the pipeline directors. Records approvals after you give them. |
| Backlot | Read-only live board. Visibility, not mutation. |
| `lib/checkpoint.py` | The gate enforcement. A gated stage cannot be completed without recorded approval. |
| You | Every decision at every gate. |

## Where things live

```
projects/ba-<lesson-id>/
  project.json          identity and pipeline
  artifacts/            intake.json, transcripts, plans, edit decisions
  assets/               working media
  renders/              the masters (canonical media lives here)
  approvals/            G1..G6 review sheets
  delivery/             MANIFEST.md + pointer records (never copies)
  checkpoint_*.json     governed state
  history/              superseded checkpoints
projects/ba-<lesson-id>-social/    same shape, boiler-social pipeline
```

## Safety

- The CLI cannot set `human_approved`, cannot write checkpoints, holds no
  credentials and has no network path.
- Source footage is referenced by absolute path with a recorded hash. It is
  never copied, modified, or written beside.
- The approved master is hashed and re-verified; if it changes, social work
  stops rather than silently accepting a different file.
- Nothing is posted to YouTube, Instagram, TikTok or anywhere else. Both systems
  produce publish-ready files; posting is a separate human action.
