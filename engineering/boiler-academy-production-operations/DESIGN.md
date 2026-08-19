# Boiler Academy Production Operations — Discovery and Operator Design

**Status:** DISCOVERY AND DESIGN ONLY. Nothing implemented, nothing committed, nothing pushed.
**Branch:** `boiler-academy-production-operations`, created from the accepted Social
Distribution HEAD `f1f82db9b8e4efab8c836d64e7885d0759a2f580`, so both completed
systems are in ancestry.

Both production systems are frozen dependencies:

| System | Branch | HEAD |
|---|---|---|
| Boiler Academy Lesson Production | `boiler-academy-workflow1` | `35ddcb6` |
| Boiler Academy Social Distribution | `boiler-academy-social-distribution` | `f1f82db` |

---

## 1. Existing production entrypoints

**There is no `run` CLI, and that is deliberate.** `setup.py` declares no
`console_scripts`; the only `__main__.py` in the repository belongs to Backlot.
Production is **agent-driven by design**: `CLAUDE.md` refuses to act until
`AGENT_GUIDE.md` is read, and Rule Zero states "Every video production request
MUST go through the pipeline system", executed stage by stage by an agent that
reads each stage's director skill before doing that stage's work.

What *does* exist as an entrypoint:

| Entrypoint | What it is |
|---|---|
| `python -c "from lib.checkpoint import init_project; init_project(...)"` | The documented workspace initialiser (AGENT_GUIDE, "at pipeline initialization") |
| `python -m backlot open [<project-id>]` | **Backlot** — local web board. Library view or one project's live board |
| `python -m backlot serve --port 4750` | Board server in the foreground |
| `make demo` / `./render-demo.sh` | Zero-key demo renders only |
| `make test`, `make test-contracts`, `make preflight`, `make setup` | Development targets |
| `scripts/scaffold_atelier_project.py` | Precedent for a scaffolder script |
| `PROMPT_GALLERY.md` | Tested prompts — prose, not presets |

**No pipeline aliases or presets exist.** `lib/pipeline_loader.py` resolves a
manifest by exact name; there is no alias table.

### Backlot is the significant find

A local web dashboard that already exists and already fits:

- `list_projects()` discovers **every project directory on disk** — no database,
  no registration.
- `summarize_project()` returns `title`, `pipeline_type`, `active_stage`,
  **`awaiting_human`**, `stage_states`, `completed_count`, `render_count`,
  `poster`, `live`, `last_activity`.
- The stage rail is built from `project.json` + `pipeline_defs/<type>.yaml`, so it
  renders `boiler-lesson`'s 13 stages and `boiler-social`'s 10 stages **with no
  Backlot change at all**.
- Gate state, versions and history come from `checkpoint_<stage>.json` + `history/`.
- A `watchfiles` watcher on `projects/` pushes SSE updates; the board is live.
- Renders surface from `renders/*.mp4`; a completed run can be replayed.

**Its one hard limit: it is read-only.** `backlot/server.py` contains **zero**
`do_POST` handlers. The board *shows* a gate awaiting approval; it cannot record
the approval.

## 2. Current project/run lifecycle

```
init_project(id, title=…, pipeline_type=…, style_playbook=…)
   creates projects/<id>/{artifacts, assets/{images,video,audio,music}, renders}
   writes project.json  ← the marker Backlot reads
        ↓
agent reads pipeline_defs/<type>.yaml, then per stage:
   read skills/pipelines/<type>/<stage>-director.md
   do the work, write artifacts under projects/<id>/
   write_checkpoint(status="in_progress" → "completed" | "awaiting_human")
        ↓
get_next_stage() decides what runs next
        ↓
renders land in projects/<id>/renders/
```

Enforcement is real, not advisory: `write_checkpoint` raises
`CheckpointValidationError: GATE VIOLATION` for a gated stage without
`human_approved=True`, and `PREREQUISITE VIOLATION` when stages are skipped —
both verified behaviourally during Lesson Production and Social Distribution
setup.

## 3. Current checkpoint / resume behaviour

