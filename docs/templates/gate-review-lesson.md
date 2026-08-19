# Gate review template — Boiler Academy Lesson Production

Rendered by the production agent to `projects/<id>/approvals/G<n>-<stage>.md` at
each gate, and presented in chat.

**Presentation only.** The checkpoint remains the source of truth. Never write
approval state here, and never let a sheet contradict its checkpoint.

Include this line in the header of **G3 and G4** whenever
`technical_lesson_validation` is `PENDING` **and** the lesson type is technical:

```
!! TECHNICAL BEHAVIOURAL VALIDATION PENDING — protected-segment and callout
   behaviour has not been validated on real technical footage.
```

---

## G1 — Source Scope  (`idea` / `intake`)

```markdown
# G1 — Source Scope · <lesson title>
Project <id> · <lesson type> · <n> source file(s) · <total duration>

## Footage in scope
| File | Duration | Resolution | fps | Audio | Quality risks |
|---|---|---|---|---|---|
| <name> | <m:ss> | <WxH> | <fps> | yes/**NO AUDIO** | <verbatim risks, incl. sub-1080p> |

## Excluded
| File | Why |

## Locked for this production
- render_runtime: <ffmpeg> · renderer_family: <explainer-teacher>
- Output: <1920x1080>   · Playbook: boiler-academy

## Decide
APPROVE — scope is right
MODIFY  — add or drop files
REJECT  — start over
```

Show **quality risks verbatim**, including low-resolution and missing-audio.
Never soften them.

---

## G2 — Lesson Plan  (`lesson_plan`)

```markdown
# G2 — Lesson Plan · <lesson title>

## Chapters (timings measured from the transcript)
| # | Start | End | Title | F.L.A.M.E. | Provenance |

## F.L.A.M.E. coverage
Present: <F, L, A> · **Absent: <M, E> — the footage does not contain them**

## Transcript summary
<2–4 sentences, from the transcript>

## Seeded protected segments
| # | Source | Start | End | Category | Reason |

## Needs your input
- Unverified technical claims: <chapter title asserts a component the transcript
  does not identify> — confirm or correct
- Missing technical facts for later callouts

## Decide
APPROVE / EDIT CHAPTERS / REJECT
```

An absent F.L.A.M.E. stage is reported as absent. Never invent one to complete
the acronym.

---

## G3 — Footage Selection  (`footage_selection`) — **the destructive gate**

Order is mandatory: protection and discards **first**, proposals second.

```markdown
# G3 — Footage Selection · <lesson title>
!! Approving this gate is what allows footage to be removed. Nothing has been
   cut yet.

## 1. Protected — will NOT be trimmed
| # | Start | End | Category | Reason | approved_for_trim |

## 2. Discarded candidates — protection stopped these
| # | Window | Overlapped | Why discarded |

## 3. Proposed removals
### <id> · <start>–<end> (<duration>) · <classification>
- Signals: audio silence <y/n> · low visual change <y/n> · transcript gap <y/n>
  (a signal that could not be gathered is reported *unavailable*, never absent)
- Before: "…<transcript>"
- **[gap]**
- After: "…<transcript>"
- Reasoning: <dead-time type>
- Decide: ACCEPT / REJECT / SHORTEN

## Totals
Source <m:ss> · Proposed removal <m:ss> · Resulting <m:ss>
corroborated <n> · low-confidence <n> · insufficient (not proposed) <n> · discarded <n>
```

---

## G4 — Enhancements  (`enhancements`)

```markdown
# G4 — Enhancements · <lesson title>

## Callouts
### <id> · <kind> · <start>–<end>
- Text: "<exact on-screen text>"
- **Provenance: <transcript@MM:SS | instructor_note:<id> | source_document:<path>>**
- Source quote: "<verbatim transcript>"
- Placement: <position> — frame sampled from this callout's own window
- Decide: APPROVE / REJECT

## Blocked
| # | Text | Why | 
| <id> | … | provenance is `unverified` — resolve or drop |
```

A callout with `unverified` provenance blocks the gate. It is never rendered
"pending confirmation".

---

## G5 — QA  (`qa`)

```markdown
# G5 — QA · <lesson title>

## Output
<path> · <WxH> · <fps> · <codec>/<audio codec> · <duration> · <size>

## Checks
| Check | Result |
| Decodes cleanly | pass/fail |
| Loudness | <I> LUFS (target −16) · true peak <n> dBTP |
| Captions legible, no collision | pass/fail |
| **Protected segments at full length** | pass/fail — per segment |
| Chapters match the approved plan | pass/fail |
| Render path | FFmpeg (remotion_render calls: 0) |

## Findings
<each finding, and which stage it routes back to>

## Decide
APPROVE / SEND BACK
```

---

## G6 — Delivery  (`publish`)

```markdown
# G6 — Delivery · <lesson title>

## Master
Path <renders/…> · SHA-256 <full hash> · Size <bytes> · <WxH> <fps> <duration>

## Package
Subtitles · Transcript · Chapter markers · Description/tags

## Delivery record
`delivery/lesson-master.json` — pointer, not a copy. `delivery/MANIFEST.md`
verifies it as VALID / STALE / MISSING on every read.

## Next
Social clips: `python scripts/boiler_academy.py social <project-id>`

## Decide
MARK FINAL / HOLD
```

**No external posting happens at this gate.** The package is local; posting is a
separate human action.
