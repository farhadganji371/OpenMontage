"""Contract tests for the Boiler Academy COMPLETE PRODUCTION SYSTEM setup.

Covers the owner-authorised S19 matrix: four creation modes and CLI UX,
narration governance (technical synthetic-voice guard + explicit override),
the Chatterbox adapter boundary (mocked runtime; no 500M generation in unit
tests), the pronunciation-map layer (substitution, canonical preservation,
alias non-leakage, pending-stays-canonical), source read-only invariants,
caption contracts (orphans, scene boundaries), the measured final-master
audio contract with conservative correction, checkpoint persistence/resume,
no fabricated approvals, no automatic publishing, and Backlot read-only.

Media fixtures are generated with ffmpeg; nothing binary is checked in.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import boiler_academy as ops  # noqa: E402
from lib.checkpoint import read_checkpoint, write_checkpoint  # noqa: E402
from lib.master_contract import (  # noqa: E402
    DEFAULT_CONTRACT, MasterContractError, compose_with_verified_audio,
    measure_encoded_master, verify_contract,
)
from lib.narration import (  # noqa: E402
    EngineNotWiredError, NarrationPolicyError, select_engine, synthesize,
)
from lib.pronunciation import (  # noqa: E402
    apply_synthesis_aliases, find_alias_leaks, load_pronunciation_map,
)
from lib.scene_captions import build_scene_srt  # noqa: E402
import tools.audio.chatterbox_tts as cbx_mod  # noqa: E402
from tools.audio.chatterbox_tts import ChatterboxTTSAdapter  # noqa: E402

CFG = ops.load_config()
PMAP = load_pronunciation_map()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_video(path: Path, seconds=2, size="640x360") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", f"color=c=navy:s={size}:d={seconds}:r=30",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
         str(path)],
        capture_output=True, check=True)
    return path


def _make_wav(path: Path, seconds=2.0, amplitude=0.2, rate=48000) -> Path:
    """Sine WAV at a chosen linear amplitude (controls loudness/peak)."""
    import math
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(seconds * rate)
    frames = bytearray()
    for i in range(n):
        v = int(amplitude * 32767 * math.sin(2 * math.pi * 440 * i / rate))
        frames += v.to_bytes(2, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


def _dir_snapshot(d: Path) -> dict:
    return {p.name: p.stat().st_mtime_ns for p in d.iterdir()}


@pytest.fixture
def ws(tmp_path):
    return {"projects": tmp_path / "projects", "src": tmp_path / "src"}


def _intake(ws, project_id: str) -> dict:
    return json.loads((ws["projects"] / project_id / "artifacts" / "intake.json")
                      .read_text(encoding="utf-8"))


def _one_project(ws) -> str:
    dirs = [p.name for p in ws["projects"].iterdir() if p.is_dir()]
    assert len(dirs) == 1, dirs
    return dirs[0]


# ---------------------------------------------------------------------------
# 1-5: CLI mode selection and the four creation modes
# ---------------------------------------------------------------------------

def test_cli_rejects_unknown_mode(ws, capsys):
    with pytest.raises(SystemExit):  # argparse choices reject it
        ops.main(["--projects-dir", str(ws["projects"]), "new",
                  "--mode", "holograms", "--title", "X"])


def test_recorded_mode_backward_compatible_without_mode_flag(ws):
    src = _make_video(ws["src"] / "raw.mp4")
    before = _dir_snapshot(ws["src"])
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new",
                   "--title", "Legacy Lesson", "--type", "general-training",
                   "--source", str(src)])
    assert rc == 0
    pid = _one_project(ws)
    intake = _intake(ws, pid)
    # The accepted recorded path, unchanged: boiler-lesson pipeline, hashed
    # read-only source, plus the new system metadata (additive only).
    assert intake["pipeline"] == "boiler-lesson"
    assert intake["creation_mode"] == "recorded"
    assert intake["pipeline_type"] == "boiler-lesson"
    assert intake["content_class"] == "general-training"
    assert intake["technical_or_nontechnical"] == "technical"
    assert intake["sources"][0]["sha256"]
    assert "narration_policy" in intake
    # Source directory untouched: no new files, no mtime changes (14/15).
    assert _dir_snapshot(ws["src"]) == before


def test_generated_mode_needs_no_video_source(ws):
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new",
                   "--mode", "generated", "--title", "Promo Test",
                   "--class", "non-technical-promo", "--idea", "announce the series"])
    assert rc == 0
    pid = _one_project(ws)
    intake = _intake(ws, pid)
    assert intake["creation_mode"] == "generated"
    assert intake["pipeline"] == "animation"
    assert intake["sources"] == []
    assert intake["content_class"] == "non-technical-promo"
    assert intake["technical_or_nontechnical"] == "nontechnical"
    assert intake["narration_policy"]["synthetic_allowed"] is True
    assert "$0" in intake["cost_policy"]
    project = json.loads((ws["projects"] / pid / "project.json").read_text(encoding="utf-8"))
    assert project["pipeline_type"] == "animation"


def test_audio_visual_mode_references_supplied_audio_read_only(ws):
    audio = _make_wav(ws["src"] / "owner_voiceover.wav", seconds=1.0)
    before = _dir_snapshot(ws["src"])
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new",
                   "--mode", "audio-visual", "--title", "Audio Promo",
                   "--class", "non-technical-promo", "--audio", str(audio)])
    assert rc == 0
    pid = _one_project(ws)
    intake = _intake(ws, pid)
    assert intake["creation_mode"] == "audio-visual"
    assert intake["pipeline"] == "animation"
    assert intake["supplied_audio"] == [str(audio.resolve())]
    assert intake["sources"][0]["sha256"]
    assert "read-only" in intake["source_policy"]
    assert "regenerated" in intake["source_policy"]
    assert intake["narration_policy"]["narration_source"].startswith("owner-supplied")
    # Supplied audio untouched, nothing written beside it (14/15).
    assert _dir_snapshot(ws["src"]) == before


def test_audio_visual_mode_requires_audio(ws, capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "")
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new",
                   "--mode", "audio-visual", "--title", "No Audio",
                   "--class", "non-technical-promo"])
    assert rc == 2
    assert "requires at least one supplied audio" in capsys.readouterr().out


def test_hybrid_mode_keeps_footage_spine_contract(ws):
    src = _make_video(ws["src"] / "hybrid.mp4")
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new",
                   "--mode", "hybrid", "--title", "Hybrid Lesson",
                   "--type", "mixed", "--source", str(src)])
    assert rc == 0
    pid = _one_project(ws)
    intake = _intake(ws, pid)
    assert intake["creation_mode"] == "hybrid"
    assert intake["pipeline"] == "boiler-lesson"          # existing pipeline
    assert intake["hybrid_contract"]["no_invented_technical_imagery"] is True
    assert "read-only" in intake["source_policy"]


def test_interactive_menu_defaults_to_recorded(ws, capsys, monkeypatch):
    # EOF on every prompt: mode menu falls back to its default (1 = recorded),
    # then the title prompt fails required input -> loop; so patch input to
    # feed a scripted sequence instead.
    answers = iter(["1", "T", "1", ""])  # mode, title, lesson type, no source
    monkeypatch.setattr("builtins.input", lambda *_: next(answers, ""))
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new"])
    out = capsys.readouterr().out
    assert "Creation method:" in out
    assert rc == 2  # no source given for recorded mode -> honest error
    assert "source footage path is required" in out


# ---------------------------------------------------------------------------
# 6-7: narration governance
# ---------------------------------------------------------------------------

def test_technical_synthetic_voice_guard():
    with pytest.raises(NarrationPolicyError):
        select_engine("chatterbox", technical=True)
    with pytest.raises(NarrationPolicyError):
        select_engine("chatterbox", technical=True, technical_synthetic_override="  ")
    with pytest.raises(NarrationPolicyError):
        select_engine("made-up-engine", technical=False)


def test_explicit_technical_override_is_recorded(ws):
    sel = select_engine("chatterbox", technical=True,
                        technical_synthetic_override="owner approved for demo X")
    assert sel.technical_override is True

    src = _make_video(ws["src"] / "tech.mp4")
    rc = ops.main(["--projects-dir", str(ws["projects"]), "new",
                   "--title", "Tech With Override", "--type", "technical",
                   "--source", str(src),
                   "--technical-synthetic-override", "owner approved 2026-08-21"])
    assert rc == 0
    intake = _intake(ws, _one_project(ws))
    pol = intake["narration_policy"]
    assert pol["technical"] is True
    assert pol["technical_synthetic_override"] == "owner approved 2026-08-21"
    assert pol["synthetic_allowed"] is True


def test_technical_without_override_disallows_synthetic(ws):
    src = _make_video(ws["src"] / "tech2.mp4")
    ops.main(["--projects-dir", str(ws["projects"]), "new",
              "--title", "Tech Plain", "--type", "technical", "--source", str(src)])
    pol = _intake(ws, _one_project(ws))["narration_policy"]
    assert pol["synthetic_allowed"] is False
    assert pol["technical_synthetic_override"] is None
    assert pol["technical_voice_policy"] == "owner_recorded_required"


def test_rejected_engines_never_silently_fallback():
    sel = select_engine("piper", technical=False)
    with pytest.raises(EngineNotWiredError):
        synthesize(sel, text="x", output_path="out.wav")
    sel = select_engine("kokoro", technical=False)
    with pytest.raises(EngineNotWiredError):
        synthesize(sel, text="x", output_path="out.wav")
    sel = select_engine("owner_recorded", technical=True)
    with pytest.raises(EngineNotWiredError):
        synthesize(sel, text="x", output_path="out.wav")


# ---------------------------------------------------------------------------
# 8-9: Chatterbox adapter boundary
# ---------------------------------------------------------------------------

def test_chatterbox_unavailable_is_honest(tmp_path):
    tool = ChatterboxTTSAdapter()
    check = tool.execute({"operation": "check",
                          "runtime_python": str(tmp_path / "missing" / "python.exe")})
    assert check.success and check.data["available"] is False
    assert "not found" in check.data["reason"]

    result = tool.execute({"operation": "synthesize", "text": "Hello",
                           "output_path": str(tmp_path / "o.wav"),
                           "runtime_python": str(tmp_path / "missing" / "python.exe")})
    assert not result.success
    assert "unavailable" in (result.error or "")
    assert not (tmp_path / "o.wav").exists()  # no partial output, no fallback


_STUB_DRIVER = """\
import json, sys, wave, math
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
rate = 24000
n = rate  # 1s
with wave.open(cfg["output_path"], "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
    w.writeframes(b"".join(
        int(0.2 * 32767 * math.sin(2*math.pi*220*i/rate)).to_bytes(2, "little", signed=True)
        for i in range(n)))
# Echo the text so the test can verify what the engine was actually fed.
print(json.dumps({"sample_rate": rate, "samples": n, "fed_text": cfg["text"]}))
"""


def test_chatterbox_adapter_success_boundary_with_stub_runtime(tmp_path, monkeypatch):
    """Adapter boundary with a stub runtime: subprocess protocol, pronunciation
    application to the HIDDEN text only, duration measurement, temp cleanup."""
    monkeypatch.setattr(cbx_mod, "_DRIVER", _STUB_DRIVER)
    monkeypatch.setattr(ChatterboxTTSAdapter, "_capability",
                        lambda self, inputs: {"available": True,
                                              "runtime_python": sys.executable})
    ref = _make_wav(tmp_path / "ref.wav", seconds=0.5)
    out = tmp_path / "narration.wav"
    text = "The training will cover Vaillant, Viessmann and Baxi."
    result = ChatterboxTTSAdapter().execute({
        "operation": "synthesize", "text": text,
        "voice_reference": str(ref), "output_path": str(out)})
    assert result.success, result.error
    assert out.is_file()
    assert result.data["canonical_text"] == text                      # 11
    assert result.data["synthesis_text"] == \
        "The training will cover Vaylant, Veesmuhn and Backsee."      # 10
    assert {s["canonical"] for s in result.data["pronunciation_substitutions"]} == \
        {"Vaillant", "Viessmann", "Baxi"}
    assert result.data["duration_seconds"] == pytest.approx(1.0, abs=0.1)
    # temp driver/job files cleaned up
    assert not list(tmp_path.glob(".chatterbox_*"))


def test_chatterbox_adapter_requires_owner_voice_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(ChatterboxTTSAdapter, "_capability",
                        lambda self, inputs: {"available": True,
                                              "runtime_python": sys.executable})
    result = ChatterboxTTSAdapter().execute({
        "operation": "synthesize", "text": "Hello",
        "voice_reference": str(tmp_path / "nope.wav"),
        "output_path": str(tmp_path / "o.wav")})
    assert not result.success
    assert "voice reference" in result.error


# ---------------------------------------------------------------------------
# 10-13: pronunciation layer
# ---------------------------------------------------------------------------

def test_approved_aliases_substitute_only_in_synthesis_text():
    text = "The training will cover Vaillant, Viessmann and Baxi."
    r = apply_synthesis_aliases(text, PMAP)
    assert r.canonical_text == text
    assert r.synthesis_text == "The training will cover Vaylant, Veesmuhn and Backsee."
    assert len(r.substitutions) == 3


def test_pending_and_unknown_terms_stay_canonical():
    text = "Main and Worcester Bosch and Ideal stay exactly as written."
    r = apply_synthesis_aliases(text, PMAP)
    assert r.synthesis_text == text
    assert r.substitutions == []


def test_aliases_never_leak_into_visible_text():
    canonical = "Vaillant, Viessmann and Baxi are covered."
    assert find_alias_leaks(canonical, PMAP) == []
    leaked = "We cover Vaylant boilers."
    assert find_alias_leaks(leaked, PMAP) == ["Vaylant"]


def test_substitution_respects_word_boundaries():
    r = apply_synthesis_aliases("Baxian is not Baxi.", PMAP)
    assert r.synthesis_text == "Baxian is not Backsee."


def test_map_refuses_canonical_rewrites(tmp_path):
    from lib.pronunciation import PronunciationMapError, load_pronunciation_map as load
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"entries": {"Vaillant": {
        "canonical": "Valiant", "synthesis": "x", "status": "approved"}}}),
        encoding="utf-8")
    with pytest.raises(PronunciationMapError):
        load(bad)


# ---------------------------------------------------------------------------
# 17: final AAC measurement / correction contract
# ---------------------------------------------------------------------------

def test_boundary_true_peak_is_not_certified():
    measured = {"acodec": "aac", "sample_rate": 48000,
                "integrated_lufs": -16.0, "true_peak_dbtp": -1.5}
    ok, reasons = verify_contract(measured)
    assert not ok and any("true peak" in r for r in reasons)


def test_final_master_is_measured_and_conservatively_corrected(tmp_path):
    video = _make_video(tmp_path / "v.mp4", seconds=2)
    # Hot mix: ~-1 dBTP peak, far louder than -16 LUFS -> first encode FAILS.
    mix = _make_wav(tmp_path / "mix.wav", seconds=2.0, amplitude=0.89)
    master = tmp_path / "master.mp4"

    def compose(audio_path: Path):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio_path),
             "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-ar", "48000", "-shortest", str(master)],
            capture_output=True, check=True)

    outcome = compose_with_verified_audio(
        compose=compose, audio_mix=mix, master=master, workdir=tmp_path)
    assert outcome.ok
    assert len(outcome.attempts) >= 2                       # first FAILED
    assert outcome.attempts[0]["ok"] is False
    assert outcome.final_trim_db < 0                        # measured correction
    final = outcome.measured
    assert final["acodec"] == "aac" and final["sample_rate"] == 48000
    assert final["true_peak_dbtp"] <= DEFAULT_CONTRACT["true_peak_max_dbtp"]
    # And the verdict came from measuring the encoded file itself:
    remeasured = measure_encoded_master(master)
    assert remeasured["true_peak_dbtp"] == final["true_peak_dbtp"]


def test_uncorrectable_master_raises_instead_of_passing(tmp_path):
    video = _make_video(tmp_path / "v.mp4", seconds=1)
    mix = _make_wav(tmp_path / "m.wav", seconds=1.0, amplitude=0.5)
    master = tmp_path / "master.mp4"

    def compose(audio_path: Path):  # ignores corrections -> can never pass
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(mix),
             "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-ar", "44100", "-shortest", str(master)],
            capture_output=True, check=True)

    with pytest.raises(MasterContractError):
        compose_with_verified_audio(compose=compose, audio_mix=mix,
                                    master=master, workdir=tmp_path,
                                    max_attempts=2)


# ---------------------------------------------------------------------------
# 18-19: caption contracts
# ---------------------------------------------------------------------------

_SCENES = [
    {"id": "s1", "text": "Something new is coming to Boiler Academy.",
     "narration_at": 0.6, "narration_dur": 2.4},
    {"id": "s2", "text": "The training will cover the major boiler brands, "
                         "including Vaillant, Viessmann and Baxi.",
     "narration_at": 6.6, "narration_dur": 5.6},
]


def test_captions_have_no_orphans_and_stay_in_scene_windows(tmp_path):
    report = build_scene_srt(_SCENES, tmp_path / "c.srt",
                             pronunciation_map=PMAP)
    assert report.cue_count >= 2
    assert report.min_cue_seconds >= 0.7                     # 18
    content = (tmp_path / "c.srt").read_text(encoding="utf-8")
    assert find_alias_leaks(content, PMAP) == []             # 12: canonical only
    assert "Vaillant" in content and "Viessmann" in content and "Baxi" in content
    # 19: every cue sits inside its scene's narration window.
    for block in content.strip().split("\n\n"):
        a, z = block.split("\n")[1].split(" --> ")
        def ts(v):
            h, m, rest = v.split(":")
            s, ms = rest.split(",")
            return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
        inside = any(w["narration_at"] - 0.02 <= ts(a)
                     and ts(z) <= w["narration_at"] + w["narration_dur"] + 0.75
                     for w in _SCENES)
        assert inside, block


def test_caption_builder_rejects_alias_in_visible_text(tmp_path):
    from lib.scene_captions import CaptionContractError
    bad = [{"id": "s1", "text": "We cover Vaylant boilers today, everyone.",
            "narration_at": 0.0, "narration_dur": 3.0}]
    with pytest.raises(CaptionContractError):
        build_scene_srt(bad, tmp_path / "bad.srt", pronunciation_map=PMAP)


# ---------------------------------------------------------------------------
# 20-23: persistence, resume, no fabricated approvals, no auto-publish
# ---------------------------------------------------------------------------

def test_checkpoint_persistence_and_resume_for_generated_mode(ws):
    ops.main(["--projects-dir", str(ws["projects"]), "new",
              "--mode", "generated", "--title", "Persist Test",
              "--class", "non-technical-promo", "--idea", "x"])
    pid = _one_project(ws)
    write_checkpoint(pipeline_dir=ws["projects"], project_id=pid, stage="research",
                     status="in_progress",
                     artifacts={}, pipeline_type="animation",
                     style_playbook="boiler-academy")
    cp = read_checkpoint(ws["projects"], pid, "research")     # resume = disk state
    assert cp["status"] == "in_progress"
    assert cp.get("human_approved") in (False, None)
    # And a completed write without its canonical artifact is REFUSED — the
    # F-1 persistence discipline holds for generated-mode projects too.
    from lib.checkpoint import CheckpointValidationError
    with pytest.raises(CheckpointValidationError):
        write_checkpoint(pipeline_dir=ws["projects"], project_id=pid,
                         stage="research", status="completed", artifacts={},
                         pipeline_type="animation", style_playbook="boiler-academy")


def test_cli_source_never_writes_human_approved():
    """AST proof: the operations CLI (all four modes) never assigns or passes
    human_approved — approvals stay on the governed agent path."""
    tree = ast.parse(Path(ops.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        # Passing human_approved= to anything (e.g. write_checkpoint) is a write.
        if isinstance(node, ast.keyword) and node.arg == "human_approved":
            pytest.fail("operations CLI passes human_approved")
        # Assigning it — bare name or dict/subscript slot — is a write.
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name) and t.id == "human_approved":
                    pytest.fail("operations CLI assigns human_approved")
                if (isinstance(t, ast.Subscript)
                        and isinstance(t.slice, ast.Constant)
                        and t.slice.value == "human_approved"):
                    pytest.fail("operations CLI writes a human_approved key")
    # Reads for status DISPLAY (cp.get(...) and the gate-state summary dict)
    # are legitimate; the write vectors are the keyword/assignment forms above.


def test_no_automatic_publishing_in_new_modules():
    for mod_path in ("scripts/boiler_academy.py", "lib/narration.py",
                     "lib/pronunciation.py", "lib/scene_captions.py",
                     "lib/master_contract.py", "tools/audio/chatterbox_tts.py"):
        source = (REPO_ROOT / mod_path).read_text(encoding="utf-8")
        for marker in ("youtube_upload", "publish_to", "upload(", "requests.post"):
            assert marker not in source, f"{mod_path} contains {marker!r}"


# ---------------------------------------------------------------------------
# 24 + S14: Backlot stays read-only and represents all four modes
# ---------------------------------------------------------------------------

def test_backlot_has_no_write_endpoints():
    for f in (REPO_ROOT / "backlot").glob("*.py"):
        source = f.read_text(encoding="utf-8")
        assert "do_POST" not in source and "do_PUT" not in source \
            and "do_DELETE" not in source, f"{f.name} defines a write endpoint"


def test_all_four_modes_are_discoverable(ws):
    v1 = _make_video(ws["src"] / "a.mp4")
    v2 = _make_video(ws["src"] / "b.mp4")
    au = _make_wav(ws["src"] / "c.wav", seconds=1.0)
    base = ["--projects-dir", str(ws["projects"]), "new"]
    assert ops.main(base + ["--title", "Rec", "--type", "general-training",
                            "--source", str(v1)]) == 0
    assert ops.main(base + ["--mode", "hybrid", "--title", "Hyb", "--type", "mixed",
                            "--source", str(v2)]) == 0
    assert ops.main(base + ["--mode", "generated", "--title", "Gen",
                            "--class", "non-technical-promo", "--idea", "x"]) == 0
    assert ops.main(base + ["--mode", "audio-visual", "--title", "Av",
                            "--class", "non-technical-promo", "--audio", str(au)]) == 0
    found = ops.discover_projects(CFG, ws["projects"])
    assert len(found) == 4
    modes = {json.loads((ws["projects"] / p["project_id"] / "artifacts" / "intake.json")
                        .read_text(encoding="utf-8"))["creation_mode"] for p in found}
    assert modes == {"recorded", "hybrid", "generated", "audio-visual"}


# ---------------------------------------------------------------------------
# 16 + S12: pointer-only delivery configuration
# ---------------------------------------------------------------------------

def test_delivery_is_pointer_first_with_copy_media_false():
    assert CFG["delivery"]["mode"] == "pointers"
    assert CFG["delivery"]["copy_media"] is False


# ---------------------------------------------------------------------------
# S3/S10: honest voice governance and configuration
# ---------------------------------------------------------------------------

def test_voice_governance_is_honest_in_config():
    n = CFG["narration"]
    assert n["technical_voice_policy"] == "owner_recorded_required"
    assert "REJECTED" in n["engines"]["piper"]["status"]
    assert "REJECTED" in n["engines"]["kokoro"]["status"]
    cb = n["engines"]["chatterbox"]["status"]
    assert "EXPERIMENTAL" in cb and "NOT production-approved" in cb


def test_config_has_no_secrets():
    raw = (REPO_ROOT / "config" / "boiler-academy.yaml").read_text(encoding="utf-8")
    for marker in ("api_key", "token", "secret", "password"):
        assert marker not in raw.lower()


# ---------------------------------------------------------------------------
# Optional real-runtime smoke: capability check only (no 500M generation)
# ---------------------------------------------------------------------------

def test_chatterbox_real_runtime_capability_check_if_installed():
    runtime = Path(CFG.get("chatterbox", {}).get("runtime_python", ""))
    if not runtime.is_file():
        pytest.skip("isolated Chatterbox runtime not installed on this machine")
    check = ChatterboxTTSAdapter().execute({"operation": "check"})
    assert check.success
    assert check.data["available"] is True
    assert "watermark" in check.data
