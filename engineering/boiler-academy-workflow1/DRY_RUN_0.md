# Dry Run 0 — real-footage pipeline smoke test: **STOPPED AT SOURCE MISMATCH**

**Date:** 2026-08-19
**Branch:** `boiler-academy-workflow1` (unchanged). Nothing committed, nothing pushed.
**Project workspace:** `projects/boiler-academy-dryrun-00/`

## Verdict

**The supplied source cannot support the smoke test: its audio track is digitally
silent.** Every *stated* characteristic matched, but the audio stream — although
present as AAC stereo 48 kHz — carries no signal at any point:

```
ffmpeg volumedetect over the full 29.93 s:
  mean_volume: -91.0 dB
  max_volume:  -91.0 dB      ← the maximum anywhere in the file
```

−91 dB is the encoder noise floor. There is no speech, no instructor voice, no
audible content. Whisper `large-v3` confirmed independently: VAD found **zero
speech segments and zero words** in the entire file.

The screen recording almost certainly captured **no system/microphone audio** —
the embedded "Welcome to Boiler Academy — Start Here First" video is *visibly
playing* (its own burned-in captions advance), but its sound never reached the
recording.

Per the standing rules — no fabricated transcript, no fabricated captions, no
synthetic narration — production stages were **not** attempted. Six of the sixteen
smoke-test purposes (transcription, word timestamps, honest structure from speech,
voice preservation, captions, audio processing) are unprovable on silence, and
composing a caption-less, voice-less video would have proven nothing the earlier
validation had not already proven.

## Source identification

| | |
|---|---|
| Path used | `C:\Users\farha\Downloads\fallback (1).mp4` |
| Baseline sha256 | `56933ecb23d0d440f13df5a419d9f6e23fcfc1b8274b8f782bdc0d75cc1b00db` |
| Size / mtime | 507,441 bytes / 2026-08-19 19:38:56 (mtime 1787164736) |
| Stated characteristics | duration ≈29.93 s ✓ · landscape ✓ · 1920×888 ✓ · 30 fps ✓ · H.264 ✓ · AAC stereo ✓ · 48 kHz ✓ |
| Unstated, decisive property | **audio content: digital silence (−91 dB throughout)** |

A second file, `Downloads\fallback.mp4` (2,645,503 bytes), was checked for
completeness: 480×848 **portrait**, 16.42 s, ~31.6 fps, 44.1 kHz — it does **not**
match the stated characteristics and was not used. Its audio does carry signal
(max −31.0 dB, quiet), which suggests the export/recording path that produced
`fallback (1).mp4` is where the audio was lost.

## What WAS proven before the stop (all read-only, all clean)

| Purpose | Result |
|---|---|
| 1. Read-only owned-video ingest | **PASS** — `review_source_media` with `project_dir=projects/boiler-academy-dryrun-00`; schema-valid artifact |
| 2. Correct video/audio metadata | **PASS** — 1920×888, 30.0 fps, h264, `has_audio: true`, aac, 48 kHz, 2 ch, 29.93 s, 135.6 kbps (the D1 fix reporting a non-1080 geometry and stream presence correctly) |
| 3. Representative frames | **PASS** — 4 real frames in `artifacts/source_review_frames/fallback (1)_ffab8bf69e/`, inside the workspace (B6), none beside the source |
| 6. Silence/audio evidence | **PASS, decisively** — volumedetect + whisper VAD agree: the whole file is silence. The evidence layer *correctly detected* the defect that stops the run |
| 7. Visual-change evidence | **PASS (from frames)** — 4 samples show a near-static platform view; consistent with the 135 kbps bitrate. Correctly NOT treated as a reason to cut |
| 16. Source byte/mtime integrity | **PASS** — sha256/size/mtime identical after every read; zero new entries in `Downloads\` (transcript side-file landed in the workspace per B6) |
| Editing policy honoured | No cut proposed, no fabricated pause, no pattern-interrupt logic; the stable screen view was treated as content, not as a problem |

Frame content, described from observation: the Boiler Academy Learning Hub
community page ("Welcome to Boiler Academy — Start Here First" post), with the
instructor video embedded mid-page, playing, with its own burned-in captions at the
bottom of the frame. (Had the run continued, Dry Run 0 captions would have used
canonical `position: top-center` to avoid stacking on the source's own captions —
noted for the re-run.)

## Purposes that remain unproven (blocked by the silent track)

4 (large-v3 transcription of real speech), 5 (word timestamps), 9 (structure derived
from the transcript), 10 (voice preservation), 12 (captions), 13 (audio processing),
and consequently 11/14/15 (composition stages) were not attempted — deliberately.

## Incidental observation (no action taken)

The transcriber reported `device: cuda` with no fallback on this file. That is an
artefact of the zero-speech input: with VAD returning no segments, the GPU encode
step never executes, so the missing cuBLAS libraries were never touched. CUDA
status is **unchanged** (still unusable for real transcription — B9); config for
Validation #1 remains `large-v3` / CPU / `int8`.

## What the owner needs to supply for the Dry Run 0 re-run

One of:

1. **Re-export/re-record the same screen capture with audio enabled** (system audio
   for the embedded video, or microphone if narrating live) — same characteristics
   are fine (1920×888, 30 fps); the audio track just has to carry the sound; or
2. **The underlying instructor video itself** with its real audio track (the
   "Welcome to Boiler Academy — Start Here First" source file).

Quick self-check before handing it over:

```
ffmpeg -i "<file>" -af volumedetect -f null -
```

`max_volume` should be well above −60 dB (typical speech peaks −20…−3 dB). If it
reads ≈−91 dB, the export captured no audio.

## State

- Branch `boiler-academy-workflow1`; tracked modifications still only
  `lib/source_media_review.py`; nothing committed or pushed; `main` and the
  upstream PR untouched.
- Workspace contents: `artifacts/source_baseline.json`,
  `artifacts/source_media_review.json`, 4 frames, one (empty) transcript side-file,
  `project.json`, `events.jsonl` — all inside
  `projects/boiler-academy-dryrun-00/` (gitignored).
- `Downloads\` is exactly as found; both fallback files byte-identical to their
  baselines.
