# Compose Director — Boiler Lesson Pipeline

Serves four stages: **`enhancements`** (gate **G4**), **`captions`**, **`audio`** and
**`compose`**.

## Why this is not one of the existing directors

`hybrid/compose-director` states that hybrid work "typically sticks with Remotion"
and describes `render_runtime="ffmpeg"` as "rare on this pipeline; implies no
generated support layer". Both statements are wrong for a lesson: FFmpeg is the
mandated spine here *and* there is a generated support layer, just a small one that
is composited rather than re-rendered. Reusing that director would steer a
fresh-session agent straight into a multi-hour full-timeline Remotion render.

---

## Runtime Routing (MANDATORY first step)

Read `edit_decisions.render_runtime`. It was locked at G1 and must not change here.

- **`render_runtime="ffmpeg"`** — the pipeline default. `video_compose._render()`
  routes to `_render_via_ffmpeg()` before `_needs_remotion()` is consulted, so the
  full lesson timeline never reaches headless Chrome. This is the sanctioned routing
  mechanism; do not patch `_needs_remotion()` to achieve it.
- **`render_runtime="remotion"`** — only if the user overrode the recommendation at
  G1. Every frame of instructor footage is re-rendered through `<OffthreadVideo>`.
  State the measured cost before proceeding.
- **`render_runtime="hyperframes"`** — HyperFrames is an HTML/GSAP runtime. It is
  available in this repository but is not appropriate as a long-lesson spine for the
  same reason as Remotion, and this pipeline's support layer is not HTML-native. If
  a user asks for it, surface the constraint rather than silently substituting.

Short **graphic segments** (chapter cards, intro, outro, diagram screens) are
rendered separately in Remotion at their own short durations and stitched into the
FFmpeg timeline as ordinary video cuts. That is not a runtime change — the lesson's
`render_runtime` stays `"ffmpeg"`.

---

# Stage: `enhancements` — GATE G4

## Prove the existing route before building anything

There is deliberately **no bespoke callout renderer** in this pipeline. Before
proposing one, demonstrate that all three existing routes are insufficient:

1. **`video_compose` `operation="overlay"`** — composites timed image/video assets
   over real footage. Per overlay: `asset_path`, `x`, `y`, `start_seconds`,
   `end_seconds`, optional `width`/`height`. All overlays are built into a single
   `filter_complex`, so the whole set costs **one** encode, and audio is copied.
   (Note: the `opacity` key is accepted but not applied by the current filter — do
   not rely on partial transparency from it.)
2. **Remotion callout / text components** — `callout` (info/warning/tip/quote),
   `text_card`, `hero_title`, `section_title`, `stat_reveal`. Suitable for full-frame
   cards and chapter titles, rendered as short segments.
3. **Existing image tooling** — `diagram_gen` (mermaid, local) for schematic
   graphics; instructor-supplied images registered in the `asset_manifest`.

Only if a required callout genuinely cannot be produced by any of these should a new
renderer be proposed — and that is a separate, owner-approved decision, not something
to build mid-run.

## Callout rules

Every technical on-screen element carries `provenance` (see
`skills/creative/technical-training.md`). Record them as:

```jsonc
// edit_decisions.metadata.boiler_academy.callouts[]
{
  "id": "c1",
  "kind": "component_label" | "measurement" | "fault_code" | "safety_note" | "chapter_card",
  "text": "Standing pressure 21 mbar",
  "provenance": "transcript@04:17",
  "source_quote": "…so we're seeing twenty-one millibar standing…",
  "start_seconds": 257.0,
  "end_seconds": 263.0,
  "placement": "lower_third_left",
  "asset_path": "assets/overlays/c1.png",
  "approved": false
}
```

- `provenance: "unverified"` **blocks this gate**. Resolve it or drop the callout.
- `source_quote` must be the actual transcript text, not a paraphrase.
- Placement must not cover the component, gauge, or the instructor's hands. Check
  against a sampled frame from the actual window, not from the start of the clip.
- Orange `#FF4500` is for safety-critical emphasis only (playbook rule).

## Gate G4

`human_approval_default: true`. The instructor approves **every callout** for
technical accuracy and placement, setting `approved: true` individually. An
unapproved callout is not rendered.

---

# Stage: `captions`

`subtitle_gen` from the word-timestamped transcript. Sentence-level cues.

- Apply the Boiler Academy glossary corrections map — corrections fix transcription
  errors only, never change what the instructor said.
- Insert line breaks at natural semantic boundaries rather than relying on libass
  auto-wrap.
- Subtitle styling uses the **canonical** `edit_decisions.subtitles` fields:
  `font`, `font_size` (video pixels), `color`, `outline_color`, `background`,
  `position`, `vertical_margin` (video pixels). See
  `docs/COMPOSITION_CONTRACTS.md` — sizes and margins are converted against the
  384×288 libass canvas using the probed output height. Do not hand-write raw ASS
  values unless you intend to bypass every higher-level field.

# Stage: `audio`

- `audio_enhance` for noise reduction only where a `quality_risk` justified it.
- `audio_mixer` `full_mix` for loudness normalisation: `loudnorm=I=-16:LRA=11:TP=-1.5`.
- Verify with `audio_probe` / ebur128 after the final render.
- No music. No sound effects. The instructor's voice is the entire mix.
- Never replace, re-time or synthesise the voice.

---

# Stage: `compose`

## Encode budget — plan the passes before running any

Each full-duration pass is a re-encode of the whole lesson. Count them first:

| Step | Cost | Notes |
|---|---|---|
| Per-cut segment encode | 1 pass over the kept footage | Unavoidable — frame-accurate cuts; also normalises geometry, 30 fps, yuv420p, sar=1, AAC 48 kHz stereo |
| Concat | **stream-copy** | `-c copy`; free, safe because segments were normalised |
| Overlay pass (all callouts) | 1 pass | Only if on-footage callouts exist; single `filter_complex`, audio copied |
| Final pass (subtitle burn + audio replace) | 1 pass | `_compose` re-encodes only when a subtitle filter or a profile resize/fps is present; otherwise `-c:v copy` |
| Graphic segments (Remotion) | short only | Seconds of material, not minutes |

**Worst case is three full-duration video encodes** (segments, overlays, subtitles).
Reduce it deliberately:

- If there are no on-footage callouts, the overlay pass disappears (two passes).
- If subtitles are not burned, the final pass becomes `-c:v copy` (one pass).
- Keep every intermediate at `crf 18` so generational loss stays small; only the
  final output needs the delivery profile.
- Never chain `_encode` "just to be safe". Each call is another full pass.

Do **not** interpret "FFmpeg spine" as stream-copy at all costs. Frame-accurate
cutting, subtitle burn-in, overlay compositing, scaling and format normalisation all
legitimately require an encode. The goal is *no unnecessary* transcodes, not zero.

## Assembly order

1. Rough cut (from `rough_cut`) — the footage spine.
2. Stitch in the Remotion graphic segments (`video_stitch`; use `auto_normalize`
   only if the geometry genuinely differs).
3. Overlay pass for approved on-footage callouts.
4. Final pass: burn subtitles, attach the levelled audio, apply the delivery profile
   (`YOUTUBE_LANDSCAPE`, 1920×1080 @ 30, crf 18).
5. `composition_validator` before rendering; it fails malformed overlay timing
   before Remotion or FFmpeg is invoked.

## Not gated

`compose` has no gate of its own — everything it renders was approved at G2, G3 and
G4. The output is reviewed at G5.
