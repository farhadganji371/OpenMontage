"""Regression tests for source_media_review video probing and frame sampling.

Two defects found while validating owned footage for the Boiler Academy
long-form lesson workflow:

D1  `_probe_video` called `audio_probe` first and only fell back to its richer
    ffprobe branch when that FAILED. `audio_probe` succeeds on a video file and
    returns audio-centric data with no resolution and no frame rate, so the
    ffprobe branch was dead code and every reviewed video carried
    `resolution: None`. The low-resolution quality-risk check reads that field,
    so a sub-720p source passed ingest silently, and the content summary
    reported "without audio" for a file carrying an AAC stereo track.

D2  `frame_sampler` was invoked without `strategy`, which its input schema
    marks REQUIRED. The resulting KeyError was caught and logged, leaving
    `representative_frames` silently empty. The result key was wrong too —
    the tool returns `data["frames"]`, not `data["frame_paths"]`.

B6  Generated evidence (representative frames, transcript side-files) was
    written into the SOURCE MEDIA DIRECTORY (`<source dir>/.source_review_frames`,
    `<source dir>/<stem>_transcript.json`). Raw source media is read-only input:
    evidence now goes under `context["project_dir"]/artifacts/`, and when no
    workspace is provided frame extraction is skipped with an explicit warning
    instead of writing beside the source.

Media is generated programmatically with ffmpeg, matching the pattern used by
tests/qa/test_06_video_stitch.py. No binary fixtures are committed, and no real
owned file is referenced.
"""

import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from lib.source_media_review import review_source_media  # noqa: E402
from schemas.artifacts import validate_artifact  # noqa: E402
from tools.base_tool import ToolResult  # noqa: E402
from tools.tool_registry import ToolRegistry  # noqa: E402


# --------------------------------------------------------------------------
# Synthetic media
# --------------------------------------------------------------------------

def _make_video(path: Path, *, width=1920, height=1080, fps=30, duration=4,
                with_audio=True, color="darkblue") -> Path:
    cmd = ["ffmpeg", "-y",
           "-f", "lavfi", "-i", f"color=c={color}:s={width}x{height}:d={duration}:r={fps}"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
    cmd += ["-c:v", "libx264", "-crf", "28", "-pix_fmt", "yuv420p",
            "-g", str(fps), "-keyint_min", str(fps)]
    if with_audio:
        cmd += ["-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest"]
    cmd.append(str(path))
    subprocess.run(cmd, capture_output=True, check=True)
    return path


def _make_audio(path: Path, *, duration=4) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
         "-ar", "48000", "-ac", "2", str(path)],
        capture_output=True, check=True,
    )
    return path


class _NoTranscriberRegistry:
    """Real registry, minus the transcriber.

    Probing is what is under test; running whisper on every fixture would make
    these tests slow and would test something else entirely.
    """

    def __init__(self, **overrides):
        self._inner = ToolRegistry()
        self._inner.discover()
        self._overrides = overrides

    def get(self, name):
        if name in self._overrides:
            return self._overrides[name]
        if name == "transcriber":
            return None
        return self._inner.get(name)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("smr_probe")
    return {
        "video_with_audio": _make_video(d / "with_audio.mp4"),
        "video_no_audio": _make_video(d / "no_audio.mp4", with_audio=False, color="darkred"),
        "video_sub720": _make_video(d / "sub720.mp4", width=640, height=360, color="purple"),
        "video_1080p": _make_video(d / "hd.mp4", width=1920, height=1080, color="darkgreen"),
        "audio_only": _make_audio(d / "tone.wav"),
    }


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    """Project workspace — the approved destination for generated evidence."""
    return tmp_path_factory.mktemp("smr_workspace")


def _review(path, workspace):
    return review_source_media(
        [Path(path)],
        {"project_dir": str(workspace)},
        tool_registry=_NoTranscriberRegistry(),
    )


def _only_file(artifact):
    assert len(artifact["files"]) == 1, artifact["files"]
    return artifact["files"][0]


# --------------------------------------------------------------------------
# D1 — video metadata is authoritative
# --------------------------------------------------------------------------

def test_video_with_audio_reports_full_video_and_audio_metadata(media, workspace):
    art = _review(media["video_with_audio"], workspace)
    validate_artifact("source_media_review", art)
    probe = _only_file(art)["technical_probe"]

    assert probe["width"] == 1920
    assert probe["height"] == 1080
    assert probe["resolution"] == "1920x1080"
    assert probe["fps"] == pytest.approx(30, abs=0.5)
    assert probe["codec"] == "h264"
    assert probe["duration_seconds"] > 0
    assert probe["file_size_bytes"] > 0

    assert probe["has_audio"] is True
    assert probe["audio_codec"] == "aac"
    assert probe["sample_rate"] == 48000
    assert probe["channels"] == 2


