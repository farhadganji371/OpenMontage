# Long-form performance contract — Boiler Lesson pipeline

**Owner Decision B**: FFmpeg spine, Remotion only for short graphic assets, one
controlled final encode where practical — and explicitly **not** "stream-copy at all
costs".

No benchmark figure in this document is invented. Every number is either measured on
this machine (and labelled as such) or is a structural property of the code, read
from the source.

---

## 1. Correction to the accepted design

`engineering/boiler-academy-workflow1/DESIGN.md` §1.4 named
`video_compose._needs_remotion()` as the dominant long-form risk, on the grounds that
it returns `True` for every cut when Remotion is available. That is true of the
function, but it is **not** how the render path behaves.

`VideoCompose._render()` checks `render_runtime` first:

```python
if render_runtime == "hyperframes":  return self._render_via_hyperframes(...)
if render_runtime == "ffmpeg":
    # Caller explicitly asked for FFmpeg — don't auto-upgrade to Remotion.
    return self._render_via_ffmpeg(...)
# --- Explicit Remotion path (render_runtime == 'remotion') ---
if self._needs_remotion(resolved_cuts): ...
```

`_needs_remotion()` is only consulted **inside** the Remotion branch. Setting
`edit_decisions.render_runtime = "ffmpeg"` bypasses it entirely.

### Proven, not assumed

With Remotion available (`_remotion_available() == True`), a render with
`render_runtime="ffmpeg"`:

```
remotion engine available: True
success: True
routing -> _render_via_ffmpeg calls: 1 | _remotion_render calls: 0
output exists: True (641,572 bytes)
elapsed_s: 2.01      # 4.0 s of 1920x1080 source, single cut, default crf 23
```

`_remotion_render` was never called. **No change to `_needs_remotion()` is required
or permitted for this pipeline** — pipeline-specific routing is sufficient, exactly
as Owner Decision B asks.

### Governance side-finding

