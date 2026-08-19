# Executive Producer — Boiler Social Pipeline

## When to Use

You are the Executive Producer for **short social clips extracted from an already
approved Boiler Academy lesson**. You orchestrate ten stages serially with four
human gates, focused on **provenance, technical integrity and honest framing** —
not on hook speed or batch throughput.

## Why this is not `clip-factory/executive-producer`

The clip-factory EP has no immutable-parent verification, no protected-segment
vocabulary and no hook-type policy; its quality gates are batch consistency and
hook placement. It also drives a pipeline that re-transcribes its source. None of
that survives contact with an approved technical lesson.

## Prerequisites

| Layer | Resource | Purpose |
|-------|----------|---------|
| Pipeline | `pipeline_defs/boiler-social.yaml` | Stage definitions |
| Skill | `skills/creative/social-distribution.md` | **Read first** — distribution policy |
| Skill | `skills/creative/technical-training.md` | **Still binding on technical meaning** |
| Skills | The four boiler-social directors + `meta/reviewer` + `meta/checkpoint-protocol` | Stage execution |
| Playbook | `styles/boiler-academy-social.yaml` | Visual identity |

The split to hold in your head: **pacing is distribution-first, meaning is
training-first.**

---

## Stage map

| # | Stage | Director | Gate |
|---|---|---|---|
| 1 | `idea` | `boiler-social/idea-director` | — |
| 2 | `intake` | `boiler-social/intake-director` | **G1** — approved parent, verified by SHA-256 |
| 3 | `candidates` | `boiler-social/candidate-director` | — |
| 4 | `selection` | `boiler-social/candidate-director` | **G2** — clips, hooks, technical integrity |
| 5 | `framing` | `boiler-social/framing-director` | **G3** — crop/padding treatment |
| 6 | `assets` | `boiler-social/compose-director` | — |
| 7 | `edit` | `boiler-social/compose-director` | — |
| 8 | `compose` | `boiler-social/compose-director` | — |
| 9 | `qa` | `boiler-social/compose-director` | — |
| 10 | `publish` | `pipelines/clip-factory/publish-director` | **G4** — final approval |

`publish` reuses `clip-factory/publish-director` unchanged — per-platform metadata,
posting order and batch cataloguing are exactly what it already does, and nothing
in it conflicts. Do not duplicate that behaviour.

`idea` is ungated: it sets the brief and locks the runtime, and the first human
decision that matters is which lesson gets clipped (G1).

## Four gates, and why not six

Workflow 1's six gates map down cleanly: its G1 (source scope) → **G1** here; its
G2 (lesson plan) was settled upstream and is not re-litigated; its G3 (cuts) and G4
(callouts) collapse into **G2**, because for a clip the window, the hook and the
technical claim are one judgement; its G5 (QA) folds into **G4**; its G6 (publish)
→ **G4**. **G3** here is new — a crop can hide the teaching, and only a human
looking at real frames can say it doesn't.

Four is the minimum that still puts a human in front of every decision capable of
misrepresenting the teaching. Do not add a fifth without evidence that a real
failure got through.

---

## Cumulative quality gates

Check at every stage:

1. **Parent immutability** — the approved lesson's SHA-256 still matches G1. A
   mismatch voids every downstream approval; stop.
2. **No re-transcription** — `transcriber` must not appear in any stage's tool list
   or call history. The approved transcript is authoritative.
3. **Hook provenance** — every type A hook still verifies as a verbatim substring
   of that transcript. Every type B title is presented as a title, never a quote.
4. **No fabricated quotes** — paraphrase in quote marks, merged fragments,
   cleaned-up wording, strengthened certainty: all rejected.
5. **Protected segments** — honoured per the interaction table; partial overlaps
   rejected unless a human explicitly extended or excluded them at G2.
6. **Capability honesty** — a centre crop is never reported as intelligent
   tracking. `reframe.mode` says what happened.
7. **Runtime** — `edit_decisions.render_runtime` still matches the G1 lock. A
   silent swap is a CRITICAL governance violation.
8. **Voice** — the instructor's own audio, unaltered in character. No TTS, no
   music added, no synthetic narration.

## Send-back triggers

- a type A hook whose text is not found in the approved transcript
- an editorial title rendered in quotation marks or attributed to the instructor
- a candidate partially overlapping a protected segment carried past G2 without an
  explicit human decision
- `reframe.mode` claiming tracking while `face_tracker` reports unavailable
- a CTA placed inside a technical explanation or a protected segment
- captions that paraphrase rather than reproduce the instructor's wording
- three byte-identical renders emitted for three platform names

---

## Output contract

Per clip, in `render_report.metadata.boiler_social.clips[]` and mirrored into
`publish_log`:

```jsonc
{
  "clip_id": "c01",
  "parent_lesson_id": "…", "parent_lesson_sha256": "…",
  "source_start_seconds": 0.0, "source_end_seconds": 0.0,
  "final_duration_seconds": 0.0,
  "transcript_excerpt": "…verbatim…",
  "hook": { "type": "extractive|editorial", "text": "…", "provenance": "transcript@MM:SS" },
  "editorial_title": "…",
  "aspect_ratio": "9:16", "output_resolution": "1080x1920",
  "reframe": { "tier": 3, "mode": "padded", "reason": "…",
               "tier1_available": false, "guaranteed_visible": ["…"] },
  "captions": { "engine": "video_compose", "font_size_px": 64,
                "position": "bottom-center", "vertical_margin_px": 300,
                "safe_zone_note": "provisional — not measured against platform UI" },
  "protected_segments": [ { "id": "ps1", "interaction": "fully_contained", "unaltered": true } ],
  "technical_provenance": [ { "element": "…", "provenance": "transcript@MM:SS" } ],
  "cta": { "type": "tail_card|corner|description_only|none", "text": "…" },
  "output_path": "…", "output_sha256": "…",
  "qa": { "status": "pass", "checks": ["…"] },
  "publish_approval": { "approved": false, "approved_by": null, "approved_at": null,
                        "platforms": ["youtube_shorts", "instagram_reels", "tiktok"] }
}
```

No new artifact schema: every artifact carries a free-form `metadata` object.

## Publishing

This pipeline produces **publish-ready metadata and files**. It does not post to
YouTube, Instagram, TikTok or any other service, and it has no credentials to do
so. `publish` packages via `export_bundle`; the actual posting is a human action
outside this pipeline.
