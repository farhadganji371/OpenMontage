# Candidate Director — Boiler Social Pipeline

Serves **`candidates`** (generation) and **`selection`** (gate **G2**).

## Why this is not `clip-factory/script-director`

Three incompatibilities, each load-bearing:

1. It **re-transcribes the source** (`required_tools: [transcriber]`). Workflow 2
   consumes the approved transcript; a second transcription drifts from the text
   the lesson was approved against.
2. It treats calm delivery as a defect — "selecting too many calm, same-energy
   clips" is listed as a failure mode. A careful explanation of a measurement is
   exactly what Boiler Academy should clip.
3. It has no vocabulary for protected segments, hook provenance or technical
   context.

---

# Stage: `candidates` — generation

Read-only. Produces a ranked list; selects nothing.

## Evidence per candidate window

| Signal | Source | Role |
|---|---|---|
| Sentence boundaries | approved transcript word timestamps | Clips never start or end mid-sentence |
| Teaching coherence | transcript | Does the window carry a complete idea? |
| Chapters | Workflow 1 `chapters`, when present | Natural self-contained units |
| Key moments | Workflow 1 `key_moments`, when present | Pre-identified measurement / fault_code / safety_check / demonstration / explanation |
| Candidate hooks | Workflow 1 `candidate_hooks`, when present | Already-vetted instructor wording |
| Scene boundaries | `scene_detect` | A window spanning many cuts is harder to reframe |
| Duration fit | 30–90 s from the brief | Trim only at sentence boundaries |
| Audio energy | `audio_energy` (`energy_profile`, `best_window`) | **Ranking evidence only — never a filter** |
| Protected-segment interaction | Workflow 1 `protected_segments`, when present | Determines admissibility |

**Calm is not a defect.** Never down-rank a candidate for low energy alone, and
never reject one for it. Record the energy contribution alongside the others and
let a human weigh it.

## Record per candidate

```jsonc
// script.metadata.boiler_social.candidates[]
{
  "candidate_id": "cand01",
  "source_start_seconds": 108.95, "source_end_seconds": 144.90,
  "duration_seconds": 35.95,
  "transcript_excerpt": "…verbatim from the approved transcript…",
  "reason_selected": "one complete teaching unit: names the framework, expands it, states its purpose",
  "scoring": { "teaching_coherence": 0.0, "sentence_boundaries": 0.0,
               "chapter_alignment": 0.0, "scene_stability": 0.0,
               "audio_energy": 0.0, "duration_fit": 0.0, "total": 0.0 },
  "hook_possibility": { "type": "extractive", "text": "…", "provenance": "transcript@01:48" },
  "protected_segment_interaction": "none" | "fully_contained" | "partial_overlap" | "inside",
  "self_containment": { "passed": true, "checks": { … } }
}
```

Scoring must be **transparent**: record each signal's contribution, never a bare
total. A reviewer has to be able to see why a clip ranked where it did.

## Self-containment test

All five must hold. Record each result, not just the verdict.

| Check | Reject when |
|---|---|
| `starts_after_required_context` | The window begins after context the explanation depends on |
| `ends_before_completion` | The explanation or its result is unfinished at the out point |
| `warning_separated_from_instruction` | A safety warning is split from the instruction it qualifies |
| `unresolved_reference` | A pronoun or reference resolves only via immediately preceding material |
| `misleading_in_isolation` | Isolated, the window supports a technical conclusion the lesson does not |

A failed check is a rejection with a stated reason, never a warning to skim past.

---

# Stage: `selection` — GATE G2

Produces the approved subset with hooks and titles. **This is the safety-critical
gate**: it is where a clip could misrepresent the teaching.

## Hook contract

| Type | Rule |
|---|---|
| **A — extractive** | Verbatim instructor wording. **Must be provably present in the authoritative transcript** — verify by string match against the transcript text, not by recall. Store `transcript@MM:SS`. Trim only at word boundaries, and never so the meaning inverts, strengthens or narrows. |
| **B — editorial title** | A truthful summary written for presentation. Shown as a title/label, **never in quotation marks, never attributed to the instructor**. Must make no technical claim absent from the clip. |
| **C — fabricated quote** | **PROHIBITED.** Includes paraphrase inside quote marks, fragments merged from separate places shown as one quote, "cleaned-up" wording attributed to the instructor, and any edit that strengthens certainty. |

Every clip carries `hook.type` and, for type A, `hook.provenance`. A hook with a
provenance that does not verify against the transcript **blocks this gate**.

## Protected-segment interaction

| Case | Policy |
|---|---|
| Window **fully contains** the segment | Allowed. The segment appears **at full length, unaltered** — no internal trim, no speed change, no cut inside it. |
| Window **partially overlaps** | **Rejected by default.** A half-shown measurement is the misleading case. Only a human at this gate may extend the window to contain the whole segment, or exclude it entirely. Record which. |
| Window is **entirely inside** the segment | Allowed only if the excerpt is self-contained and does not truncate a reading mid-settle. Always flagged here. |
| Speed change inside a protected segment | **Never.** |

When Workflow 1 supplied no protected-segment list, `intake` recorded
`protected_segment_screening: manual` — say so at this gate, and review every
candidate touching a measurement, test or continuous procedure by hand.

## Prohibited transformations — hard reject

1. Removing context that changes a diagnostic conclusion.
2. Separating a safety warning from the instruction it qualifies.
3. Splicing measurements into a misleading sequence.
4. Inventing values or specifications.
5. Turning a hedged statement into a definite one.
6. Fabricating or merging a quote.
7. Altering the instructor's stated technical conclusion.

## Gate G2

`human_approval_default: true`. The reviewer approves, per clip: the window, the
hook (text, type, provenance), the editorial title, and any protected-segment
decision. Report rejected candidates and the reason — the reviewer should see what
the policy caught, not only what survived.

No agent may approve its own candidates or read approval into a conversational
remark.
