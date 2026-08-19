# Phase 8 — 60–90 second dry run: **NOT COMPLETED — READY FOR FOOTAGE**

**Date:** 2026-08-19
**Result:** the mechanical chain is proven on real owned Boiler Academy media, but the
dry run **cannot be completed** because no technical *lesson* recording exists
locally. Nothing was substituted to make it pass.

---

## 1. Owned Boiler Academy media found

Searched the owner's Boiler Academy material at
`OneDrive/Farhad Business Hub/02 Boiler Academy/`. That folder holds brand assets,
app-store screenshots, five manufacturer fault-finding guides, a Premiere project
(`Boiler Academy.PRV`) and a large number of Premiere `.cfa`/`.pek` peak files — but
a recursive search for video files returns exactly **two**:

| File | Duration | Resolution | fps | Audio | What it is |
|---|---|---|---|---|---|
| `F.L.A.M.E. Metode.mp4` | 35.1 s | 1920×1080 | ~30.3 | **none — no audio stream at all** | Silent motion piece |
| `Welcome to Boiler Academy .mp4` | 189.5 s | **848×478** | 60 | AAC 48 kHz stereo | Course welcome / introduction to camera |

The `.cfa`/`.pek` files are Premiere Pro cache artefacts. They are not media and
cannot be used as source.

## 2. Why neither file supports the dry run

The dry run was required to prove, among other things, *one protected continuous
segment* and *one approved-style technical callout*.

**`F.L.A.M.E. Metode.mp4`** has no audio stream. There is nothing to transcribe, so
no chapters, no cut proposals, no captions, and no way to demonstrate that the
instructor's real voice is retained.

**`Welcome to Boiler Academy .mp4`** was transcribed in full (see §3). It is an
introduction to the course — what the Academy teaches, why fault-finding is taught
this way, and what the F.L.A.M.E. acronym stands for. It contains:

- no measurement or reading
- no appliance, component or tool on screen being demonstrated
- no gas or electrical test
- no fault diagnosis on real equipment
- therefore **no protected technical segment and no technical value to call out**

Marking a protected segment or authoring a technical callout on this footage would
mean inventing the technical content — precisely what
`skills/creative/technical-training.md` exists to prevent. It was not done.

It is also **848×478**, below the 1920×1080 target, so a "1080p output" from it would
be an upscale rather than a real proof of the delivery format.

Per the standing instruction, no internet footage and no AI-generated footage was
substituted.

---

## 3. What *was* proven, on real owned footage

### Local transcription — PASS

`transcriber`, `large-v3`, `cpu`/`int8`, on `Welcome to Boiler Academy .mp4`:

```
success True | device cpu int8 | model large-v3
audio 184.4 s | wall 121.2 s (incl. in-process model load) | 26 segments | 326 word timestamps
```

Accuracy on domain vocabulary is good — it recovered "F.L.A.M.E.", "fault codes",
"power flushing", "heating controls", "Fault Identification, Logical Analysis,
Assessment of the Components, Methodical Repair Planning and Execution and Testing".

The instructor's own voice is the only audio; no TTS tool was invoked at any point.

### Dead-time signal fusion — PASS (and correctly refused to propose)

Real signals gathered from the same file:

| Signal | Tool | Result |
|---|---|---|
| Audio silence | `silence_cutter` `mode="mark"`, −35 dB, ≥0.8 s | **0 segments** |
| Visual change | `scene_detect` `method="content"` | 3 scenes |
| Transcript gaps ≥0.8 s | word timestamps | **3** (92.50→93.50, 144.46→145.42, 152.28→153.48) |

Under the Phase 6 rule this yields **three `insufficient` observations and zero cut
proposals** — one signal only, so nothing is proposed and nothing is cut. That is the
correct conservative outcome on continuously-narrated footage, and it demonstrates
the logic does not manufacture candidates to look productive.

No destructive operation ran. `mode="mark"` was the only silence mode used.

### FFmpeg routing — PASS

Proven separately (see `LONG_FORM_PERFORMANCE.md` §1): with Remotion available,
`render_runtime="ffmpeg"` routed to `_render_via_ffmpeg` and `_remotion_render` was
never called. No source change was needed.

### Not proven