**Approval today** (`skills/meta/checkpoint-protocol.md`): the agent writes
`awaiting_human`, presents a summary, and **ends its turn**. "Present and
continue" is explicitly a gate violation. On the human's reply it re-writes the
checkpoint `completed` with `human_approved=True`. Approval is per-gate; a broad
"go ahead" never covers a later gate unless recorded as a `decision_log` entry
with `category: "approval_policy"`.

**Resume is already strong.** At the start of *any* run the agent calls
`get_next_stage()`; if a checkpoint is `in_progress` it resumes mid-stage using
`metadata.partial_progress` (including completion markers such as
`completed_scene_ids`) rather than redoing finished sub-tasks. An
`awaiting_human` checkpoint is re-presented rather than re-run. Superseded
checkpoints archive to `history/` automatically.

This means **the durable state layer needed for a comfortable operator experience
already exists**. The gap is presentation and entry, not persistence.

## 4. Gaps preventing comfortable owner use

| # | Gap | Consequence today |
|---|---|---|
| **O1** | **No intake step.** No structured way to say "new lesson, these files, this title". | The owner composes a long prompt every time and risks omitting something the pipeline needs. |
| **O2** | **Approval happens only in chat prose.** Backlot shows the gate but cannot take the decision. | The owner reads gate summaries in a chat transcript rather than on a review surface, and must be in a Claude Code session to approve. |
| **O3** | **No lesson → social handoff action.** Workflow 1's handoff file is documented but never written; Workflow 2's intake reconstructs it. | Starting social work means re-explaining which lesson, where it is, and which transcript is authoritative. |
| **O4** | **No cross-project "what needs me" view.** `list_projects` exposes `awaiting_human` per project, but nothing aggregates it. | The owner cannot see at a glance which lesson is blocked on them. |
| **O5** | **No project-id / naming convention for Boiler Academy.** | Ad-hoc ids drift; the two systems can't reliably find each other's projects. |
| **O6** | **Technical-validation status is invisible at runtime.** It lives only in engineering records. | Nothing reminds the owner mid-run that technical behaviour is unproven. |
| **O7** | **No memorable start command.** | Every production begins with prompt archaeology. |

Notably **not** gaps: persistence, resume, gate enforcement, live visibility,
render surfacing, history/audit. Those are done.

## 5. Proposed owner journey

```
1  boiler-academy new                → intake questions, workspace created, board opens
2  paste the printed handoff line into Claude Code
3  Lesson Production runs; stops at G1
4  review on the Backlot board; approve in chat
5  … G2 … G3 … G4 … G5 … G6 (same rhythm)
6  delivery/ contains the master, subtitles, transcript, metadata, QA record
7  boiler-academy social <lesson-id>  → verifies the master, prints the social handoff line
8  Social Distribution runs; stops at G1 … G2 … G3 … G4
9  delivery/social/ contains the 1080×1920 master + per-platform metadata
```

Steps 1 and 7 are new. Everything else already works; the operator layer only
removes the prompt archaeology and gives the review a proper surface.

## 6. Lesson intake fields

Minimum set, with derivation, so the owner is asked as little as possible:

| Field | Required | Source |
|---|---|---|
| Lesson title | **yes** | asked |
| Lesson id | no | **derived** — kebab-case of title, per AGENT_GUIDE's naming convention, collision-suffixed |
| Source footage path(s) | **yes** | asked (multi-select; paths kept as read-only references) |
| Lesson type | **yes** | asked (one of five labels, §7) |
| Instructor | no | **defaults** to the configured Boiler Academy instructor |
| Manufacturer / topic | no | asked, free text; feeds titles and the glossary |
| Intended audience | no | **defaults** to "gas engineers, plumbers, apprentices" from the existing brand copy |
| F.L.A.M.E. structure | no | **derived** from lesson type; confirmed at G2 against the transcript |
| Known technical facts / callout notes | no | asked — free text, becomes `brief.metadata.boiler_academy.instructor_notes`, the provenance source for G4 callouts |
| Source order | no | **derived** from file mtime; owner can reorder |
| Desired outputs | no | defaults: lesson master; social opt-in later at step 7 |
| Notes | no | asked |