def test_video_without_audio_keeps_video_metadata_and_reports_audio_absent(media, workspace):
    art = _review(media["video_no_audio"], workspace)
    validate_artifact("source_media_review", art)
    entry = _only_file(art)
    probe = entry["technical_probe"]

    # Video metadata must still be correct — a silent clip is not a failure.
    assert probe["width"] == 1920
    assert probe["height"] == 1080
    assert probe["resolution"] == "1920x1080"
    assert probe["codec"] == "h264"

    assert probe["has_audio"] is False
    assert probe["audio_codec"] == ""
    assert probe["channels"] == 0
    assert entry["reviewed"] is True
    assert "without audio" in entry["content_summary"]


def test_audio_presence_is_not_falsely_reported_absent(media, workspace):
    """The exact symptom: an AAC stereo video summarised as 'without audio'."""
    art = _review(media["video_with_audio"], workspace)
    summary = _only_file(art)["content_summary"]
    assert "with audio" in summary
    assert "without audio" not in summary
    assert "unknown" not in summary
    assert "1920x1080" in summary


def test_sub_720p_video_raises_low_resolution_risk(media, workspace):
    art = _review(media["video_sub720"], workspace)
    validate_artifact("source_media_review", art)
    entry = _only_file(art)

    assert entry["technical_probe"]["resolution"] == "640x360"
    assert any("Low resolution" in r for r in entry["quality_risks"]), entry["quality_risks"]
    # The risk must reach planning, not just sit in the file entry.
    assert any("Low resolution" in i for i in art["planning_implications"])


def test_1080p_video_gets_no_low_resolution_risk(media, workspace):
    art = _review(media["video_1080p"], workspace)
    entry = _only_file(art)
    assert not any("Low resolution" in r for r in entry["quality_risks"]), entry["quality_risks"]


def test_audio_only_input_still_supported(media, workspace):
    art = _review(media["audio_only"], workspace)
    validate_artifact("source_media_review", art)
    entry = _only_file(art)

    assert entry["media_type"] == "audio"
    assert entry["technical_probe"].get("duration_seconds", 0) > 0
    assert entry["content_summary"].startswith("Audio file:")
    assert entry["usable_for"]


def test_probe_never_reports_none_resolution_for_a_real_video(media, workspace):
    """Guards the precise regression: resolution must never come back None."""
    for key in ("video_with_audio", "video_no_audio", "video_sub720", "video_1080p"):
        probe = _only_file(_review(media[key], workspace))["technical_probe"]
        assert probe.get("resolution") is not None
        assert probe.get("resolution") != "unknown"
        assert isinstance(probe.get("width"), int) and probe["width"] > 0
        assert isinstance(probe.get("height"), int) and probe["height"] > 0


# --------------------------------------------------------------------------
# D2 — frame sampling
# --------------------------------------------------------------------------

class _RecordingFrameSampler:
    """Wraps the real frame_sampler and records the inputs it was called with."""

    def __init__(self, inner):
        self._inner = inner
        self.calls = []
        self.input_schema = inner.input_schema

    def execute(self, inputs):
        self.calls.append(dict(inputs))
        return self._inner.execute(inputs)


def test_frame_sampler_is_invoked_with_a_schema_valid_strategy(media, workspace):
    real = ToolRegistry()
    real.discover()
    recorder = _RecordingFrameSampler(real.get("frame_sampler"))
    registry = _NoTranscriberRegistry(frame_sampler=recorder)

    review_source_media(
        [Path(media["video_with_audio"])],
        {"project_dir": str(workspace)},
        tool_registry=registry,
    )

    assert recorder.calls, "frame_sampler was never called"
    inputs = recorder.calls[0]
    assert "strategy" in inputs, "strategy is required by frame_sampler's schema"
    assert inputs["strategy"] in {"interval", "count", "timestamps", "scene_guided"}
    # The whole payload must satisfy the tool's declared contract.
    jsonschema.validate(instance=inputs, schema=recorder.input_schema)


def test_representative_frames_are_returned_for_a_normal_video(media, workspace):
    art = _review(media["video_with_audio"], workspace)
    validate_artifact("source_media_review", art)
    frames = _only_file(art)["representative_frames"]

    assert frames, "representative_frames must not be silently empty"
    assert all(isinstance(f, str) for f in frames), "schema requires path strings"
    assert all(Path(f).exists() for f in frames)


class _FailingFrameSampler:
    input_schema = {"type": "object"}

    def execute(self, inputs):
        return ToolResult(success=False, error="synthetic sampler failure")


class _ExplodingFrameSampler:
    input_schema = {"type": "object"}

    def execute(self, inputs):
        raise RuntimeError("synthetic sampler crash")