| Requirement | Status |
|---|---|
| Local video ingest → faithful `source_media_review` | **BLOCKED** — pre-existing defects, §4 |
| Chapter / lesson metadata | not attempted — G1/G2 not run, and the welcome video is not a lesson |
| One proposed dead-time cut | **not possible** — the footage genuinely contains none |
| One protected continuous segment | **not possible** — no technical segment exists in this footage |
| One approved-style callout | **not possible** — no technical fact to cite; inventing one is forbidden |
| Subtitles / audio processing / final composition / 1920×1080 | deferred — they depend on an approved cut, and G3 has not been run |

**G3 was not run and was not bypassed.** No destructive edit was performed on any
file. The source media is untouched.

---

## 4. Two pre-existing defects found in `lib/source_media_review.py`

These are **not caused by this work** and were **not fixed** — shared source is out of
scope for this phase. They affect every pipeline that ingests source footage.

### D1 — video files get an audio-shaped probe; `resolution` and `fps` are never populated

`_probe_video()` calls `audio_probe` first and only falls back to its own richer
ffprobe branch `if not result["technical_probe"]`. `audio_probe` **succeeds** on a
video file and returns:

```
['audio', 'bit_rate', 'duration_seconds', 'file', 'format_long_name',
 'format_name', 'size_bytes', 'stream_count']
```

— no `resolution`, no `fps`, no `codec`. Because it succeeded, the ffprobe branch
that *does* compute those fields is dead code for any machine with `audio_probe`
available.

Observed consequences on the real files:

```
- F.L.A.M.E. Metode.mp4        | reviewed True | resolution None | 35.112 s | risks: []
- Welcome to Boiler Academy.mp4| reviewed True | resolution None | 189.517 s | risks: []
summary: "... 35.1s at unknown, without audio; ... 189.5s at unknown, without audio"
```

Two things are wrong and both matter:

1. The summary says **"without audio"** for a file that carries an AAC stereo track.
2. `quality_risks` is **empty for an 848×478 file**. The low-resolution check reads
   `probe["resolution"]`, which is `None`, so the `< 720×480` branch can never fire.
   A sub-target source passes ingest silently — exactly the risk the Boiler Academy
   ingest stage is supposed to surface.

This also sits awkwardly against `meta/reviewer`, which treats an *empty*
`technical_probe` as CRITICAL. Here the probe is populated but wrong, so the
tripwire does not fire.

### D2 — `frame_sampler` is always called with a missing required input

```
frame_sampler failed for …: 'strategy'
```

`frame_sampler.input_schema["required"] == ["input_path", "strategy"]`, but
`_probe_video()` passes only `input_path`, `timestamps` and `output_dir`. The
`KeyError` is caught and logged as a warning, so `representative_frames` is silently
**always empty** and no `content_summary` can be derived from real frames.

### Also observed

`_transcribe_if_available()` raised `tuple index out of range` on the audio-less
file (handled, logged), and it transcribes with the default `base` model rather than
a configurable one — so a caller who wants `large-v3` accuracy at ingest cannot ask
for it.

**Recommendation:** fix D1 and D2 as a separate, owner-approved change with their own
tests. They are small and well-understood, but they are shared behaviour, and this
phase was scoped to additive files only.

---

## 5. Exact footage required from the owner

To run the 60–90 s dry run, one clip is enough:

- **60–90 seconds**, from a real Boiler Academy lesson recording
- **1920×1080 or higher**, 25/30/50/60 fps (state which)
- **with the instructor's recorded audio** on the clip
- containing **one continuous technical moment** — a measurement, a gas or electrical
  test, or a component demonstration — that must not be trimmed
- ideally also containing **one piece of genuine dead time** — a fumble, a
  repositioning, a restart
- plus, in writing, the technical facts that should appear as callouts (value, unit,
  component name) so provenance can be `instructor_note`

To run **Validation #1** afterwards:

- **5–10 minutes** of real lesson footage, 2–3 clips: one talking-to-camera segment,
  one component close-up, one measurement/diagnostic moment
- the same audio and resolution requirements
- a note of which segments are protected and why
- any manufacturer/model detail that should appear on screen, in writing

Formats: MP4/MOV, H.264 or HEVC. If clips differ in frame rate or resolution, say so
— that is a decision for the instructor, not a silent conversion.

---

## 6. State

Nothing committed, nothing pushed. The dry-run working directory
`projects/boiler-dryrun/` is gitignored. Source media was read only and never
modified.