**Derivable, so never asked:** duration, resolution, fps, codec, audio presence,
quality risks, chapter boundaries, protected-segment candidates — all produced by
`ingest`/`transcribe`/`analyse`. Asking for them would invite guesses where the
pipeline has measurements.

## 7. Lesson types — labels, not pipelines

**One pipeline, five operator labels.** `boiler-lesson` already handles all of
them through metadata; creating five pipelines would multiply the surface for no
behavioural gain.

| Label | `lesson_type` | Effect |
|---|---|---|
| A Technical lesson | `diagnostic` / `repair` | F.L.A.M.E. structure offered; protected-segment prompts at G2; **Technical Lesson Validation banner shown** |
| B General training lesson | `component` / `installation` | Topic chapters; technical callouts still provenance-gated |
| C Talking-head / explanation | `theory` | Topic chapters; no demonstration expectations |
| D Platform / welcome / update | `regulation` / announcement | Topic chapters; callouts usually none |
| E Mixed lesson | operator picks per source | Per-clip treatment recorded at G1 |

## 8. Lesson Production checkpoint presentation

Each gate gets a rendered **review sheet** (markdown written to
`approvals/G<n>-<stage>.md`, and the same content presented in chat). The owner
should never need to read checkpoint JSON except when troubleshooting.

| Gate | Stage | The sheet shows | Actions |
|---|---|---|---|
| **G1** | `idea` + `intake` scope | Each file: name, duration, resolution, fps, **audio present y/n**, quality risks (verbatim, including low-resolution), what is excluded and why, locked `render_runtime` | APPROVE / REJECT / MODIFY (add or drop files) |
| **G2** | `lesson_plan` | Chapter list with measured start/end and titles; F.L.A.M.E. mapping incl. **stages the footage does not cover, marked absent**; transcript summary; seeded protected segments; **flagged unverified technical claims** | APPROVE / REJECT / EDIT chapters |
| **G3** | `footage_selection` | Per proposal: window, duration, classification (corroborated / low-confidence / insufficient), the three signals, **transcript before and after the cut**, reasoning. Totals: source duration, proposed removal, resulting duration. **Discarded proposals and what protection saved them from.** | ACCEPT / REJECT / SHORTEN per proposal |
| **G4** | `enhancements` | Per callout: text, kind, **provenance with the source quote**, placement over a sampled frame from its own time window. `unverified` provenance blocks the gate. | APPROVE / REJECT per callout |
| **G5** | `qa` | Final preview (board render card), ffprobe spec, loudness/true-peak, caption legibility findings, **protected-segment length check**, chapter match | APPROVE / SEND BACK |
| **G6** | `publish` | Final file path, SHA-256, duration/resolution/fps, chapter markers, description/tags | MARK FINAL / HOLD |

**G3 is the one to get right.** It is the only gate where an approval removes
footage. Its sheet leads with what is *protected* and what was *discarded*,
before what is proposed for removal.

## 9. Social Distribution checkpoint presentation

| Gate | Stage | The sheet shows | Actions |
|---|---|---|---|
| **G1** | `intake` | Parent lesson title, path, **SHA-256**, duration; which handoff fields are `from_workflow1_artifact` / `computed_at_intake` / **`absent`**, and that absent protected segments mean **manual screening**; platform targets; clip-count target | APPROVE / REJECT |
| **G2** | `selection` | Per candidate: window, duration, **verbatim transcript excerpt**, self-containment result per check, hook (type A verbatim + `transcript@MM:SS`, or type B title shown as a title), protected-segment interaction, ranking evidence per signal. **Rejected candidates with reasons.** | APPROVE / REJECT / EDIT hook per clip |
| **G3** | `framing` | Sampled frames from the clip's own window (start/middle/end) with the proposed crop drawn, or the padding treatment; tier used; **`tier1_available` true/false with the reason**; the `guaranteed_visible` list | APPROVE / CHANGE TIER / REJECT |
| **G4** | `publish` | Final 1080×1920 file, SHA-256, duration, loudness, caption placement, per-platform titles/descriptions/CTA, **explicit "no external posting will occur"** | MARK READY / HOLD |

## 10. Project and output structure

