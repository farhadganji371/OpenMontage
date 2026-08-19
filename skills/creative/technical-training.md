# Technical Training Editing

## When To Use

Use this skill for **long-form instructional video built from an instructor's own
recorded footage**, where the viewer's goal is to learn a procedure well enough to
perform it — vocational training, diagnostics, repair, safety-critical work.

The Boiler Academy long-form lesson workflow (`pipeline_defs/boiler-lesson.yaml`)
requires this skill. Any pipeline whose output is a lesson rather than a piece of
content marketing should require it too.

---

## OVERRIDE: this skill supersedes `skills/creative/long-form.md`

`skills/creative/long-form.md` optimises for **retention on a public feed**. That is
a legitimate goal for a different job. It is the wrong goal here, and applying it to
a technical lesson actively damages the teaching.

For any production governed by this skill, the following guidance from
`long-form.md` is **explicitly overridden and MUST NOT be applied**:

| Overridden guidance | Why it is wrong here |
|---|---|
| Pattern interrupt every 45–90 seconds | A diagnostic sequence is one continuous act of reasoning. Interrupting it on a timer breaks the chain the learner is following. |
| Mandatory rapid-cut bursts every few minutes | Rapid cutting destroys spatial continuity. The learner loses track of which component is which. |
| Mandatory B-roll cadence (cut away every 30–60 s of talking head) | Cutting away from a live demonstration to satisfy a cadence hides the thing being taught. |
| Short-form retention scoring / hook-density metrics | Retention metrics reward novelty. Training rewards clarity and completeness. They are not the same signal. |
| Treating a visually static shot as a problem | A locked-off shot of a manometer while a reading settles is the most information-dense frame in the lesson. |
| Target "sweet spot" durations | Lesson length is set by the procedure, not by a platform's average-view-duration curve. |

**The governing principle: technical continuity beats edit density.**

Nothing in this skill forbids good pacing. It forbids *automatic* pacing — pacing
imposed by a rule about elapsed time rather than by the content of the procedure.

---

## Lesson structures

### F.L.A.M.E. (diagnostic and repair lessons)

The Boiler Academy diagnostic framework. Use it when the lesson follows a fault from
symptom to verified fix.

| Stage | Name | What this section of the lesson does |
|---|---|---|
| **F** | Fault identification | Establish the reported symptom and what is actually observed |
| **L** | Logical analysis | Reason from the symptom to a set of candidate causes |
| **A** | Assessment of components | Test and measure the candidates; eliminate or confirm |
| **M** | Methodical repair planning | Decide the fix, the parts, the sequence, the safety steps |
| **E** | Execution and testing | Perform the repair and verify it, including safety checks |

Map chapters onto F.L.A.M.E. stages **only where the footage genuinely supports it**.
A lesson that never reaches a repair has no M or E stage — record that honestly in
`scene_plan.metadata.boiler_academy.structure` rather than inventing content to fill
the letter.

### Non-F.L.A.M.E. chapter lessons

Many lessons are not diagnostic: component explainers, installation walk-throughs,
regulation and standards explainers, tool familiarisation, theory. These use plain
topic chapters. Structure them by the order the learner needs to understand things,
not by narrative tension.

Both structures use the same chapter contract. The only difference is whether each
chapter carries a `flame_stage`.

---

## Protected technical segments

A **protected segment** is a stretch of footage that automated logic must never
shorten, speed up, or cut into. Protection is a governed state, not a heuristic.

Mark a segment protected when it contains any of:

- a gas safety test (soundness/tightness test, let-by test, working pressure check)
- an electrical measurement (voltage, continuity, polarity, earth loop, insulation)
- a pressure or flow reading, including the settling time before the reading
- a combustion analysis or flue gas reading
- a component demonstration where the learner must see the whole action
- a continuous repair step where stopping mid-way would be unsafe or unclear
- a before/after verification pair (both halves protected together)
- any step the instructor states must be watched in full