def test_sampler_failure_is_surfaced_not_swallowed(media, workspace):
    registry = _NoTranscriberRegistry(frame_sampler=_FailingFrameSampler())
    art = review_source_media(
        [Path(media["video_with_audio"])],
        {"project_dir": str(workspace)},
        tool_registry=registry,
    )
    validate_artifact("source_media_review", art)
    entry = _only_file(art)

    assert entry["representative_frames"] == []
    assert any("Frame sampling failed" in r for r in entry["quality_risks"]), entry["quality_risks"]
    assert any("synthetic sampler failure" in r for r in entry["quality_risks"])


def test_review_does_not_crash_when_sampling_raises(media, workspace):
    registry = _NoTranscriberRegistry(frame_sampler=_ExplodingFrameSampler())
    art = review_source_media(
        [Path(media["video_with_audio"])],
        {"project_dir": str(workspace)},
        tool_registry=registry,
    )
    validate_artifact("source_media_review", art)
    entry = _only_file(art)

    # Video metadata is unaffected by a sampler problem.
    assert entry["technical_probe"]["resolution"] == "1920x1080"
    assert entry["representative_frames"] == []
    assert any("Frame sampling failed" in r for r in entry["quality_risks"])


def test_missing_sampler_leaves_review_usable(media, workspace):
    registry = _NoTranscriberRegistry(frame_sampler=None)
    art = review_source_media(
        [Path(media["video_with_audio"])],
        {"project_dir": str(workspace)},
        tool_registry=registry,
    )
    validate_artifact("source_media_review", art)
    entry = _only_file(art)

    assert entry["representative_frames"] == []
    assert entry["technical_probe"]["resolution"] == "1920x1080"


# --------------------------------------------------------------------------
# Existing contract behaviour must be unchanged
# --------------------------------------------------------------------------

def test_no_source_media_still_produces_valid_empty_artifact(tmp_path):
    art = review_source_media([tmp_path / "missing.mp4"], {})
    assert art["files"] == []
    validate_artifact("source_media_review", art)


def test_ffprobe_unavailable_is_reported_rather_than_faked(media, workspace, monkeypatch):
    """If ffprobe cannot run, say video metadata is unknown — do not present
    audio-shaped data as though it were a video probe."""
    import lib.source_media_review as smr

    monkeypatch.setattr(smr, "_ffprobe_json", lambda path: None)
    registry = _NoTranscriberRegistry()
    art = review_source_media(
        [Path(media["video_with_audio"])],
        {"project_dir": str(workspace)},
        tool_registry=registry,
    )
    validate_artifact("source_media_review", art)
    entry = _only_file(art)

    assert any("Could not probe video metadata" in r for r in entry["quality_risks"])
    assert entry["technical_probe"].get("resolution") in (None, "unknown")


def test_frames_from_different_videos_do_not_collide(tmp_path):
    """Two videos in one folder must not share a frame output directory.

    frame_sampler names its output `frame_%04d`, so a shared directory made the
    second clip overwrite the first, and the first file's representative_frames
    then pointed at the second file's stills. Multi-clip ingest from a single
    shoot folder is the normal case for a lesson, so this must hold.
    """
    src = tmp_path / "src"
    src.mkdir()
    ws = tmp_path / "ws"
    a = _make_video(src / "clip_a.mp4", width=1280, height=720, color="red")
    b = _make_video(src / "clip_b.mp4", width=1280, height=720, color="blue")

    art = review_source_media(
        [a, b], {"project_dir": str(ws)}, tool_registry=_NoTranscriberRegistry()
    )
    validate_artifact("source_media_review", art)

    frames_a = set(art["files"][0]["representative_frames"])
    frames_b = set(art["files"][1]["representative_frames"])

    assert frames_a and frames_b
    assert not (frames_a & frames_b), "representative frames must not be shared between files"
    assert all(Path(f).exists() for f in frames_a | frames_b)


# --------------------------------------------------------------------------
# B6 — source media directories are read-only input
# --------------------------------------------------------------------------

def _dir_snapshot(d: Path) -> set:
    return {p.name for p in Path(d).iterdir()}


def _file_identity(p: Path) -> tuple:
    import hashlib as _h
    st = Path(p).stat()
    return (_h.sha256(Path(p).read_bytes()).hexdigest(), st.st_size, st.st_mtime_ns)