**Use the existing convention, add one folder.** `init_project()` already creates
`artifacts/`, `assets/{images,video,audio,music}/`, `renders/` and `project.json`,
and Backlot reads exactly that. Renaming or nesting under `projects/boiler-academy/`
would break `list_projects()` and the board for no benefit.

```
projects/
  ba-<lesson-id>/                 ← Lesson Production (prefix makes it findable)
    project.json                  existing marker
    artifacts/                    existing — source_media_review, transcripts, scene_plan, edit_decisions…
    assets/                       existing — working media
    renders/                      existing — masters
    checkpoint_<stage>.json       existing
    history/                      existing — superseded checkpoints
    events.jsonl                  existing — live board feed
    approvals/                    NEW — G1..G6 review sheets, one file per gate
    delivery/                     NEW — the answer to "which file do I use?"
      lesson-master.mp4           (or a link/pointer to renders/…)
      lesson.srt
      transcript.json
      lesson-metadata.json        title, chapters, duration, SHA-256
      qa-report.md
      MANIFEST.md                 plain-English index of the above

  ba-<lesson-id>-social/          ← Social Distribution, one per batch
    …same skeleton…
    delivery/
      clip01-1080x1920.mp4
      clip01-platform-metadata.json
      clips-index.md
```

**Source recordings are never copied.** `source_media_review` already records
absolute paths, SHA-256, size and mtime; B6 guarantees nothing is written beside
them. `delivery/` holds only produced files plus references.

## 11. Social handoff mechanism

Achievable **with no change to Lesson Production**. Workflow 2's intake-director
already specifies constructing the parent contract from Workflow 1's artifacts and
labelling every field's origin.

`boiler-academy social <lesson-id>` would:

1. Read `projects/ba-<lesson-id>/` — confirm G6 is `completed` with
   `human_approved=True`; refuse otherwise.
2. Resolve the approved master from `render_report` / `delivery/`.
3. **Compute its SHA-256** and write `handoff/workflow2_input.json` into the
   **new social project**, never into the lesson project.
4. Copy *references* (not files) to the authoritative transcript, subtitles,
   chapters, key moments and protected segments where present; mark absent blocks
   `absent` with their consequence.
5. `init_project("ba-<lesson-id>-social", pipeline_type="boiler-social", …)`.
6. Print the one-line handoff for Claude Code and open the board.

The master is opened read-only and hashed; it is never modified.

## 12–14. Operating mode: **existing Backlot + a thin operator CLI**

### Comparison

| Criterion | A. CLI wizard (full) | B. New local web UI | **C. Backlot + thin CLI (recommended)** |
|---|---|---|---|
| Implementation effort | Medium — but a *full* wizard implies driving stages, which means reimplementing director logic | **High** — a second server, plus auth/state/preview | **Low** — Backlot exists; the CLI is intake + status + handoff only |
| Reliability | Risky: duplicates orchestration the markdown directors own | Risky: two sources of truth for run state | High: one source of truth (disk), one orchestrator (the agent) |
| Checkpoint visibility | Poor — text only | Good, if built | **Already good** — live stage rail, gate states, history, replay |
| Preview capability | None | Would need building | **Already there** — filmstrip, render cards, replay |
| File selection | Good | Good | Good (CLI prompt) |
| Resume | Would need reimplementing | Would need reimplementing | **Already there** — `get_next_stage` + `partial_progress` |
| Owner usability | Medium | High | High — one command in, board to review, chat to approve |
| Maintenance | High | **Highest** | **Lowest** |

### Recommendation

**Option C.** Keep Backlot as the review surface, add a small operator CLI for the
three things that genuinely do not exist — **intake, status, social handoff** — and
leave orchestration with the agent.

### Is a new CLI actually necessary?

**A small one, yes; a full wizard, no.** The distinction matters:

- A full CLI wizard would have to *execute stages*. The stages' logic lives in
  markdown director skills that are read and applied by an agent. Reimplementing
  them in Python would duplicate the pipelines — the one thing this layer must
  never do.
- The three real gaps (O1, O3, O7) are deterministic, side-effect-light and
  perfectly suited to a script: ask questions, create a workspace, verify a hash,
  print a handoff line.

So: the CLI **starts and tracks**; the agent **runs**; Backlot **shows**; the
owner **decides**.

