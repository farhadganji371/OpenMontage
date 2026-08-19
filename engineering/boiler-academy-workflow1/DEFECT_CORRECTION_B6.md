# B6 correction — source media directories are read-only input

**Date:** 2026-08-19
**Branch:** `boiler-academy-workflow1` (base `f576df36d23f`, accepted commits untouched)
**Tracked files modified:** still only `lib/source_media_review.py`
**Committed:** no. **Pushed:** no.

---

## Root cause

`review_source_media` wrote generated evidence into the **source media directory** —
and in two places, not one:

1. **Frames.** `_probe_video` hard-coded the sampler output to
   `path.parent / ".source_review_frames"` — a directory created beside the source
   file, in whatever folder the recording happens to live in (for Boiler Academy,
   an OneDrive-synced archive).
2. **Transcript side-file.** `_transcribe_if_available` called the transcriber with
   no `output_dir`. The transcriber's documented side effect is "writes transcript
   JSON to output_dir", and its default is **`input_path.parent`** — so a
   `<stem>_transcript.json` landed beside the source too. This is not hypothetical:
   the first ingest run left `Welcome to Boiler Academy _transcript.json` in the
   owner's folder (found and removed during this correction, along with a
   `Welcome to Boiler Academy .scenes.json` left by a direct `scene_detect` probe,
   whose default `output_path` is also beside the input).

The frame path also failed the collision test in a shared workspace: `<stem>_<ext>`
distinguishes same-folder files but not identically-named files from *different*
directories.

## Canonical convention selected

The repository already has both halves of the answer; nothing new was invented:

- **The workspace key already exists.** `review_source_media`'s own docstring
  documents `context` as carrying an optional **`project_dir`**, and
  `lib/events.py` names `project_dir` as an explicit project key repo-wide
  (`_EXPLICIT_PROJECT_KEYS`). It was documented but unused for output routing.
- **Generated per-project artifacts live under `<project>/artifacts/`.**
  `lib/checkpoint.py::ensure_project_dir` creates exactly `artifacts/`, `assets/*`,
  `renders/` — `artifacts/` is where every generated analysis product
  (scene_plan.json, render_report.json, …) already goes.

So the ownership model is:

```
<project_dir>/artifacts/source_review_frames/<stem>_<sha1(abs path)[:10]>/frame_*.jpg
<project_dir>/artifacts/source_review_transcripts/<same id>/<stem>_transcript.json
```

The identifier (`_source_review_id`) keeps the stem for human association and adds a
10-hex-char hash of the **absolute source path**, which is deterministic per source
and collision-safe both for two clips in one folder and for identically-named clips
from different folders sharing one workspace.

## Exact correction

`lib/source_media_review.py` only:

1. `review_source_media` resolves `project_dir` from `context` (the documented,
   pre-existing key) into `workspace_dir = <project_dir>/artifacts` and
   `frames_root = <workspace_dir>/source_review_frames`.
2. `_probe_video` gained an optional `frames_root` parameter (module-private
   function; sole caller updated):
   - workspace present → frames go to `frames_root / _source_review_id(path)`;
   - **no workspace → frame extraction is SKIPPED** with an explicit quality risk:
     `"Frame sampling skipped: no project workspace provided (context['project_dir'])
     — refusing to write beside the source media"`;
   - **workspace unwritable → SKIPPED** with `"Frame sampling skipped: workspace not
     writable (…) — refusing to fall back to the source directory"`.
   There is no silent fallback to the source directory in any branch.
3. `_transcribe_if_available` gained an optional `workspace_dir` parameter and now
   always passes an explicit `output_dir` to the transcriber: the workspace
   transcripts directory when available, otherwise a throwaway
   `tempfile.mkdtemp(prefix="openmontage_smr_")` — the summary is built from the
   returned data either way, so behaviour for workspace-less callers is preserved
   without touching the source folder.
4. New `_source_review_id(path)` helper (stem + path-hash), documented invariant in
   both docstrings: *source media directories are read-only input; nothing is
   created, modified or deleted beneath a source file's parent as a side effect of
   review*.

## API / compatibility

