# Compose Director — Boiler Social Pipeline

Serves **`assets`**, **`edit`**, **`compose`** and **`qa`**.

## Why this is not `clip-factory/edit-director`

It front-loads the hook unconditionally — "Optimize The First 2-3 Seconds", "no
setup for setup's sake before the hook". Legitimate for general social, unsafe
here: the "setup" is sometimes the premise a technical conclusion depends on, or
the warning that qualifies an instruction. This director keeps the tightening and
adds the constraints that stop it changing meaning.

---

## Runtime Routing (MANDATORY first step)

Read `edit_decisions.render_runtime`. It was locked at `idea` and must not change.

- **`render_runtime="ffmpeg"`** — the default here. `video_compose._render()`
  routes to `_render_via_ffmpeg()` before `_needs_remotion()` is consulted, so the
  clip body never goes through headless Chrome. This is the sanctioned mechanism;
  do not patch `_needs_remotion()`.
- **`render_runtime="remotion"`** — only on an explicit override at `idea`. State
  the cost first.
- **`render_runtime="hyperframes"`** — HyperFrames is available in this repository
  but adds nothing to a caption track plus at most two cards. Surface the
  constraint rather than silently substituting.

Title and CTA cards are rendered separately as short segments and stitched in.
That is not a runtime change — the clip's `render_runtime` stays `"ffmpeg"`.

---

# Stage: `assets`

- **Captions:** slice the **approved** transcript to the clip window and re-time to
  clip-relative zero. Never re-transcribe. Preserve exact technical wording — no
  tightening, no paraphrase, no grammar cleanup. Reuse Workflow 1's `corrections`
  glossary so a fault code spelled correctly in the lesson stays correct here.
- **Title / CTA cards:** only if the brief asked for them. Brand tokens only.
- **Audio:** carried from the parent lesson. No music, no sound effects, no
  synthetic voice. If the parent already contains music, preserve it as-is.

# Stage: `edit`

Produce `edit_decisions` per clip: the cut, the caption spec, overlays, the
`compose_target`, and `render_runtime`/`renderer_family` carried forward.

## Caption spec — canonical contract only

Use the canonical fields (`docs/COMPOSITION_CONTRACTS.md`), post-B10:

| Field | Social value |
|---|---|
| `font_size` | **video pixels** — a 1080×1920 frame wants roughly 56–72 px, larger than the lesson's 40 px. Fix one value per batch. |
| `position` | `bottom-center` (Alignment 2) normally; `top-center` (6) when the source carries burned-in captions at the bottom |
| `vertical_margin` | video pixels from the aligned edge; must clear the platform UI band |
| `color` / `outline_color` / `background` | brand tokens |

**Safe zones (provisional, W2-5):** platform UI covers roughly the bottom 15 % and
top 10 % of a 9:16 frame. On 1920 lines that is ~288 px and ~192 px. These margins
are estimates, not measured against real platform screenshots — record them as
provisional wherever they are used.

**Collision:** if the parent has burned-in captions, check a sampled frame and put
the new captions in the opposite band. Do not stack two caption tracks.

**Word-level emphasis** via `remotion_caption_burn` (`words_per_page`,
`highlight_color`) is **optional**. Use it only when it earns its place; it is
never mandatory, and the clip body still renders through FFmpeg.

## Hook and CTA placement

- The hook may open the clip — but never by cutting away the premise a conclusion
  depends on, and never by separating a warning from its instruction.
- A **type B editorial title** must be visually a title: brand card or label,
  never quotation marks, never attributed to the instructor.
- The **CTA** is a tail card after the teaching content, a static corner mark, or
  description-only. It must never interrupt an explanation, never truncate one to
  fit a duration, and never appear inside a protected segment.

# Stage: `compose`

## Encode budget

| Step | Cost |
|---|---|
| Cut + geometry (crop or pad) to 1080×1920 | 1 pass over the clip |
| Captions / overlays / cards | 1 pass |
| Concat of card + body | stream-copy when geometry matches |

**Two full-clip passes** at 30–90 s each. Keep intermediates at `crf 18`; only the
final carries the delivery profile. Do not chain `_encode` "to be safe" — each call
is another pass.

## One master, three platforms

`YOUTUBE_SHORTS`, `INSTAGRAM_REELS` and `TIKTOK` are all 1080×1920. Render **one**
master; vary only publish metadata. Do not emit three byte-identical files. If a
platform requirement genuinely diverges, add a second render **and record why**.

# Stage: `qa`

Uses `meta/reviewer` plus, per clip:

- ffprobe: 1080×1920, expected duration, H.264, AAC, decodes cleanly
- audio: the instructor's real voice, loudness in spec, no music added
- captions legible, inside the safe band, not colliding with source captions
- framing: the `guaranteed_visible` list from G3 actually holds on sampled frames
- protected segments (if any) present at full length and unaltered
- hook text matches the approved hook exactly; type A still verifies against the transcript
- output SHA-256 computed and recorded
- **parent lesson SHA-256 re-verified** — unchanged since G1

QA findings route back to the owning stage; QA is not its own gate. The final
human decision is G4 at `publish`.
