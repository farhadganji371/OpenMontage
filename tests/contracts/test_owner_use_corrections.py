"""Regression tests for the Boiler Academy owner-use-test findings F-1 .. F-6.

Each finding was observed during a real governed production run
(project ba-phone-test-01-training-series-announcement); the authoritative
register is that project's artifacts/OWNER_USE_TEST_FINDINGS.md. Each test here
reproduces the observed failure shape against the corrected code.

Media fixtures are tiny and generated programmatically with ffmpeg.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from lib.checkpoint import (  # noqa: E402
    CheckpointValidationError,
    init_project,
    read_checkpoint,
    write_checkpoint,
)
from schemas.artifacts import validate_artifact  # noqa: E402


def _make_clip(path: Path, seconds=2, size="320x240", with_audio=True,
               audio_gain_db=0.0, sample_rate=48000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
           "-i", f"color=c=navy:s={size}:d={seconds}:r=30"]
    if with_audio:
        cmd += ["-f", "lavfi",
                "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-af", f"volume={audio_gain_db}dB",
                "-c:a", "aac", "-ar", str(sample_rate), "-ac", "2", "-shortest"]
    cmd.append(str(path))
    subprocess.run(cmd, capture_output=True, check=True)
    return path


def _true_peak_dbfs(path: Path) -> float:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true",
         "-f", "null", "-"],
        capture_output=True, text=True).stderr
    tail = out[out.rfind("True peak"):]
    m = re.search(r"Peak:\s*(-?[\d.]+)\s*dBFS", tail)
    assert m, f"no true-peak summary in ebur128 output:\n{out[-500:]}"
    return float(m.group(1))


def _audio_stream(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(path)],
        capture_output=True, text=True).stdout
    return next(s for s in json.loads(out)["streams"] if s["codec_type"] == "audio")


BRIEF = {"version": "1.0", "title": "t", "hook": "h.", "key_points": ["a"],
         "tone": "clear", "style": "boiler-academy", "target_platform": "youtube",
         "target_duration_seconds": 60}


# ---------------------------------------------------------------------------
# F-1 — checkpoint persistence must be verified, never assumed
# ---------------------------------------------------------------------------

def _proj(tmp_path) -> tuple[Path, str]:
    pid = "f1-probe"
    init_project(pid, title="F1", pipeline_type="boiler-lesson",
                 pipeline_dir=tmp_path, style_playbook="boiler-academy")
    return tmp_path, pid


def test_f1_failed_validation_leaves_no_checkpoint_and_raises(tmp_path):
    """The observed failure: a schema-invalid artifact write threw, the
    traceback was filtered away, and the stage looked complete. The write must
    raise AND leave nothing on disk."""
    root, pid = _proj(tmp_path)
    bad_manifest = {"version": "1.0", "assets": [{"id": "t", "type": "transcript",
                                                  "path": "x.json"}]}  # missing required keys
    with pytest.raises(CheckpointValidationError):
        write_checkpoint(pipeline_dir=root, project_id=pid, stage="idea",
                         status="completed", artifacts={"brief": BRIEF,
                                                        "asset_manifest": bad_manifest},
                         pipeline_type="boiler-lesson", style_playbook="boiler-academy",
                         human_approval_required=True, human_approved=True)
    assert read_checkpoint(root, pid, "idea") is None
    assert not (root / pid / "checkpoint_idea.json").exists()


def test_f1_successful_write_reads_back_and_matches(tmp_path):
    root, pid = _proj(tmp_path)
    p = write_checkpoint(pipeline_dir=root, project_id=pid, stage="idea",
                         status="awaiting_human", artifacts={"brief": BRIEF},
                         pipeline_type="boiler-lesson", style_playbook="boiler-academy",
                         human_approval_required=True)
    assert Path(p).exists()
    cp = read_checkpoint(root, pid, "idea")
    assert cp["stage"] == "idea"
    assert cp["status"] == "awaiting_human"
    assert cp["human_approved"] is False


def test_f1_swallowed_persist_is_detected(tmp_path, monkeypatch):
    """If the final rename silently does nothing, the write must NOT return
    success — the persistence verification reads the file back and compares."""
    import lib.checkpoint as cpmod
    root, pid = _proj(tmp_path)

    real_replace = __import__("os").replace

    def swallowing_replace(src, dst):  # simulates a lost write
        real_replace(src, dst)
        Path(dst).write_text(json.dumps({"stage": "idea", "status": "in_progress",
                                         "human_approved": False}), encoding="utf-8")

    monkeypatch.setattr("os.replace", swallowing_replace)
    with pytest.raises(CheckpointValidationError, match="PERSISTENCE VERIFICATION FAILED"):
        write_checkpoint(pipeline_dir=root, project_id=pid, stage="idea",
                         status="awaiting_human", artifacts={"brief": BRIEF},
                         pipeline_type="boiler-lesson", style_playbook="boiler-academy",
                         human_approval_required=True)


def test_f1_prerequisite_enforcement_still_blocks(tmp_path):
    """The guard that caught the original gap must keep working."""
    root, pid = _proj(tmp_path)
    with pytest.raises(CheckpointValidationError, match="PREREQUISITE"):
        write_checkpoint(pipeline_dir=root, project_id=pid, stage="analyse",
                         status="completed", artifacts={"scene_plan": {
                             "version": "1.0", "scenes": [{
                                 "id": "s1", "type": "talking_head", "description": "d",
                                 "start_seconds": 0.0, "end_seconds": 1.0}]}},
                         pipeline_type="boiler-lesson", style_playbook="boiler-academy")


# ---------------------------------------------------------------------------
# F-2 — transcript is a first-class asset type
# ---------------------------------------------------------------------------

def test_f2_transcript_asset_type_validates():
    validate_artifact("asset_manifest", {"version": "1.0", "assets": [{
        "id": "transcript-01", "type": "transcript",
        "path": "artifacts/transcripts/x_transcript.json",
        "scene_id": "global", "source_tool": "transcriber"}]})


def test_f2_existing_types_still_validate():
    for t in ("subtitle", "video", "audio", "image"):
        validate_artifact("asset_manifest", {"version": "1.0", "assets": [{
            "id": f"a-{t}", "type": t, "path": "x", "scene_id": "s", "source_tool": "t"}]})


# ---------------------------------------------------------------------------
# F-3 — fps prefers avg_frame_rate on VFR captures
# ---------------------------------------------------------------------------

def test_f3_vfr_capture_reports_real_cadence(tmp_path, monkeypatch):
    """Observed: r_frame_rate 120/1 on a ~30fps phone capture was recorded as
    fps 120. avg_frame_rate must win."""
    import lib.source_media_review as smr

    fake = {"format": {"duration": "10.0", "size": "1000", "bit_rate": "800000"},
            "streams": [{"codec_type": "video", "width": 478, "height": 850,
                         "codec_name": "h264",
                         "r_frame_rate": "120/1",
                         "avg_frame_rate": "29910/1000"}]}
    monkeypatch.setattr(smr, "_ffprobe_json", lambda path: fake)
    result = smr._probe_video(Path("dummy.mp4"), tool_registry=None)
    assert result["technical_probe"]["fps"] == pytest.approx(29.91, abs=0.01)


def test_f3_missing_avg_falls_back_to_r_frame_rate(monkeypatch):
    import lib.source_media_review as smr
    fake = {"format": {"duration": "10.0", "size": "1000", "bit_rate": "800000"},
            "streams": [{"codec_type": "video", "width": 640, "height": 360,
                         "codec_name": "h264", "r_frame_rate": "30/1"}]}
    monkeypatch.setattr(smr, "_ffprobe_json", lambda path: fake)
    result = smr._probe_video(Path("dummy.mp4"), tool_registry=None)
    assert result["technical_probe"]["fps"] == pytest.approx(30.0)


# ---------------------------------------------------------------------------
# F-4 — silence_cutter mark mode never writes beside the source
# ---------------------------------------------------------------------------

@pytest.fixture
def source_clip(tmp_path):
    """A clip with a genuine 0.8s silence window (0.7-1.5s), so silencedetect
    fires and the mark path that wrote the side file is actually exercised."""
    src_dir = tmp_path / "owner_source"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "recording.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "color=c=navy:s=320x240:d=3:r=30",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-af", "volume=enable='between(t,0.7,1.5)':volume=0",
         "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(path)],
        capture_output=True, check=True)
    return path


def _sha(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_f4_mark_without_output_path_touches_nothing_beside_source(source_clip):
    from tools.video.silence_cutter import SilenceCutter
    before = (_sha(source_clip), source_clip.stat().st_mtime_ns)
    listing_before = sorted(p.name for p in source_clip.parent.iterdir())

    r = SilenceCutter().execute({"input_path": str(source_clip), "mode": "mark",
                                 "silence_threshold_db": -35,
                                 "min_silence_duration": 0.5})
    assert r.success, r.error
    # The observed failure: recording.silence.json appeared beside the source.
    assert sorted(p.name for p in source_clip.parent.iterdir()) == listing_before
    assert (_sha(source_clip), source_clip.stat().st_mtime_ns) == before
    # Detail is returned in-band instead of via a side file.
    assert isinstance(r.data.get("silences"), list)
    assert r.data.get("output") is None


def test_f4_mark_with_explicit_workspace_path_writes_there_only(source_clip, tmp_path):
    from tools.video.silence_cutter import SilenceCutter
    workspace = tmp_path / "project" / "artifacts" / "analysis" / "silence.json"
    listing_before = sorted(p.name for p in source_clip.parent.iterdir())

    r = SilenceCutter().execute({"input_path": str(source_clip), "mode": "mark",
                                 "silence_threshold_db": -35,
                                 "min_silence_duration": 0.5,
                                 "output_path": str(workspace)})
    assert r.success, r.error
    assert workspace.exists(), "detail JSON must land at the explicit workspace path"
    assert sorted(p.name for p in source_clip.parent.iterdir()) == listing_before
    detail = json.loads(workspace.read_text(encoding="utf-8"))
    assert "silences" in detail


# ---------------------------------------------------------------------------
# F-5 — the FINAL encoded master satisfies the audio contract
# ---------------------------------------------------------------------------

def test_f5_mixer_output_is_48k_and_within_true_peak(tmp_path):
    """Observed: the loudnorm wav came out at 192 kHz; pinning + ceiling must
    yield 48 kHz with true peak at or below -1.5 dBTP (ceiling -2.0)."""
    from tools.audio.audio_mixer import AudioMixer
    hot = _make_clip(tmp_path / "hot.mp4", seconds=2, audio_gain_db=6.0)
    out = tmp_path / "mix.wav"
    r = AudioMixer().execute({"operation": "mix", "tracks": [{"path": str(hot)}],
                              "normalize": True, "loudnorm_target": -16,
                              "output_path": str(out)})
    assert r.success, r.error
    stream = _audio_stream(out)
    assert int(stream["sample_rate"]) == 48000, "mixer output must be pinned to 48 kHz"
    assert _true_peak_dbfs(out) <= -1.5


def test_f5_final_encoded_master_meets_the_contract(tmp_path):
    """The contract is judged on the FINAL AAC master, not the intermediate wav.
    Observed failure: compliant wav -> 96 kHz AAC at +2.2 dBTP."""
    from tools.audio.audio_mixer import AudioMixer
    from tools.video.video_compose import VideoCompose

    clip = _make_clip(tmp_path / "clip.mp4", seconds=2)
    hot = _make_clip(tmp_path / "hot.mp4", seconds=2, audio_gain_db=6.0)
    mix = tmp_path / "mix.wav"
    assert AudioMixer().execute({"operation": "mix", "tracks": [{"path": str(hot)}],
                                 "normalize": True, "output_path": str(mix)}).success

    final = tmp_path / "final.mp4"
    r = VideoCompose().execute({
        "operation": "render",
        "edit_decisions": {"version": "1.0", "render_runtime": "ffmpeg",
                           "renderer_family": "explainer-teacher",
                           "cuts": [{"id": "c", "source": str(clip),
                                     "in_seconds": 0.0, "out_seconds": 2.0}]},
        "asset_manifest": {"version": "1.0", "assets": []},
        "output_path": str(final), "audio_path": str(mix), "crf": 28})
    assert r.success, r.error

    stream = _audio_stream(final)
    assert int(stream["sample_rate"]) == 48000, "final AAC must be 48 kHz (was 96 kHz)"
    assert _true_peak_dbfs(final) <= -1.5, "final encoded true peak must meet the contract"


# ---------------------------------------------------------------------------
# F-6 — pointer-only delivery: no master duplication
# ---------------------------------------------------------------------------

def test_f6_default_export_still_copies_for_legacy_users(tmp_path):
    from tools.publishers.export_bundle import ExportBundle
    master = _make_clip(tmp_path / "renders" / "final.mp4", seconds=2)
    export = tmp_path / "export"
    r = ExportBundle().execute({"video_path": str(master), "title": "t",
                                "project_name": "p", "export_dir": str(export)})
    assert r.success, r.error
    assert list(export.rglob("*.mp4")), "legacy default must keep copying"


def test_f6_pointer_only_export_never_duplicates_the_master(tmp_path):
    from tools.publishers.export_bundle import ExportBundle
    master = _make_clip(tmp_path / "renders" / "final.mp4", seconds=2)
    export = tmp_path / "export"
    r = ExportBundle().execute({"video_path": str(master), "title": "t",
                                "project_name": "p", "export_dir": str(export),
                                "copy_media": False,
                                "description": "d", "tags": ["x"],
                                "chapters": [{"start_seconds": 0, "title": "ch1"}]})
    assert r.success, r.error
    assert not list(export.rglob("*.mp4")), "no media may be duplicated"

    pointer = export / "video" / "MASTER_POINTER.txt"
    assert pointer.exists()
    text = pointer.read_text(encoding="utf-8")
    assert _sha(master) in text, "pointer must carry the canonical master's SHA-256"
    assert str(master.resolve()) in text
    # Metadata export still works.
    assert (export / "metadata" / "chapters.txt").exists()
    assert (export / "metadata" / "description.txt").exists()