**No signature change to `review_source_media`.** The `context` dict already
documented `project_dir`; it is now honoured. All callers inspected
(`tests/lib/test_source_media_review_empty.py`, the probe tests, and the two skill
docs that reference the function): none passes positional arguments beyond the
existing three, and the no-context form `review_source_media([], {})` keeps its
exact contract (proven by test). The two private helpers gained optional
keyword parameters with safe defaults.

No new artifact schema. `representative_frames` stays a list of path strings.

## Tests

`tests/lib/test_source_media_review_probe.py` grew from 15 to **22** tests; the
existing D1/D2 tests were rerouted through a workspace fixture (they previously
relied on the beside-source behaviour under test). New B6 coverage:

| Test | Proves |
|---|---|
| `test_review_creates_nothing_beside_the_source` | source dir listing identical before/after; no `.source_review_frames` |
| `test_frames_land_in_the_project_workspace` | every frame path resolves under `<ws>/artifacts/source_review_frames/` |
| `test_frames_from_different_videos_do_not_collide` | two clips, one folder, one workspace — disjoint frames (updated) |
| `test_same_basename_in_different_source_dirs_does_not_collide` | `lesson.mp4` from `day1/` and `day2/` — disjoint frames |
| `test_source_file_bytes_and_mtime_unchanged_by_review` | sha256 + size + mtime_ns identical after review |
| `test_no_workspace_skips_frames_with_warning_and_never_writes_beside_source` | skip + explicit warning; probe metadata unaffected; source dir untouched |
| `test_unwritable_workspace_is_surfaced_and_does_not_fall_back_to_source` | frames root occupied by a file → `workspace not writable` risk, source dir untouched |
| `test_existing_no_context_callers_remain_compatible` | `([], {})` and missing-file contracts unchanged |

**Results:** 22 passed; with the empty-artifact suite, 24 passed.

## Validation

| Check | Result |
|---|---|
| Full repository suite | **1577 passed, 12 skipped, 0 failed** (436 s) — +7 over the prior 1570, exactly the new B6 tests |
| `git diff --check` | clean |
| `boiler-lesson` manifest | VALID — 13 stages, 6 gates |
| `boiler-academy` playbook | schema-valid + loadable |
| TypeScript | not run — no `.ts`/`.tsx` touched |

## Owned-footage recheck (read-only)

Before the run, two strays from the *earlier* sessions were removed from the owner's
folder (`Welcome to Boiler Academy _transcript.json`, `Welcome to Boiler Academy
.scenes.json` — both agent-generated; the owner's own `.docx` untouched), and both
sources were baselined by sha256 + mtime. Then `review_source_media` ran with
`project_dir=projects/boiler-dryrun`:

```
source_dir_new_entries:      NONE
source_dir_removed_entries:  NONE
byte_timestamp_identical:    True
  F.L.A.M.E. Metode.mp4            sha256=d9e3017911b599f0… size=8,508,395  mtime unchanged
  Welcome to Boiler Academy .mp4   sha256=ac9fd5a2498a0049… size=21,650,217 mtime unchanged

F.L.A.M.E. Metode.mp4:            1920x1080, 30.3 fps, has_audio=False, 4 frames, risks=[]
Welcome to Boiler Academy .mp4:   848x478,   60.0 fps, has_audio=True (aac), 4 frames,
                                  risks=[Low resolution (848x478) …]
frames_distinct_between_sources:  True
frame_dirs: projects/boiler-dryrun/artifacts/source_review_frames/
            ├── F.L.A.M.E. Metode_e3d9040043/
            └── Welcome to Boiler Academy _32e450c988/
```

D1 metadata is intact, D2 sampling still yields 4 real frames per source, and the
owner's folder is byte-for-byte as found.

## Untouched by instruction

B3 (screen-demo manifest), B4 (`skills/INDEX.md`), B5 (brand tokens), B7 (sub-HD
threshold), B8 (`_transcribe_if_available` model hardcoded to `base` — note its
*output location* was in B6 scope and is fixed; the model choice is not), B9 (CUDA).
No `callout_render.py`, no new directors, no Workflow 2, no G3 run, no destructive
edit.
