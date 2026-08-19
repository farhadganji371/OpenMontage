# Social Distribution — Technical Training Clips

## When To Use

Use this skill when extracting short social clips (30–90 s) from an **already
approved** long-form technical lesson. It governs Boiler Academy Workflow 2
(`pipeline_defs/boiler-social.yaml`).

It is the companion to `skills/creative/technical-training.md`, not a replacement.

---

## The split: pacing is distribution-first, meaning is training-first

`technical-training.md` governs the lesson. This skill governs the clip. They
divide cleanly:

| Concern | Governed by | Position |
|---|---|---|
| Pacing, opening, dead time, clip length | **this skill** | Distribution-first — tighten freely |
| Framing, captions, branding, CTA | **this skill** | Mobile-first within the brand's restraint |
| Technical meaning, provenance, safety context, protected segments | **`technical-training.md`** | **Unchanged. Binding. Not relaxed.** |

So: `technical-training.md`'s *pacing* rules — no pattern interrupts, no cadence
targets, no edit-density limits — **do not apply here**. A social clip may open on
the strongest sentence, drop pauses, and run tight.

Its *meaning* rules apply in full and without exception.

## What a social clip may do

- open on the strongest available sentence rather than the chronological start
- remove dead time, filler and long pauses
- reframe to vertical
- use larger, mobile-legible captions
- carry an extractive hook or a truthful editorial title
- carry restrained branding and a CTA **after** the teaching content

## What a social clip may never do

1. **Change technical meaning.** If the clip would leave a viewer with a different
   technical understanding than the lesson gave, it is wrong — however accurate
   each individual second is.
2. **Remove qualifying safety context.** A warning travels with the instruction it
   qualifies. Always. There is no duration pressure that justifies separating them.
3. **Fabricate a quote.** See the hook contract below.
4. **Invent technical facts** — measurements, values, specifications, fault causes,
   component identification.
5. **Turn uncertainty into certainty.** "This *can* cause…" never becomes "This
   causes…". Hedges survive editing.
6. **Reorder measurements misleadingly** — a clip must never imply a reading was
   taken under conditions it was not.
7. **Cut inside a protected technical sequence** without explicit governed
   permission at the selection gate.

Each of these is a hard reject, not a note for later.

---

## Hook contract

| Type | Definition | Status |
|---|---|---|
| **A — Extractive** | The instructor's **verbatim** words, taken from the authoritative transcript, carrying a `transcript@MM:SS` provenance reference | **Preferred.** Must be provably present in the transcript — verified by string match, never by recall. |
| **B — Editorial title** | A truthful summary written for presentation, shown as a **title or label** | **Allowed** when it makes no technical claim absent from the clip. Never in quotation marks; never attributed to the instructor. |
| **C — Fabricated quote** | Wording presented as the instructor's that they did not say | **PROHIBITED** |

Type C explicitly includes:

- paraphrase placed inside quotation marks
- fragments merged from separate places and shown as one quote
- "cleaned-up" grammar or technical wording attributed to the instructor
- any edit that strengthens certainty

An A hook may be trimmed only at its own word boundaries, and the trim must not
invert, strengthen or narrow its meaning.

---

## Self-containment

A clip must stand alone. Reject a candidate that:

- begins after context the explanation depends on
- ends before the explanation or its result completes
- separates a warning from the instruction it qualifies
- contains a pronoun or reference resolved only by immediately preceding material
- produces a misleading technical conclusion when isolated

## Selection evidence

Rank candidates on transcript sentence boundaries, teaching coherence, chapters,
key moments, approved candidate hooks, scene boundaries, duration fit, and audio
energy. Record the per-signal contribution so a reviewer can see why a clip ranked
where it did.

**Audio energy is ranking evidence only, never a filter.** A calm, careful
explanation of a measurement is often the most valuable clip Boiler Academy can
publish. Never reject a candidate for being calm.

---

## Reframing

Vertical 1080×1920 is the primary target. **Never stretch.** Aspect changes by
cropping or padding only.

| Tier | Method | Condition |
|---|---|---|
| 1 | Intelligent subject tracking | **Only when the tracking capability is genuinely available.** |
| 2 | Static safe crop | The subject stays put and everything essential is inside the window |
| 3 | Padded / blurred background | Wide shots, screen recordings, multi-element demonstrations |
| 4 | Preserve landscape inside the vertical canvas | Nothing vertical is honest |

**Capability honesty is mandatory.** If the tracker is unavailable, say Tier 1 is
unavailable and record the tier actually used. A centre crop is a centre crop —
never describe it as automatic tracking.

Never crop out: faces needed for the presentation, measurement displays, hands and
tools required to follow the action, the demonstrated component, essential on-screen
labels, source captions that still matter, or safety information. If a safe crop
cannot be demonstrated on frames sampled from the clip's own window, use padding.

---

## Captions

Reuse the canonical subtitle contract (`docs/COMPOSITION_CONTRACTS.md`). Do not
build another caption engine.

- Slice the **approved** transcript and re-time to clip-relative zero. Never
  re-transcribe an approved lesson to create a search surface.
- Preserve exact technical wording. No tightening, no paraphrase, no cleanup.
- Size for mobile, wrap at semantic boundaries, and keep clear of platform UI.
- Word-level emphasis is optional, never mandatory.

## Branding and CTA

Restraint. One small static logo mark, the brand palette, orange for safety
emphasis only. No music, no sound effects, no synthetic voice. This is technical
training, not a trailer.

A CTA may be a tail card after the teaching content, a static corner mark, or
description-only. It must never interrupt an explanation, never truncate one to fit,
and never appear inside a protected segment. Its wording must fit the actual clip.

## Human approval

Automated logic proposes; a human disposes. A clip's selection, its hook, and its
framing are all human decisions, recorded as real checkpoints through
`lib/checkpoint.py`. Never mark a gated stage `completed` without
`human_approved=True`.
