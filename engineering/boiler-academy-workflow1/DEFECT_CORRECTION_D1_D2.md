# D1 / D2 correction — `lib/source_media_review.py`

**Date:** 2026-08-19
**Branch:** `boiler-academy-workflow1` (created from the accepted hardening HEAD
`f576df36d23fbae96f5297c900c59f3e2f27f249`; the four accepted commits are untouched)
**Tracked files modified:** 1 — `lib/source_media_review.py`
**Committed:** no. **Pushed:** no.

Both defects were found while validating the owner's own Boiler Academy footage.
They matter to Workflow 1 because ingest is what tells the instructor whether a
source is fit to teach from, and because sampled frames are one of the three signals
the dead-time proposal logic depends on.

---

## D1 — video files were probed as if they were audio files

### Root cause (confirmed)

`_probe_video()` tried `audio_probe` first and only ran its own richer ffprobe branch
`if not result["technical_probe"]`:

```python
probe_result = audio_probe.execute({"input_path": str(path)})
if probe_result.success:
    result["technical_probe"] = probe_result.data   # audio-shaped, and truthy
...
if not result["technical_probe"]:                   # never true when audio_probe works
    # ...the ffprobe branch that actually computes resolution/fps/codec
```

`audio_probe` **succeeds** on a video file. Its returned keys are:

```
['audio', 'bit_rate', 'duration_seconds', 'file', 'format_long_name',
 'format_name', 'size_bytes', 'stream_count']
```

No `resolution`, no `width`/`height`, no `fps`, no `codec`, no `audio_codec`. So the
ffprobe branch was unreachable dead code on any machine where `audio_probe` is
available, and two downstream consumers silently misbehaved:

- the low-resolution check reads `probe["resolution"]`, which was `None`, so its
  `w < 720 or h < 480` branch could never fire — **a sub-720p source passed ingest
  with an empty `quality_risks` list**;
- the content summary reads `probe["audio_codec"]`, which was absent, so a file with
  an AAC stereo track was described as **"without audio"**.

### Correction

The smallest change that makes video metadata authoritative. **No new ffprobe parser
was written** — the one that already existed in this module was promoted from dead
fallback to primary, and factored into a shared helper so the audio path uses it too.

1. New `_ffprobe_json(path)` — runs ffprobe once, returns the parsed
   `format`/`streams` payload or `None`. Used by both `_probe_video` and
   `_probe_audio`; there is now exactly one ffprobe parser in the module.
2. New `_safe_number(value, cast, default)` — casts probe fields without raising on
   missing or malformed values.
3. `_probe_video` now treats ffprobe as **authoritative** and `audio_probe` as
   **complementary**: extra audio keys are merged with `setdefault`, so they can only
   *add* fields and can never overwrite one ffprobe established.
4. `technical_probe` for video now always carries `width`, `height`, `resolution`,
   `fps`, `codec`, `has_audio`, `audio_codec`, `sample_rate`, `channels`,
   `duration_seconds`, `file_size_bytes`, `bitrate_kbps`. The artifact schema leaves
   `technical_probe` open, so `width` / `height` / `has_audio` needed no schema change.
5. Quality-risk logic now reads the integer `width`/`height` instead of parsing a
   string that was `None`.
6. If ffprobe genuinely cannot run, the review says so — a
   `"Could not probe video metadata (ffprobe unavailable or failed)"` risk — instead
   of presenting audio-shaped data as though it were a video probe.

Audio-only inputs keep their existing behaviour. Video-without-audio reports correct
video metadata, `has_audio: false`, and does not fail.

### Deliberately not changed

The low-resolution threshold itself (`w < 720 or h < 480`) is pre-existing shared
behaviour and was left alone. It fires correctly for the real 848×478 case. Note it
would not fire for, say, 960×540 — a sub-HD source that is still above both bounds.
That is a threshold policy question for the whole repository, not part of this
defect, and it is listed as a follow-up. Workflow 1's ingest-director instructs the
agent to record sub-1080p sources as a risk in its own right, and it now has correct
dimensions to do that with.

No "no audio stream" quality risk was added either: silent stock b-roll is legitimate
and common, so flagging every silent clip would be noise. `has_audio` is exposed in
`technical_probe` and stated in `content_summary`, which is what a caller needs.

---

## D2 — frame sampling never worked, and then pointed at the wrong file

### Root cause (confirmed) — three separate faults