**Settling time is part of the measurement.** The seconds where nothing visibly
happens while a gauge stabilises are the reason the measurement is valid. They are
not dead time.

Protected segments are recorded in
`scene_plan.metadata.boiler_academy.protected_segments` and are re-checked before any
trim is applied. The field contract lives in the pipeline's selection-director.

---

## Dead time

Dead time is footage that carries no teaching value. It is the **only** category
eligible for automatic cut *proposal* — and even then, proposal only.

Dead time is:

- camera setup, fumbling, repositioning between takes
- repeated takes of the same explanation (keep the best, propose the rest)
- long pre-roll before the instructor starts and post-roll after they finish
- the instructor leaving frame for an unrelated reason
- unintelligible audio with no recoverable content
- an acknowledged mistake followed by a restart

Dead time is **not**:

- a pause for thought before answering
- silence while a measurement settles or a component is observed
- slow, deliberate work on a fiddly physical task
- a stable shot with continuing narration
- a stable shot with no narration inside a protected segment

### Signal fusion

A dead-time candidate needs corroboration. Where the signals are technically
available, require **all three**:

1. **Audio** — silence or low activity (`silence_cutter` in detection mode)
2. **Visual** — low frame-to-frame change (`scene_detect`, `video_analyzer`)
3. **Transcript** — a gap with no meaningful speech (`transcriber` word timestamps)

If only one or two signals are available, the candidate is **lower confidence** and
must be flagged for human review rather than proposed alongside the corroborated
ones. Never infer the missing signals.

A candidate that overlaps a protected segment is **discarded**, not downgraded.

---

## No invented technical facts

This workflow must never generate:

- technical measurements or readings
- fault causes or diagnoses
- gas-safety conclusions or compliance statements
- wiring instructions or electrical procedures
- manufacturer specifications, tolerances, or part numbers
- component identification

Everything technical that appears on screen — a callout, a label, a chapter title, a
subtitle correction, a description — must already exist in the source. Where it is
uncertain, keep the instructor's original words and flag it. Flagging is always
correct; guessing never is.

### Provenance

Every technical on-screen element carries a `provenance` value:

| Form | Meaning |
|---|---|
| `transcript@MM:SS` | The instructor said it, at this timestamp |
| `instructor_note:<id>` | The instructor supplied it out of band, in writing |
| `source_document:<path>` | Taken verbatim from an owner-supplied document |
| `unverified` | **Blocks the enhancements gate.** Must be resolved or removed. |

An element with no provenance is not an element. Do not render it.

---

## Continuous demonstration rules

- Do not cut inside a demonstration to change angle unless a second synchronised
  angle genuinely exists. Never fake continuity.
- Do not speed-ramp a procedure the learner is meant to copy at real speed.
- If a demonstration is long and genuinely repetitive (for example twenty identical
  fixings), a speed-up is permissible **only** with an on-screen label stating the
  footage is accelerated, and only outside a protected segment.
- Zoom/punch-in to show detail is preferred over cutting. It preserves continuity.
- When the instructor's hands leave and re-enter frame during one continuous action,
  that is the action, not a cut point.

---

## Long-form pacing

- Chapter length follows the procedure. There is no target.
- A chapter card at each boundary is enough signposting; the learner does not need a
  visual reset inside a chapter.
- Callouts support recall — component names on first appearance, values as they are
  read, safety notes where they apply. Not decoration, and not on a cadence.
- Silence between steps is legitimate and often useful. Leave it.
- Prefer one clear caption over three competing on-screen elements.

---

## Human approval

Automated logic proposes; a human disposes. This skill requires that:

- source scope is approved before ingest work is trusted
- the lesson structure is approved before any editing
- **every cut is approved before it is applied** — no destructive trim without it
- every technical callout is approved for accuracy
- the finished lesson is approved before publication

A pipeline using this skill must expose those approvals as real checkpoints written
through `lib/checkpoint.py`. Never mark a gated stage `completed` without
`human_approved=True`, and never infer approval from a conversational aside.
