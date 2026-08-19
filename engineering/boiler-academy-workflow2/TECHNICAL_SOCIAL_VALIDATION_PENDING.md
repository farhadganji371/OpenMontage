# Technical Social Validation — DEFERRED (future acceptance test, not a blocker)

**Status:** Workflow 2 setup is **COMPLETE**. The behaviours below are
**implemented and contract-validated but not behaviourally validated on real
technical footage**, because no approved technical lesson exists yet.

This mirrors `engineering/boiler-academy-workflow1/TECHNICAL_DRY_RUN_1_PENDING.md`
and depends on it: Technical Dry Run 1 must run first, because Workflow 2's input
is an *approved* technical lesson with protected segments.

---

## The distinction this record preserves

| | Status |
|---|---|
| **Implementation** — pipeline, gates, hook contract, reframe tiers, output contract, tests | **COMPLETE** |
| **Non-technical behavioural validation** — parent immutability, transcript reuse, candidate generation, extractive hooks, vertical conversion, captions, audio, FFmpeg routing, source integrity | **VALIDATED** (Validations A–D + social dry run, all on real owned footage) |
| **Technical behavioural validation** — protected segments, technical G2/G3 cycles, provenance on technical content | **PENDING** |

Nothing below has been faked, simulated, or marked validated by inference.

---

## The seven behaviours awaiting real technical footage

| # | Behaviour | Implemented in | Why it cannot be validated yet |
|---|---|---|---|
| 1 | **Protected-segment preservation in a social clip** — a measurement fully contained in a clip appears at full length, unaltered | `candidate-director.md` interaction table; `qa` review focus | No approved lesson carries a protected segment. The Welcome lesson has none — it is introductory content. |
| 2 | **Partial-overlap rejection or extension** — a candidate half-covering a protected segment is rejected by default, and only a human at G2 may extend the window or exclude the segment | `candidate-director.md`; `_interaction`/`_admissible` logic proven in `test_boiler_social_contract.py` | The *logic* is unit-tested against synthetic intervals. What is untested is a human making that call on a real half-shown measurement. |
| 3 | **Safety-warning context retention** under aggressive social trimming — the warning travels with the instruction it qualifies | `social-distribution.md` prohibited transformations; G2 review focus | No owned footage contains a safety warning attached to an instruction. |
| 4 | **Measurement-display crop protection** — a reframe that keeps a gauge or display readable, and a rejection when it cannot | `framing-director.md` must-never-crop list; G3 frame evidence | Validated in *mechanism* (the framing gate rejected a 9:16 crop that would have removed both appliances) but never against a gauge or numeric display. |
| 5 | **Genuine technical G2 approve/reject cycle** | `pipeline_defs/boiler-social.yaml` (`selection`, `human_approval_default: true`); enforcement proven | Gate *enforcement* is proven (a `GATE VIOLATION` is raised without approval). The human decision cycle on real technical clips is not. |
| 6 | **Technical framing proof at G3** — the instructor confirms the crop or padding still teaches the procedure | `framing` stage, `human_approval_default: true` | Depends on 4. |
| 7 | **Technical callout/context provenance in the final social output** — every technical element on screen traceable to a transcript timestamp or instructor note | output contract `technical_provenance[]` | The clips produced so far carry no technical claims to trace. |

---

## Minimum footage required

Exactly what Technical Dry Run 1 needs, plus one Workflow 1 pass over it:

- **60–90 seconds** minimum, **1920×1080 or higher**, with real recorded audio
- **one continuous technical procedure** — a measurement, a gas or electrical test,
  or a component demonstration — that must not be trimmed
- ideally **one natural dead-time section**
- **owner-supplied callout facts in writing**

Then: run Technical Dry Run 1 to produce an **approved** lesson carrying a real
`protected_segments` list, and feed that lesson to Workflow 2.

## Acceptance criteria

1. `intake` verifies the approved lesson by SHA-256 and reads a **non-empty**
   protected-segment list (`protected_segment_screening: automatic`, not `manual`).
2. At least one candidate fully contains a protected segment; it renders with that
   segment unaltered and at full length.
3. At least one candidate partially overlaps a protected segment and is **rejected
   by default**, with the rejection and the human's extend/exclude decision recorded.
4. A safety warning and its instruction survive together in every clip that
   contains either.
5. An extractive hook drawn from a technical statement verifies verbatim against
   the approved transcript, hedges intact.
6. A reframe keeps a measurement display readable, evidenced by sampled frames at
   G3 — or is honestly rejected in favour of padding.
7. Final clips: 1080×1920, FFmpeg-routed (`_remotion_render = 0`), loudness in
   spec, parent SHA-256 unchanged, output SHA-256 recorded.
8. The instructor confirms no clip misrepresents the teaching.

---

## What is already proven (so this test starts from a known-good base)

- **All four gates enforce.** `lib/checkpoint.py` raised `GATE VIOLATION` for G1,
  G2, G3 and G4 when a gated stage was closed without `human_approved=True`.
- **Parent immutability works.** The parent's SHA-256 was verified before and after
  the full dry run; unchanged, and nothing was written beside it.
- **No re-transcription.** `transcriber` appears nowhere in the manifest; a
  contract test enforces that, and the dry run used Workflow 1's approved
  transcript throughout.
- **Hook policy holds.** Three genuine extractive hooks verified verbatim; five
  fabrication patterns rejected, including the subtle certainty-inflation case
  ("can cause" → "causes").
- **Capability honesty holds.** `face_tracker` reported `unavailable`, Tier 1 was
  recorded unreachable, and the pipeline fell back to a padded treatment rather
  than labelling a centre crop as tracking.
- **The self-containment test rejects real candidates** — three of five initial
  windows failed on sentence-boundary and completion checks before the windowing
  was corrected to snap on word timestamps.
- **A real 1080×1920 clip was produced** from owned footage with the instructor's
  real voice, mobile captions from the approved transcript, and no fabricated
  content.

## Related open items

- **W2-1** face tracking not installed (owner decision) — Tier 1 remains
  capability-gated and unreachable.
- **W2-5** platform safe-zone margins are provisional estimates, not measured
  against real platform UI.
- **W2-8** `video_compose._compose()` pads with hard-coded black; brand-navy
  padding would need a `pad_color` option. Recorded, not built.