### Claude Code's role after this

Claude Code remains the **orchestrator**, because the pipelines are
instruction-driven — that is the repository's architecture, not an accident. What
changes is that the owner no longer composes the prompt: `boiler-academy new`
prints a single line to paste, e.g.

```
Run Boiler Academy Lesson Production for project ba-condensate-blockage.
```

Everything else the agent needs is already on disk in `project.json` and the brief.
Claude Code also remains the right tool for troubleshooting, defect work and the
deferred technical validations.

### Optional later: approve from the board

Backlot has no POST route. Adding one narrow endpoint — "record approval for
project/stage" calling `write_checkpoint(..., human_approved=True)` — would let
the owner approve where they review. **Deliberately out of the minimal scope**: it
touches shared Backlot source, needs its own safety review (a stray request must
never approve a gate), and the chat approval path already works. Recorded as a
follow-up, not a recommendation for now.

## 15. Existing components reused

`lib/checkpoint.py` (`init_project`, `write_checkpoint`, `read_checkpoint`,
`get_next_stage`, `get_completed_stages`, gate + prerequisite enforcement, history
archiving); `lib/pipeline_loader.py`; `lib/paths.PROJECTS_DIR`; `lib/events.py`;
**all of Backlot** (`list_projects`, `summarize_project`, `load_board_state`, the
SSE watcher, replay); `skills/meta/checkpoint-protocol.md`; both pipelines and all
their directors; `lib/source_media_review.py`; `export_bundle`. AGENT_GUIDE's
kebab-case project naming and workspace contract.

## 16. Minimal implementation

Four small pieces:

1. **`tools/../scripts/boiler_academy.py`** — one script, three subcommands:
   - `new` — intake questions → `init_project` → write `brief` seed with
     `metadata.boiler_academy` → create `approvals/` and `delivery/` → open the
     board → print the handoff line.
   - `status` — aggregate `list_projects()` for `ba-*` projects into one table:
     lesson, stage, **awaiting you y/n**, last activity, master ready y/n, social
     status, output path. Closes O4 with no database.
   - `social <lesson-id>` — the §11 handoff.
2. **`skills/pipelines/boiler-academy-operations.md`** — the operator skill the
   agent reads: how to find the seeded brief, how to render each gate's review
   sheet into `approvals/`, the Boiler Academy naming convention, and the
   technical-validation banner rules.
3. **`config/boiler-academy.yaml`** — defaults so intake stays short: instructor,
   audience, playbooks, platform targets, project prefix, delivery layout.
4. **Two review-sheet templates** — one for Lesson Production gates, one for
   Social Distribution gates.

No new orchestration framework, no database, no second server, no new artifact
schema, no changes to either pipeline.

## 17. Files created / modified

```
NEW  scripts/boiler_academy.py                          intake / status / social handoff
NEW  config/boiler-academy.yaml                         operator defaults
NEW  skills/pipelines/boiler-academy-operations.md      operator skill for the agent
NEW  docs/templates/gate-review-lesson.md               review sheet template
NEW  docs/templates/gate-review-social.md               review sheet template
NEW  tests/contracts/test_boiler_academy_operations.py  contract tests
NEW  engineering/boiler-academy-production-operations/* records
MOD  skills/INDEX.md                                    discoverability, as both prior phases did
```

**Nothing under `pipeline_defs/boiler-lesson.yaml`, `pipeline_defs/boiler-social.yaml`,
`skills/pipelines/boiler-lesson/`, `skills/pipelines/boiler-social/`, `lib/` or
`backlot/` changes.**

## 18. Must any production pipeline change?

**No.** Verified against the requirement list:

- Gates G1–G6 and G1–G4 stay exactly as declared; the operator layer only renders
  them for review.
- The social handoff is constructible from artifacts — Workflow 2's intake-director
  already specifies that path, and Workflow 1 stays frozen.
- `approvals/` and `delivery/` are additive folders inside an existing project
  layout; Backlot ignores unknown folders and degrades gracefully.

## 19. Security and read-only considerations

- **Source recordings are read-only.** Opened for hashing and probing only; never
  copied into the project, never written beside (B6 holds).
