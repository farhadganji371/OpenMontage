# Lesson Director — Boiler Lesson Pipeline

Serves the **`lesson_plan`** stage. Produces the `scene_plan` artifact.

## Why this is not one of the existing directors

`hybrid/script-director` and `hybrid/scene-director` plan a *script* — narration
beats to be performed, with duration derived from a word budget at ~150 wpm. Here
the speech already exists and its timing is measured, not planned. There is nothing
to write and nothing to estimate; the job is to find the teaching structure that is
already in the recording and name it. Using a script-planning director would invite
the agent to author narration this pipeline must never author.

## Prerequisites

| Layer | Resource | Purpose |
|-------|----------|---------|
| Schema | `schemas/artifacts/scene_plan.schema.json` | Artifact validation |
| Skill | `skills/creative/technical-training.md` | Structure and safety policy |
| Prior artifacts | `brief`, `source_media_review`, transcripts | Scope and measured speech |
| Tools | `scene_detect`, `audio_energy`, `frame_sampler` | Boundary evidence |

---

## What you are doing

Reading the transcript and the shot boundaries, and deciding where the lesson's
chapters actually are. Chapter boundaries come from **what the instructor is
teaching**, not from clip boundaries and not from a clock.

### Where a chapter boundary belongs

- the instructor explicitly moves on ("right, so now we'll look at…")
- the subject changes from one component/procedure to another
- a F.L.A.M.E. stage completes (symptom established → reasoning begins)
- a long procedure ends and verification begins

### Where it does not

- at a fixed interval
- at every `scene_detect` cut — a camera reposition inside one explanation is not a
  new chapter
- in the middle of a measurement, test, or continuous procedure

## Chapter contract

Chapters go in `scene_plan.metadata.boiler_academy.chapters`:

```jsonc
{
  "id": "ch1",
  "title": "Checking standing gas pressure",
  "flame_stage": "A",            // F | L | A | M | E, or null for topic chapters
  "source_file": "<path>",
  "start_seconds": 132.4,
  "end_seconds": 418.9,
  "summary": "…",                 // describes what happens; invents nothing
  "topic_labels": ["gas pressure", "manometer"],
  "provenance": "transcript@02:12"
}
```

Titles must be the instructor's own framing where possible. A chapter title is a
technical claim — "Replacing the diverter valve" asserts that is the component. If
the transcript does not identify it, title the chapter by what is observable
("Removing the component behind the pump") and flag it for the human at G2.

## Timing

Every `start_seconds`/`end_seconds` is **measured from the transcript and probe
data**. Do not estimate, do not round to convenient numbers, and never present an
estimate as a measurement. If a boundary is uncertain because speech overlaps,
record the uncertainty rather than picking a number.

There is no target lesson duration. Do not trim the structure to hit one.

## Protected content seeding

Carry `brief.metadata.boiler_academy.known_protected_content` forward, and add any
segment the transcript shows to be a measurement, test, safety check or continuous
procedure. Write them into
`scene_plan.metadata.boiler_academy.protected_segments` using the contract in the
selection-director. Seeding here means the analyse stage can never propose a cut
that overlaps one.

## Scenes

`scene_plan.scenes` still has to be schema-valid. For this pipeline a "scene" is a
chapter's footage span plus its chapter card:

- `type: "talking_head"` or `"broll"` for footage spans (whichever the shot is)
- `type: "text_card"` for chapter cards
- Do not use `generated` scene types. Nothing here is generated.

## Human Gate — G2

`human_approval_default: true`. The instructor approves:

- the chapter list, their order, titles and boundaries
- the F.L.A.M.E. mapping, including any stage the footage does not cover
- the seeded protected segments
- anything you flagged as an unverified technical claim

Nothing is edited before this gate. This is a planning artifact only.