1. **Missing required input.** `frame_sampler.input_schema["required"]` is
   `["input_path", "strategy"]`. `_probe_video` passed `input_path`, `timestamps`
   and `output_dir` only. `execute()` does `strategy = inputs["strategy"]` →
   `KeyError: 'strategy'`, caught by the caller's bare `except` and logged as a
   warning. `representative_frames` was left `[]` with no trace in the artifact.
2. **Wrong result key.** The caller read `sample_result.data.get("frame_paths", [])`.
   `frame_sampler` returns `data["frames"]` — a list of
   `{"path", "timestamp_seconds", "index"}` dicts. Even with a valid `strategy`, the
   list would still have come back empty.
3. **Shared output directory** (found during the owned-footage recheck). Every file
   sampled into `path.parent / ".source_review_frames"`, and `frame_sampler` names
   its output `frame_%04d`. Two videos in one folder therefore **overwrote each
   other**, and the first file's `representative_frames` pointed at the second
   file's stills. Observed directly on the owner's two clips — both entries listed
   the identical four paths. Multi-clip ingest from a single shoot folder is the
   normal case for a lesson, so this had to be fixed with the rest.

### Strategy selected: `"timestamps"`

`frame_sampler`'s enum is `["interval", "count", "timestamps", "scene_guided"]`.
`"timestamps"` is canonical here rather than invented, because:

- the call site **already computed and passed `timestamps`** via the module's own
  `_sample_timestamps(duration, count=4)` helper — the strategy was implied by the
  existing payload, and the only thing missing was naming it;
- `_sample_timestamps` spaces four samples evenly across the real duration, so
  coverage scales with the source without extracting more frames for a longer clip —
  four frames whether the source is 35 seconds or 40 minutes;
- duration-varying behaviour therefore uses the module's existing semantics rather
  than a new algorithm;
- `interval` and `count` would extract an unbounded or duration-dependent number of
  frames, and `scene_guided` needs a scene list this stage does not have.

### Correction

- `"strategy": "timestamps"` is now passed, alongside the timestamps the call site
  already computed.
- The result is read from `data["frames"]` and mapped to `f["path"]`, matching the
  schema's `array of string`.
- Output goes to a **per-file subdirectory**,
  `path.parent / ".source_review_frames" / f"{stem}_{ext}"`, so clips in the same
  folder cannot overwrite one another.
- Failure is now **visible**, never silent:
  - `success=False` → `"Frame sampling failed: <error>"` in `quality_risks`
  - an exception → same, with the exception text
  - success but zero frames → `"Frame sampling returned no frames"`
  - an empty list is now only possible when the sampler genuinely returned nothing,
    when no sampler is registered, or when a real failure was recorded alongside it.

---

## Tests

`tests/lib/test_source_media_review_probe.py` — 15 tests, media generated
programmatically with ffmpeg `lavfi` in `tmp_path`, matching the pattern in
`tests/qa/test_06_video_stitch.py`. No binary fixtures were added, and no real owned
file is referenced.

| Test | Covers |
|---|---|
| `test_video_with_audio_reports_full_video_and_audio_metadata` | D1 — 1920×1080, 30 fps, h264, aac, 48 kHz, 2ch |
| `test_video_without_audio_keeps_video_metadata_and_reports_audio_absent` | D1 — silent video is not a failure |
| `test_audio_presence_is_not_falsely_reported_absent` | D1 — the exact "without audio" symptom |
| `test_sub_720p_video_raises_low_resolution_risk` | D1 — 640×360 raises the risk, and it reaches `planning_implications` |
| `test_1080p_video_gets_no_low_resolution_risk` | D1 — no false positive |
| `test_audio_only_input_still_supported` | D1 — existing audio behaviour preserved |
| `test_probe_never_reports_none_resolution_for_a_real_video` | D1 — the precise regression, across four shapes |
| `test_ffprobe_unavailable_is_reported_rather_than_faked` | D1 — degradation is stated, not faked |
| `test_frame_sampler_is_invoked_with_a_schema_valid_strategy` | D2 — records the real call and validates it against the tool's own `input_schema` |
| `test_representative_frames_are_returned_for_a_normal_video` | D2 — frames exist on disk and are path strings |
| `test_sampler_failure_is_surfaced_not_swallowed` | D2 — `success=False` becomes a visible risk |
| `test_review_does_not_crash_when_sampling_raises` | D2 — exception path, probe unaffected |
| `test_missing_sampler_leaves_review_usable` | D2 — no sampler registered is not an error |
| `test_frames_from_different_videos_do_not_collide` | D2 — per-file output dirs |
| `test_no_source_media_still_produces_valid_empty_artifact` | existing contract unchanged |

