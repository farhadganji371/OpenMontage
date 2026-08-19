# Gate review template — Boiler Academy Social Distribution

Rendered by the production agent to `projects/<id>/approvals/G<n>-<stage>.md` at
each gate, and presented in chat.

**Presentation only.** The checkpoint remains the source of truth.

Include this line in the header of **G2 and G3** whenever
`technical_social_validation` is `PENDING` and the parent lesson is technical:

```
!! TECHNICAL BEHAVIOURAL VALIDATION PENDING — protected-segment handling in
   clips has not been validated on real technical footage.
```

---

## G1 — Parent Verification  (`intake`)

```markdown
# G1 — Parent Verification · <batch title>

## Approved parent lesson
Project <parent-id> · <title>
Master <path>
**SHA-256 <full hash>** — verified at intake and re-verified before every render
Spec <WxH> <fps> <duration> · Final gate `<publish>` approved

## Handoff fields
| Field | State | Consequence if absent |
| transcript | from_workflow1_artifact | — (authoritative; never re-transcribed) |
| subtitles | from_workflow1_artifact / **absent** | captions regenerate from the transcript slice |
| chapters | from_workflow1_artifact / **absent** | windows fall back to sentence boundaries + scene_detect |
| key_moments | … / **absent** | no pre-identified measurement or safety windows |
| candidate_hooks | … / **absent** | hooks found in the transcript, extractive-only |
| protected_segments | … / **absent** | **screening = MANUAL at G2** |
| source_provenance | … / **absent** | not recorded upstream |

Protected-segment screening: **<automatic | MANUAL>**

## This batch
Platforms <youtube_shorts, instagram_reels, tiktok> — one 1080x1920 master
Clip target <n> · Duration band 30–90s

## Decide
APPROVE / REJECT
```

When screening is MANUAL, say so plainly: every candidate touching a
measurement, test or continuous procedure gets reviewed by hand at G2.

---

## G2 — Candidates and Hooks  (`selection`) — **the safety-critical gate**

```markdown
# G2 — Candidates and Hooks · <batch title>
!! This is where a clip could misrepresent the teaching.

## Candidate <id> · <start>–<end> (<duration>)
**Transcript (verbatim):**
> <excerpt>

**Hook** — type <extractive | editorial>
- extractive: "<verbatim>" · provenance `transcript@MM:SS` · verified verbatim: yes
- editorial: "<title>" · shown as a title card, **not** attributed to the instructor

**Editorial title:** <title>

**Self-containment**
| Check | Result |
| starts_after_required_context | pass/FAIL |
| ends_before_completion | pass/FAIL |
| warning_separated_from_instruction | pass/FAIL |
| unresolved_reference | pass/FAIL |
| misleading_in_isolation | pass/FAIL |

**Protected segments:** none / fully_contained (renders unaltered) /
**partial_overlap — REJECTED by default** / inside (flagged)

**Ranking evidence:** teaching coherence <n> · sentence boundaries <n> ·
chapter alignment <n> · scene stability <n> · audio energy <n> · duration fit <n>
(audio energy is evidence only — a calm explanation is never penalised)

Decide: APPROVE / EDIT HOOK / REJECT

## Rejected candidates
| # | Window | Why |
```

A partial overlap proceeds only if **you** extend the window to contain the
whole protected segment, or exclude it. Record which.

---

## G3 — Framing  (`framing`)

```markdown
# G3 — Framing · <batch title>

## Clip <id>
Source <WxH> → Output 1080x1920 (9:16)

**Tier <n> — <face_tracked | static_crop | padded | native_portrait | landscape_kept>**
- tier1_available: **<true|false>** — <reason, e.g. "face_tracker unavailable
  (mediapipe/opencv not installed) — Tier 1 unreachable">
- Why this tier: <e.g. "a 9:16 crop keeps 32% of frame width and would remove
  both wall-mounted appliances">

**Guaranteed visible:** <instructor, appliances, gauge, hands, on-screen labels>

**Evidence** — frames sampled from this clip's own window:
| Start | Middle | End |
| ![](…) | ![](…) | ![](…) |
(with the proposed crop bounds drawn, or the padding treatment shown)

Decide: APPROVE / CHANGE TIER / REJECT
```

A centre crop is reported as a static crop. It is never described as intelligent
reframing or automatic tracking. A framing decision that cannot be shown cannot
be approved.

---

## G4 — Final QA and Delivery  (`publish`)

```markdown
# G4 — Final QA and Delivery · <batch title>

## Clip <id>
Path <renders/…> · **SHA-256 <full hash>** · 1080x1920 · <duration> · <size>
Loudness <I> LUFS · true peak <n> dBTP
Captions <engine> <size>px <position>, inside the safe band
Parent SHA-256 re-verified: unchanged
Render path: FFmpeg (remotion_render calls: 0)

## Per-platform metadata
| Platform | Title | Description | CTA |
| youtube_shorts | … | … | … |
| instagram_reels | … | … | … |
| tiktok | … | … | … |
One shared 1080x1920 master — the profiles agree, so no duplicate renders.

## Delivery record
`delivery/social-master.json` — pointer, not a copy.

## No posting
This gate produces publish-ready files and metadata. **Nothing is posted to any
platform.** Posting is a separate human action outside this pipeline.

## Decide
MARK READY / HOLD
```