def test_review_creates_nothing_beside_the_source(tmp_path):
    src_dir = tmp_path / "recordings"
    src_dir.mkdir()
    clip = _make_video(src_dir / "lesson.mp4", width=1280, height=720)
    ws = tmp_path / "ws"

    before = _dir_snapshot(src_dir)
    art = review_source_media(
        [clip], {"project_dir": str(ws)}, tool_registry=_NoTranscriberRegistry()
    )
    after = _dir_snapshot(src_dir)

    assert after == before, f"source dir mutated: {sorted(after - before)}"
    assert ".source_review_frames" not in after
    # And the review still produced frames — in the workspace.
    assert art["files"][0]["representative_frames"]


def test_frames_land_in_the_project_workspace(tmp_path):
    src_dir = tmp_path / "recordings"
    src_dir.mkdir()
    clip = _make_video(src_dir / "lesson.mp4", width=1280, height=720)
    ws = tmp_path / "ws"

    art = review_source_media(
        [clip], {"project_dir": str(ws)}, tool_registry=_NoTranscriberRegistry()
    )
    frames = art["files"][0]["representative_frames"]
    assert frames
    frames_root = (ws / "artifacts" / "source_review_frames").resolve()
    for f in frames:
        fp = Path(f).resolve()
        assert frames_root in fp.parents, f"{fp} is outside the workspace frames root"
        assert fp.exists()


def test_same_basename_in_different_source_dirs_does_not_collide(tmp_path):
    dir_a = tmp_path / "day1"
    dir_b = tmp_path / "day2"
    dir_a.mkdir()
    dir_b.mkdir()
    # Identical basename, different directories — the shared-workspace hazard.
    a = _make_video(dir_a / "lesson.mp4", width=1280, height=720, color="red")
    b = _make_video(dir_b / "lesson.mp4", width=1280, height=720, color="blue")
    ws = tmp_path / "ws"

    art = review_source_media(
        [a, b], {"project_dir": str(ws)}, tool_registry=_NoTranscriberRegistry()
    )
    frames_a = set(art["files"][0]["representative_frames"])
    frames_b = set(art["files"][1]["representative_frames"])

    assert frames_a and frames_b
    assert not (frames_a & frames_b), "same-basename sources shared frame paths"
    assert all(Path(f).exists() for f in frames_a | frames_b)


def test_source_file_bytes_and_mtime_unchanged_by_review(tmp_path):
    src_dir = tmp_path / "recordings"
    src_dir.mkdir()
    clip = _make_video(src_dir / "lesson.mp4", width=1280, height=720)
    ws = tmp_path / "ws"

    before = _file_identity(clip)
    review_source_media(
        [clip], {"project_dir": str(ws)}, tool_registry=_NoTranscriberRegistry()
    )
    after = _file_identity(clip)
    assert after == before, "source media changed (hash/size/mtime)"


def test_no_workspace_skips_frames_with_warning_and_never_writes_beside_source(tmp_path):
    src_dir = tmp_path / "recordings"
    src_dir.mkdir()
    clip = _make_video(src_dir / "lesson.mp4", width=1280, height=720)

    before = _dir_snapshot(src_dir)
    art = review_source_media([clip], {}, tool_registry=_NoTranscriberRegistry())
    after = _dir_snapshot(src_dir)

    validate_artifact("source_media_review", art)
    entry = art["files"][0]
    assert after == before, "no-workspace call wrote beside the source"
    assert entry["representative_frames"] == []
    assert any("Frame sampling skipped" in r for r in entry["quality_risks"]), entry["quality_risks"]
    # Probe metadata is unaffected by the missing workspace.
    assert entry["technical_probe"]["resolution"] == "1280x720"


def test_unwritable_workspace_is_surfaced_and_does_not_fall_back_to_source(tmp_path):
    src_dir = tmp_path / "recordings"
    src_dir.mkdir()
    clip = _make_video(src_dir / "lesson.mp4", width=1280, height=720)
    # Make the frames root unwritable by occupying its path with a FILE.
    ws = tmp_path / "ws"
    (ws / "artifacts").mkdir(parents=True)
    (ws / "artifacts" / "source_review_frames").write_text("not a directory")

    before = _dir_snapshot(src_dir)
    art = review_source_media(
        [clip], {"project_dir": str(ws)}, tool_registry=_NoTranscriberRegistry()
    )
    after = _dir_snapshot(src_dir)

    entry = art["files"][0]
    assert after == before, "unwritable workspace fell back to the source directory"
    assert entry["representative_frames"] == []
    assert any(
        "workspace not writable" in r for r in entry["quality_risks"]
    ), entry["quality_risks"]


def test_existing_no_context_callers_remain_compatible(tmp_path):
    """review_source_media([], {}) and missing-file calls keep their contract."""
    art = review_source_media([], {})
    assert art["files"] == []
    validate_artifact("source_media_review", art)

    art2 = review_source_media([tmp_path / "missing.mp4"], {})
    assert art2["files"] == []
    validate_artifact("source_media_review", art2)