`_pre_compose_validation` blocks the render outright when
`edit_decisions.renderer_family` is absent ("renderer_family must be set at proposal
stage and locked before compose"). `explainer-teacher` is the correct family for a
lesson. This is now recorded in the idea-director; it is a required part of locking
the plan at G1.

---

## 2. Where stream-copy is safe, and where an encode is unavoidable

| Operation | Copy or encode | Why |
|---|---|---|
| Per-cut segment extraction (`_compose` step 1) | **ENCODE — unavoidable** | `-c copy` snaps to keyframes and cannot cut on an arbitrary frame; with sparse GOPs a stream-copied segment can be materially longer than requested. The same pass also normalises to the target geometry, 30 fps, `yuv420p`, `setsar=1`, and AAC 48 kHz stereo (synthesising silence for clips with no audio stream). |
| Concat of segments (`_compose` step 2) | **COPY — safe** | `-f concat -c copy`. Safe *because* step 1 normalised every segment; the concat demuxer requires identical codec/resolution/fps/pix_fmt/sar. |
| Overlay compositing (`_overlay`) | **ENCODE** | Pixels change. All overlays are built into one `filter_complex`, so the whole callout set costs **one** pass, with `-c:a copy`. |
| Subtitle burn-in | **ENCODE** | libass writes into the frame. `_compose` sets `needs_reencode = bool(vfilters) or bool(profile_flags)`. |
| Audio replacement only | **video COPY**, audio encode | With no subtitle filter and no profile flags, `_compose` emits `-c:v copy` and re-encodes only the audio to AAC. |
| Profile resize / fps change | **ENCODE** | `-s` and `-r` are incompatible with `-c:v copy` — the code checks this explicitly before choosing. |
| `video_stitch` of compatible clips | **COPY** | `-c:v copy` unless `auto_normalize` is needed. |
| `video_trimmer` concat | **COPY** where compatible | Same constraint as the concat demuxer. |
| Remotion graphic segments | **ENCODE**, but short | Seconds of material, not minutes. |

**Minimum passes over the full lesson duration**

| What the lesson needs | Full-duration video encodes |
|---|---|
| Cuts only, soft/no subtitles, no on-footage callouts | **1** (segments) + copy concat |
| Cuts + burned subtitles | **2** |
| Cuts + on-footage callouts + burned subtitles | **3** (worst case) |

Reduce deliberately: keep intermediates at `crf 18` so generational loss stays
small, put every callout into the single overlay pass, and never call `_encode`
"just to be safe" — each call is another full pass.

---

## 3. What scales with duration

**Linear in lesson duration** (cost ∝ minutes of footage):

- transcription (measured 0.42× real time, `large-v3` CPU `int8`)
- silence detection, scene detection, audio energy analysis
- every full-duration FFmpeg encode pass
- ffprobe/QA passes, subtitle generation
- disk consumed by intermediates

**Linear in frame count** (much steeper — this is the one to avoid):

- a Remotion/headless-Chrome render of the timeline. Measured on this machine during
  the earlier validation: **0.108 s/frame** (882 frames in ≈95 s). At 30 fps that is
  ≈3.2× real time, so a 40-minute lesson would be ≈2.2 hours *plus* a full re-encode
  of the instructor's footage. This pipeline routes around it.

**Roughly constant** (independent of duration):

- Remotion bundling for the graphic segments
- model load (one-off per process, ≈63 s cold for `large-v3`, cached thereafter)
- playbook/schema/validation work

**Scales with the number of cuts, not duration:**

- ffmpeg process spawns in step 1 (one per cut). A lesson with 400 tiny cuts pays
  hundreds of process startups — another reason the pipeline proposes few, meaningful
  cuts rather than micro-trimming.

---

## 4. Production path by lesson length

Structural expectations, not invented timings. "Spine passes" is the count from §2.

| Lesson | Frames @30 fps | Transcription (0.42× measured) | Spine passes | Remotion | Notes |
|---|---|---|---|---|---|
| 5 min | 9,000 | ≈2 min | 1–3 | short cards only | Comfortable. Good size for Validation #1. |
| 10 min | 18,000 | ≈4 min | 1–3 | short cards only | Comfortable. |
| 20 min | 36,000 | ≈8 min | 1–3 | short cards only | Watch disk; keep one working master, not one per stage. |
| 40 min | 72,000 | ≈17 min | 1–3 | short cards only | Practical on the FFmpeg spine. The **same lesson through Remotion would be ≈2.2 h** at the measured 0.108 s/frame — the routing decision is worth roughly two hours here. |

Encode wall-clock is not tabulated because it depends on `crf`, `preset`, source
resolution and CPU load, and only one short measurement exists (4.0 s of 1080p in
2.01 s at crf 23/medium, including process startup). Measure it on the first real
lesson rather than extrapolating from that.

---

## 5. Disk intermediates

Per lesson, at 1080p:

| Artefact | Lives where | Notes |
|---|---|---|
| Source files | owner's own storage | **never modified** |
| Per-cut segments | `<render dir>/.compose_tmp/seg_*.mp4` | deleted by `_compose`'s `finally` block |
| `concat.mp4` | `.compose_tmp/` | deleted with the segments |
| Rough cut | `assets/video/` | keep — G3 evidence |
| Overlay master | `assets/video/` | keep until QA passes |
| Final render | `renders/` | the deliverable |
| Transcripts / subtitles | `artifacts/` | small |
| Remotion graphic segments | `assets/video/graphics/` | seconds each |
| Whisper model cache | `~/.cache/huggingface/hub` | ~2.9 GB for `large-v3`, shared across all lessons |

Budget roughly **3–4 copies of the lesson at delivery bitrate** during a run. At
1080p crf 18 that is single-digit GB for a 40-minute lesson. The temp directory is
cleaned automatically; the kept masters are not, and should be pruned after G6.

---

## 6. Memory pressure points

| Point | Pressure | Mitigation |
|---|---|---|
| `large-v3` on CPU `int8` | ~1–2 GB resident during transcription | Fine in 15.7 GB. Transcribe files sequentially, not in parallel. |
| Headless Chrome (Remotion) | grows with frame count and concurrency | Avoided for the timeline; graphic segments are seconds long. |
| FFmpeg filter graphs | modest, bounded per pass | A very large overlay set makes one long `filter_complex` — split into two passes if it becomes unwieldy, accepting the extra encode. |
| Whole-transcript handling | word timestamps for 40 min is a large JSON | Keep on disk, load per chapter rather than holding everything in memory. |

## 7. Duplicate-encoding traps to avoid

1. Calling `_encode` after `_compose` to "apply the profile" — pass `profile` to
   `_compose` instead, so the resize happens in the pass that was already encoding.
2. Burning subtitles as a separate `burn_subtitles` call after composing — supply
   `subtitle_path` to the same `_compose` call.
3. Running the overlay pass before the cut, on the full untrimmed source — always
   overlay after the rough cut, so no removed footage is ever encoded.
4. Letting `video_stitch` re-encode with `auto_normalize` when the clips already
   match — run its `validate` operation first.
5. Rendering graphic segments at a different geometry from the spine, forcing a
   normalisation pass at stitch time.
