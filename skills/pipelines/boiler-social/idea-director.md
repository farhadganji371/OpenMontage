# Idea Director — Boiler Social Pipeline

Serves the **`idea`** stage: the social brief. Decides what this batch of clips is
for, which platforms it targets, and which runtime renders it — before any parent
lesson is touched.

Read `skills/creative/social-distribution.md` first. It governs everything
downstream, and it leaves `skills/creative/technical-training.md` binding on
technical meaning.

## Why this stage exists

Two reasons, both real:

1. **A batch needs a brief.** Platform mix, clip-count target and the CTA policy
   are decisions, not defaults.
2. **Repository governance.** `tests/contracts/test_runtime_presentation_contract.py`
   requires every pipeline that reaches `compose` to carry the runtime-selection
   contract in a stage named `idea` or `proposal`. Without it a fresh-session agent
   silently defaults to Remotion.

This stage is **not gated**. The first human gate is G1 at `intake`, where the
actual parent lesson is approved. Splitting them keeps the brief cheap to revise
and puts the gate where the safety-critical decision is.

---

## Runtime Selection (MANDATORY — present both runtimes, then lock)

Decide `render_runtime` with the user and log a `render_runtime_selection`
decision. Follow AGENT_GUIDE.md → "Present Both Composition Runtimes (HARD RULE)".
Present both real options with clip-specific analysis rather than defaulting:

1. Query `video_compose.get_info()["render_engines"]`.
2. Present both:
   - **Remotion** — React composition, every frame through headless Chrome. Fine
     for a title or CTA card measured in seconds; unnecessary for the clip body,
     which is already-rendered instructor footage being cut and captioned.
   - **HyperFrames** (`render_runtime="hyperframes"`) — HTML/GSAP composition.
     Same objection for the clip body, and this pipeline's support layer is a
     caption track plus at most two cards, which is not an HTML-native motion
     system.
3. **This pipeline's recommendation is `render_runtime="ffmpeg"`** for the clip
   body, with any title/CTA card rendered separately and stitched in. Explain why
   in terms of this batch, then let the user decide.

`video_compose._render()` honours `render_runtime="ffmpeg"` and routes to
`_render_via_ffmpeg()` *before* `_needs_remotion()` is consulted — a supported
routing choice, not a workaround. No source change may be made to force it.

`renderer_family` must also be locked here: `_pre_compose_validation` blocks the
render outright when `edit_decisions.renderer_family` is missing.
`explainer-teacher` is the correct family — these clips are teaching material.

## What this stage produces

A `brief` artifact whose `metadata.boiler_social` block carries:

```jsonc
{
  "batch_id": "…",
  "platforms": ["youtube_shorts", "instagram_reels", "tiktok"],
  "primary_aspect": "9:16",
  "target_resolution": "1080x1920",
  "clip_count_target": 3,
  "clip_duration_band_seconds": [30, 90],
  "cta_policy": "tail_card" | "corner" | "description_only" | "none",
  "render_runtime": "ffmpeg",
  "renderer_family": "explainer-teacher",
  "graphics_runtime": "remotion"
}
```

### One master, three platforms

`YOUTUBE_SHORTS`, `INSTAGRAM_REELS` and `TIKTOK` are all 1080×1920 in
`lib/media_profiles.py`. Where the profiles genuinely agree, render **one** master
and vary only the publish metadata. Do not emit three byte-identical files because
there are three platform names. If a platform requirement later diverges (duration
cap, safe area, codec), that is the moment to add a second render — and the reason
must be recorded.

## Rules

- No music, no sound effects, no synthetic voice, in any clip.
- No generated imagery of any component, tool or appliance.
- Do not set an editorial angle that the lesson cannot honestly support.
- Do not promise a clip count the lesson cannot yield; `candidates` decides what
  actually exists.
