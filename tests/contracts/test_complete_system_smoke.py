"""Deterministic end-to-end smoke of the complete production system (S5).

One generated-mode production on synthetic fixtures, exercising the REAL
chain: CLI intake -> measured narration timing -> F-5 mix -> per-scene
canonical captions -> FFmpeg composition -> MEASURED final-AAC contract ->
governed checkpoints -> publish gate left awaiting_human.

No owner content is rendered, no owner gate is approved, no Chatterbox
generation runs (narration is a fixture WAV standing in at the same
boundary), and nothing is published. Everything is $0 and local.
"""
from __future__ import annotations

import json
import math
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
from lib.master_contract import compose_with_verified_audio  # noqa: E402
from lib.pronunciation import find_alias_leaks, load_pronunciation_map  # noqa: E402
from lib.scene_captions import build_scene_srt  # noqa: E402
from tools.audio.audio_mixer import AudioMixer  # noqa: E402
from tools.video.video_compose import VideoCompose  # noqa: E402

PMAP = load_pronunciation_map()

SCENES = [
    {"id": "s1", "text": "Something new is coming to Boiler Academy."},
    {"id": "s2", "text": "The training will cover the major boiler brands, "
                         "including Vaillant, Viessmann and Baxi."},
]


def _speechish_wav(path: Path, seconds: float, rate=24000) -> Path:
    """Amplitude-modulated tone — enough dynamics for loudnorm to behave."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(seconds * rate)
    frames = bytearray()
    for i in range(n):
        env = 0.35 * (0.55 + 0.45 * math.sin(2 * math.pi * 3.1 * i / rate))
        v = int(env * 32767 * math.sin(2 * math.pi * 210 * i / rate))
        frames += v.to_bytes(2, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


def test_generated_mode_end_to_end_smoke(tmp_path):
    projects = tmp_path / "projects"

    # 1. Owner CLI: generated mode, no source footage, non-technical class.
    rc = ops.main(["--projects-dir", str(projects), "new",
                   "--mode", "generated", "--title", "Smoke Promo",
                   "--class", "non-technical-promo", "--idea", "series announcement"])
    assert rc == 0
    pid = next(p.name for p in projects.iterdir() if p.is_dir())
    pdir = projects / pid

    # 2. Narration fixtures at the engine boundary + MEASURED timing.
    durs = {}
    for i, scene in enumerate(SCENES):
        wav = _speechish_wav(pdir / "assets" / "audio" / f"{scene['id']}.wav",
                             seconds=2.0 + i)
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(wav)], capture_output=True, text=True).stdout
        durs[scene["id"]] = round(float(out), 2)

    t, timings = 0.0, {}
    for scene in SCENES:
        dur = durs[scene["id"]] + 2.0
        timings[scene["id"]] = {"start": round(t, 2),
                                "narration_at": round(t + 0.6, 2),
                                "narration_dur": durs[scene["id"]],
                                "end": round(t + dur, 2)}
        t += dur
    total = round(t, 2)

    # 3. F-5 mix through the corrected production chain.
    mix = pdir / "assets" / "audio" / "mix.wav"
    result = AudioMixer().execute({
        "operation": "full_mix",
        "tracks": [{"path": str(pdir / "assets" / "audio" / f"{s['id']}.wav"),
                    "role": "speech",
                    "start_seconds": timings[s["id"]]["narration_at"]}
                   for s in SCENES],
        "ducking": {"enabled": False}, "normalize": True,
        "loudnorm_target": -16, "target_duration": total,
        "output_path": str(mix)})
    assert result.success, result.error

    # 4. Per-scene canonical captions — no orphans, no alias leaks.
    srt = pdir / "assets" / "subtitles" / "smoke.srt"
    report = build_scene_srt(
        [{**s, **timings[s["id"]]} for s in SCENES], srt,
        pronunciation_map=PMAP)
    assert report.min_cue_seconds >= 0.7
    assert find_alias_leaks(srt.read_text(encoding="utf-8"), PMAP) == []

    # 5. Designed-visual stand-in + composition with burned captions.
    visual = pdir / "renders" / "visual.mp4"
    visual.parent.mkdir(exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", f"color=c=navy:s=640x360:d={total}:r=30",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(visual)],
        capture_output=True, check=True)
    master = pdir / "renders" / "smoke_master.mp4"

    def compose(audio_path: Path):
        r = VideoCompose().execute({
            "operation": "compose",
            "edit_decisions": {"version": "1.0", "render_runtime": "ffmpeg",
                               "cuts": [{"id": "m", "source": str(visual),
                                         "in_seconds": 0.0, "out_seconds": total}]},
            "audio_path": str(audio_path), "subtitle_path": str(srt),
            "output_path": str(master), "crf": 28})
        assert r.success, r.error

    # 6. MEASURED final-AAC contract (corrects + re-measures if needed).
    outcome = compose_with_verified_audio(
        compose=compose, audio_mix=mix, master=master, workdir=pdir / "assets" / "audio")
    assert outcome.ok
    assert outcome.measured["acodec"] == "aac"
    assert outcome.measured["sample_rate"] == 48000
    assert outcome.measured["true_peak_dbtp"] <= -1.5

    # 7. Governed checkpoints: progress persists, prerequisites are enforced,
    # and the gate is NOT approved by anything in this system.
    from lib.checkpoint import CheckpointValidationError
    write_checkpoint(pipeline_dir=projects, project_id=pid, stage="research",
                     status="in_progress", artifacts={},
                     pipeline_type="animation", style_playbook="boiler-academy")
    cp = read_checkpoint(projects, pid, "research")           # resume = disk state
    assert cp["status"] == "in_progress"
    assert cp.get("human_approved") in (False, None)          # nothing fabricated
    with pytest.raises(CheckpointValidationError):
        # A gate cannot even be STAGED without its canonical artifact.
        write_checkpoint(pipeline_dir=projects, project_id=pid, stage="research",
                         status="awaiting_human", artifacts={},
                         pipeline_type="animation", style_playbook="boiler-academy",
                         human_approval_required=True, human_approved=False)
    with pytest.raises(CheckpointValidationError):
        # A later stage cannot reach its gate past an incomplete predecessor.
        write_checkpoint(pipeline_dir=projects, project_id=pid, stage="proposal",
                         status="awaiting_human", artifacts={},
                         pipeline_type="animation", style_playbook="boiler-academy",
                         human_approval_required=True, human_approved=False)

    # 8. Nothing was delivered or published; master stays under renders/.
    assert not (pdir / "delivery" / "lesson-master.json").exists()
    assert master.is_file()
