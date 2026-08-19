# Intake Director — Boiler Social Pipeline

Serves the **`intake`** stage (gate **G1**). Resolves the approved parent lesson,
proves its identity, and assembles the immutable parent contract.

## Why this is not one of the existing directors

No pipeline has an intake stage that verifies an *approved upstream deliverable*.
`clip-factory` starts from a raw long-form file and re-derives everything;
`boiler-lesson`'s ingest reviews raw camera media. Neither has the concept this
stage exists for: a finished, human-approved lesson that must be treated as
immutable and consumed rather than re-analysed.

---

## The immutable parent contract

The approved lesson is **read-only input**. This stage never modifies it, never
re-encodes it, and never writes beside it.

1. **Resolve** the approved final lesson from Workflow 1's `render_report` /
   `final_review`, or from an explicit path the user supplies.
2. **Compute its SHA-256** and record it. This is the anchor for every clip: a
   clip that cannot name the exact bytes it came from has no provenance.
3. **Store the parent identity** — lesson id, path, sha256, duration, resolution,
   fps — in `brief.metadata.boiler_social.parent`.
4. **Verify before every later use.** If the hash changes mid-batch, stop: the
   approved lesson was replaced and every downstream approval is void.

## Assembling the handoff (Workflow 1 stays frozen)

Workflow 1 documents a `handoff/workflow2_input.json` contract but **no code
writes it**. Do not add a writer to Workflow 1 and do not modify any Workflow 1
file. Instead:

1. If `handoff/workflow2_input.json` exists, use it.
2. Otherwise **construct** the equivalent object from Workflow 1's real artifacts.
3. Record the origin of every field. Three states, and they must not be blurred:

| State | Meaning |
|---|---|
| `from_workflow1_artifact` | Read directly out of a Workflow 1 artifact |
| `computed_at_intake` | Derived here (e.g. the parent SHA-256) |
| `absent` | Workflow 1 never produced it — **not** invented here |

Expected sources:

| Field | Typical state | Source |
|---|---|---|
| lesson path, id | `from_workflow1_artifact` | `render_report`, `project.json` |
| sha256 | `computed_at_intake` | hashed here |
| transcript + word timestamps | `from_workflow1_artifact` | `artifacts/transcripts/*_transcript.json` |
| subtitles | `from_workflow1_artifact` | generated `.srt` |
| chapters | often `absent` | `scene_plan.metadata.boiler_academy.chapters` |
| key moments | often `absent` | handoff contract |
| candidate hooks | often `absent` | handoff contract |
| protected segments | often `absent` | `scene_plan.metadata.boiler_academy.protected_segments` |
| branding | `from_workflow1_artifact` | playbook name |

## What `absent` costs — say it out loud

Missing optional data is not free, and this stage must state the consequence
rather than proceeding quietly:

- **No protected-segment list** → nothing can be auto-screened for protected
  overlap. Every candidate touching a measurement, test or continuous procedure
  must be reviewed **manually** at G2, and the batch is recorded as
  `protected_segment_screening: manual`.
- **No chapters** → candidate windows come from transcript sentence boundaries and
  `scene_detect` alone; teaching-unit boundaries are weaker.
- **No key moments / candidate hooks** → hooks must be found in the transcript
  from scratch, still under the extractive-only rule.

Never fabricate any of these to make the pipeline look better fed.

## The transcript is authoritative

If the approved lesson has a transcript, **it is the search surface**.

**Never re-transcribe an approved lesson.** A second transcription drifts from the
text the lesson was approved against — different word boundaries, different
punctuation, occasionally different words — and every hook provenance reference
would then point at a transcript nobody approved. `transcriber` must not appear in
this pipeline's tool list at all.

If no transcript exists, the lesson is not a valid Workflow 2 parent. Stop and say
so; do not generate one here.

## Sources that cannot support transcript-led extraction

A parent with **no audio stream**, or with audio containing no speech, cannot yield
transcript-led social clips. Classify it `insufficient_for_transcript_led_social`
with the reason, and stop.

Read `has_audio` from the Workflow 1 `source_media_review` where available, or
probe with `audio_probe`. **Do not call `transcriber` to find out** — it raises
from the PyAV demuxer on audio-less media instead of returning a failed result
(B11), and this pipeline has no reason to call it in the first place.

## Human Gate — G1

`human_approval_default: true`. The user approves:

- **which** approved lesson, identified by its SHA-256
- the platform targets and clip-count target carried from `idea`
- the recorded `absent` fields and the manual screening they imply

Write the checkpoint through `lib/checkpoint.py`. Do not mark it `completed`
without `human_approved=True`.
