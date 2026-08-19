# Ingest Director — Boiler Lesson Pipeline

Serves two stages: **`ingest`** and **`transcribe`**.

## Why this is not one of the existing directors

No existing pipeline has an ingest stage. `hybrid` and `talking-head` treat
`source_media_review` as an *optional input produced elsewhere*, and neither has a
stage that owns local speech-to-text policy. Boiler Academy needs both to be first
class, because every downstream decision (chapters, cut proposals, callout
provenance, captions) is derived from the transcript.

---

## Stage: `ingest`

### Purpose

Inspect the approved source files and record what they actually contain. No editing,
no trimming, no transcoding.

### How

Use `lib/source_media_review.review_source_media()`. It probes each file with
ffprobe (authoritative) plus `audio_probe` (complementary), samples representative
frames with `frame_sampler`, and produces a schema-valid `source_media_review`
artifact.

**Always pass the project workspace** in the context:

```python
review_source_media(files, {"pipeline_type": "boiler-lesson",
                            "project_dir": str(project_dir)})
```

Source media directories are READ-ONLY input. Generated evidence (representative
frames, transcript side-files) is written under `<project_dir>/artifacts/` —
never beside the source. Without `project_dir` the review still probes correctly
but SKIPS frame extraction with an explicit quality-risk warning, so an ingest
run without a workspace loses the visual-change evidence the dead-time proposals
need. Do not "fix" that by pointing `project_dir` at the recording folder.

`schemas/artifacts/source_media_review.schema.json` requires `reviewed: true` per
file, and `meta/reviewer` treats a `source_media_review` with an empty
`technical_probe` as a **CRITICAL** finding — the file must genuinely be inspected,
never assumed.

### Record honestly

For each file fill in:

- `technical_probe` — duration, resolution, fps, codec, audio codec, sample rate,
  channels, size, bitrate
- `content_summary` — what is on screen, described from the sampled frames
- `quality_risks` — **be specific and unflattering**: no audio stream, mono audio,
  clipping, wind noise, out of focus, sub-1080p, variable frame rate, rolling
  shutter, the component obscured by the instructor's body
- `usable_for` — hero lesson footage, close-up insert, unusable

`planning_implications` must state anything that changes the plan: mixed frame
rates, a clip with no audio, a resolution below the 1920×1080 target.

### Format compatibility

Check across files: resolution, fps, pixel format, audio sample rate and channels.
`video_stitch` has a `validate` operation for exactly this. If they differ, say so —
`video_compose._compose()` normalises every segment to the target geometry and 30 fps
anyway, but a 60 fps demonstration resampled to 30 fps loses motion detail the
instructor may care about. That is a decision for the human, not a silent conversion.

### Sub-1080p sources

If a source is below 1920×1080, upscaling will look soft. Record it as a quality
risk. Do not silently upscale and present the result as a 1080p lesson.

---

## Stage: `transcribe`

### Purpose

Produce a word-timestamped transcript of the instructor's real speech. This is the
backbone of the whole pipeline.

### Tool

`transcriber` (faster-whisper / CTranslate2). Local, offline, free. No cloud STT, no
API key, no paid provider — ever, on this pipeline.

Call it per source file:

```python
transcriber.execute({
    "input_path": "<source file>",
    "model_size": "large-v3",
    "language": "en",
    "output_dir": "<project>/artifacts/transcripts",
})
```

**Skip any source whose `source_media_review` recorded `has_audio: false`.**
`transcriber.execute()` does not fail gracefully on a file with no audio stream —
it raises `IndexError: tuple index out of range` out of the PyAV demuxer rather than
returning a failed `ToolResult` (recorded as B11). Read `has_audio` from the ingest
artifact and transcribe only the files that have a track. A silent clip is a normal
part of a shoot, not an error — record it as having no transcript and carry on.

The tool already sets `word_timestamps=True` and `vad_filter=True`, probes CUDA via
CTranslate2, and falls back to CPU `int8` if the CUDA runtime libraries are missing —
recording the reason in `gpu_fallback_reason`. Do not modify the tool to change this
behaviour, and do not "fix" an availability check.

### Model policy

- **`large-v3`** is the default for this pipeline. Technical speech is full of
  component names, fault codes and manufacturer terms; accuracy matters more than
  speed, and the measured cost is acceptable (see the long-form performance record).
- Drop to `medium` only if the machine cannot hold `large-v3`, and record why.
- Never drop below `medium` for a real lesson. A misheard fault code is a safety
  problem, not a typo.

### Glossary corrections

`subtitle_gen` accepts a corrections map. Build a Boiler Academy glossary of terms
whisper reliably mangles (manufacturer names, model numbers, fault codes,
component names) and apply it at the captions stage. Corrections may only fix
**transcription errors** — they may never change what the instructor said.

### Output

Store per-file transcripts under `artifacts/transcripts/` and register them in the
`asset_manifest`. Record in the artifact metadata: `faster_whisper` version, model,
device, compute type, and the fallback reason if any.

### Not gated

`transcribe` is deterministic and non-destructive. It runs without a human gate. Its
*output* is reviewed at G2, where the lesson structure derived from it is approved.
