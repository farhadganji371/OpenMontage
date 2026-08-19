# Idea Director — Boiler Lesson Pipeline

## When To Use

The user has their own recorded technical training footage and wants a finished
long-form lesson. This stage decides **what lesson this is**, **which source files
are in scope**, and **which render runtime the production is locked to** — before
anyone touches the media.

Read `skills/creative/technical-training.md` first. It governs everything downstream
and overrides `skills/creative/long-form.md` for this pipeline.

## Prerequisites

| Layer | Resource | Purpose |
|-------|----------|---------|
| Schema | `schemas/artifacts/brief.schema.json` | Artifact validation |
| Skill | `skills/creative/technical-training.md` | Editorial policy (mandatory) |
| Playbook | `styles/boiler-academy.yaml` | Visual identity |
| Tools | `video_analyzer`, `audio_probe` | Light scoping probe only |

---

## Runtime Selection (MANDATORY — present both runtimes, then lock)

Decide `render_runtime` with the user before the plan is locked, and log a
`render_runtime_selection` decision. Follow AGENT_GUIDE.md → "Present Both
Composition Runtimes (HARD RULE)". Present both real options with a
pipeline-specific analysis rather than defaulting:

1. Query `video_compose.get_info()["render_engines"]`.
2. Present both to the user:
   - **Remotion** — React composition. Renders every frame through headless Chrome
     via `<OffthreadVideo>`. Excellent for graphics; **unsuitable as the spine of a
     long lesson**, because cost scales with total frame count, and it re-encodes
     the instructor's footage in full.
   - **HyperFrames** — HTML/GSAP composition. Same objection at lesson length, and
     it adds nothing this pipeline needs, because the support layer here is a
     handful of cards and lower-thirds rather than a designed motion system.
3. **This pipeline's recommendation is `render_runtime="ffmpeg"`**, with short
   graphic segments pre-rendered separately in Remotion and stitched in. Explain
   why in terms of the user's actual lesson length, then let the user decide.

`video_compose._render()` honours `render_runtime="ffmpeg"` explicitly and routes to
`_render_via_ffmpeg()` *before* `_needs_remotion()` is consulted, so this is a
supported routing choice and not a workaround. No source change is required, and
none may be made to force it.

`renderer_family` must also be locked here. `_pre_compose_validation` **blocks the
render outright** if `edit_decisions.renderer_family` is missing, with
"renderer_family must be set at proposal stage and locked before compose".
`explainer-teacher` is the correct family for a lesson; the full enum is in
`schemas/artifacts/edit_decisions.schema.json`.

If the user chooses `remotion` or `hyperframes` anyway, that is their call — log the
decision, and state the expected cost plainly (frame count × per-frame render time,
measured, not guessed).

---

## What This Stage Produces

A `brief` artifact whose `metadata.boiler_academy` block carries:

```jsonc
{
  "lesson_type": "diagnostic" | "repair" | "component" | "installation" | "theory" | "regulation",
  "structure": "flame" | "chapters",
  "source_files": ["<absolute path>", "..."],
  "excluded_files": [ { "path": "...", "reason": "..." } ],
  "instructor_notes": [ { "id": "n1", "text": "...", "supplied_by": "instructor" } ],
  "target_resolution": "1920x1080",
  "render_runtime": "ffmpeg",
  "renderer_family": "explainer-teacher",
  "graphics_runtime": "remotion",
  "known_protected_content": ["gas soundness test near the end of clip 2", "..."]
}
```

`known_protected_content` is what the **instructor** says must be preserved. It is
not a guess, and it is not the final protected-segment list — it seeds it.

## Rules

- Do not plan a lesson the footage cannot support. If the instructor describes a
  repair the recordings do not contain, say so now.
- Do not set a target duration. The procedure sets the duration.
- Do not propose narration, voice-over, music, or a synthesised presenter. The
  instructor's own recorded voice is the only voice in this pipeline.
- Do not propose generated imagery of any component, tool, or appliance.
- If a source file cannot be located or opened, list it under `excluded_files` with
  the reason. Never plan around a file you have not confirmed exists.

## Human Gate — G1

`human_approval_default: true`. The user approves:

- the lesson type and structure (F.L.A.M.E. or topic chapters)
- **exactly which source files are in scope**, and which are excluded and why
- the locked `render_runtime`

Write the checkpoint through `lib/checkpoint.py`. Do not mark it `completed` without
`human_approved=True`.

## Handoff

`ingest` consumes `brief.metadata.boiler_academy.source_files` verbatim. It probes
those files and nothing else.