- **The approved master is immutable.** Social intake hashes and verifies it; a
  hash mismatch voids downstream approvals.
- **No gate auto-approval.** The CLI never writes `human_approved=True`. Only the
  agent does, only after the owner's reply. Enforcement stays in
  `lib/checkpoint.py`.
- **No external posting.** Neither system holds credentials; `publish` packages
  files only.
- **No secrets in the operator config** — defaults and paths only.
- **Local only.** Backlot binds a local port; the CLI writes only under
  `projects/`.
- If a board approval endpoint is ever added, it needs its own threat review
  (CSRF, local-only binding, explicit project+stage+version match).

## 20. Technical-validation status presentation

Both statuses stay visible without blocking non-technical work:

- `config/boiler-academy.yaml` carries
  `technical_lesson_validation: PENDING` and `technical_social_validation: PENDING`.
- `boiler-academy status` prints a standing footer:
  `Technical Lesson Validation: PENDING · Technical Social Validation: PENDING`.
- When lesson type is **A Technical lesson**, intake shows a one-line banner:
  *"Technical Lesson Validation is PENDING — protected-segment and callout
  behaviour has not yet been validated on real technical footage. Review G3 and G4
  carefully."*
- The G3/G4 and social G2/G3 review sheets repeat the banner in their header.
- Flipping either to `VALIDATED` is a config change made **after** the
  corresponding deferred validation passes — never inferred.

## 21. Implementation sequence

1. `config/boiler-academy.yaml` — defaults and validation flags (text only).
2. `skills/pipelines/boiler-academy-operations.md` — the operator skill.
3. Review-sheet templates for both systems.
4. `scripts/boiler_academy.py status` first — read-only, zero risk, immediately
   useful, and it proves the project-discovery assumptions.
5. `scripts/boiler_academy.py new` — intake and workspace creation.
6. `scripts/boiler_academy.py social` — handoff, including the G6-approval check
   and parent hashing.
7. Contract tests: no auto-approval, source files untouched, handoff refuses an
   unapproved lesson, `status` never mutates, naming convention, validation-flag
   surfacing.
8. Dry run on the existing `boiler-academy-dryrun-00` project (read-only).
9. Engineering records.

Steps 1–3 are pure text and reviewable without running anything.

## 22. Blockers and unresolved decisions

| # | Item | Impact | Proposed resolution |
|---|---|---|---|
| **OPS-1** | Approval still happens in chat, not on the board | The owner must be in a Claude Code session to approve | Accept for now — it works and keeps enforcement in one place. Board-approval endpoint recorded as a later, separately-reviewed change. |
| **OPS-2** | Project-id prefix (`ba-`) is a new convention | Existing `boiler-academy-dryrun-00` does not match | Prefix is for *new* projects; `status` matches on `pipeline_type` as well as prefix, so existing projects still appear. |
| **OPS-3** | Where the CLI lives — `scripts/` vs a console entry point | `setup.py` has no `console_scripts`; adding one changes packaging | Start in `scripts/`, invoked as `python scripts/boiler_academy.py …`; add a shell alias for the memorable form. Packaging is a later decision. |
| **OPS-4** | `delivery/` duplication vs pointer files | Copying a 40-minute master doubles disk | Prefer a small `MANIFEST.md` + relative pointers; copy only if the owner wants a self-contained folder. **Owner decision.** |
| **OPS-5** | Backlot shows `awaiting_human` per project but has no cross-project alert | Mitigated by `status`, but only when run | Acceptable; a watch mode could come later. |
| **OPS-6** | Both technical validations remain PENDING | Operator layer cannot validate technical behaviour either | Surfaced, not hidden (§20). |

## 23. Ready to implement

**READY TO IMPLEMENT** — subject to one owner decision (**OPS-4**: pointers vs
copies in `delivery/`) and acknowledgement of **OPS-1** (approvals stay in chat for
now).

Neither blocks starting: steps 1–3 are text-only, and `status` (step 4) is
read-only.

## 24. Safe to stop

**YES.** Design only. No implementation, no commits, no pushes. Both production
branches and `main` are untouched; the upstream PR is unaffected.