Every test that builds an artifact also runs `validate_artifact("source_media_review", …)`.

**Results:** 15 passed. With the pre-existing `tests/lib/test_source_media_review_empty.py`: 17 passed.

## Full validation

| Check | Result |
|---|---|
| Full repository suite | **1570 passed, 12 skipped, 0 failed** (394 s) |
| Collection delta | 1581 collected vs 1566 without the new file — **exactly +15**, all new tests |
| `git diff --check` | clean |
| Pipeline manifests | 14 loaded; only `screen-demo` fails (pre-existing D3, untouched) |
| Playbooks | only `anime-ghibli.yaml` invalid (pre-existing F1); `boiler-academy.yaml` valid |
| `boiler-lesson` skill references | 10/10 resolve |
| TypeScript | not run — no `.ts`/`.tsx` file was touched |

The recorded pre-change baseline was 1553 passed / 12 skipped. This tree collects
1566 tests before the new file, i.e. one more than that record accounts for; the
delta attributable to this work is exactly the 15 new tests, and there are zero
failures either way.

---

## Owned-footage recheck (read-only)

Re-run against the owner's two real files. Neither file was edited or transcoded —
sizes and May timestamps are unchanged.

| | `F.L.A.M.E. Metode.mp4` | `Welcome to Boiler Academy .mp4` |
|---|---|---|
| **resolution — before** | `None` ("at unknown") | `None` ("at unknown") |
| **resolution — after** | **1920×1080** | **848×478** |
| fps / codec — after | 30.3 / h264 | 60.0 / h264 |
| **audio — before** | "without audio" | **"without audio"** (wrong) |
| **audio — after** | `has_audio: false`, codec `""` (correct) | **`has_audio: true`, aac, 48 kHz, 2ch** |
| **quality_risks — before** | `[]` | `[]` |
| **quality_risks — after** | `[]` (1080p, correct) | **`Low resolution (848x478) — may appear pixelated in final output`** |
| **representative frames — before** | 0 (swallowed KeyError) | 0 (swallowed KeyError) |
| **representative frames — after** | 4 | 4, and no longer colliding |

`planning_implications` now carries the low-resolution risk up to the planning layer,
where before it was invisible.

**Housekeeping:** running the review writes sample frames next to the source file. On
the owner's OneDrive-synced folder that created a `.source_review_frames` directory,
which was **removed afterwards** — the folder is exactly as found. That the review
writes into the user's media directory rather than the project workspace is recorded
as a follow-up; it was not changed here.

---

## Dead-time safety connection

All three signal families the Workflow 1 fusion rule needs are obtainable, verified
against the real file (frames written to scratch, owner folder untouched):

```
SIGNAL audio_silence:       ok=True   silence_segments=0
SIGNAL visual_scene_change: ok=True   scenes=3
SIGNAL sampled_frames:      ok=True   frames=4
SIGNAL transcript_gaps:     ok=True   gaps=3
```

Under the Phase 6 rule this still yields **zero cut proposals** on this footage —
three transcript gaps with no corroborating audio-silence signal are `insufficient`,
so they are recorded as observations only. No destructive trimming was implemented,
and G3 was not run or approved. The correction restores the evidence needed to
propose cuts safely; it does not propose or apply any.

---

## Follow-ups (not actioned)

| # | Item |
|---|---|
| B3 | `pipeline_defs/screen-demo.yaml` — `'production_modes' was unexpected`. Pre-existing, unrelated, **untouched by instruction**. |
| B6 | `_probe_video` writes sample frames into the *source* directory rather than the project workspace. On synced folders (OneDrive/Dropbox) that pushes junk to the cloud. Should take an output root from `context["project_dir"]`. |
| B7 | Low-resolution threshold `w < 720 or h < 480` does not flag sub-HD sources such as 960×540. Repository-wide policy question. |
| B8 | `_transcribe_if_available` uses the default `base` model and is not configurable; it also raised `tuple index out of range` on the audio-less file (handled, logged). Not on the Workflow 1 path — the pipeline's `transcribe` stage calls `transcriber` directly with `large-v3`. |
| B9 | CUDA runtime libraries (`cublas64_12.dll`, cuDNN 9) absent, so faster-whisper runs on CPU. Non-blocking optimisation; **no CUDA packages installed** by instruction. Transcription config for Validation #1 stays faster-whisper 1.2.1 / `large-v3` / CPU / `int8`. |
