"""Recording post-processing: Playwright WebM -> clean MP4, probe, SHA-256.

Playwright records each page to VP8/WebM at a variable frame rate. The source
footage contract for OpenMontage is H.264 MP4, 1920x1080, constant 30 fps,
yuv420p, silent. ffmpeg does the conversion; nothing else touches the frames.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional


class RecorderError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


@dataclass
class ProbeResult:
    duration_seconds: float
    width: int
    height: int
    fps: float
    codec: str
    has_audio: bool
    size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_rate(rate: str) -> float:
    try:
        if "/" in rate:
            n, d = rate.split("/", 1)
            return round(float(n) / float(d), 3) if float(d) else 0.0
        return round(float(rate), 3)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_video(path: Path) -> ProbeResult:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        raise RecorderError(f"ffprobe failed for {path}: {proc.stderr[-400:]}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None:
        raise RecorderError(f"no video stream in {path}")
    fmt = data.get("format", {})
    duration = float(fmt.get("duration") or v.get("duration") or 0.0)
    return ProbeResult(
        duration_seconds=round(duration, 3),
        width=int(v.get("width") or 0),
        height=int(v.get("height") or 0),
        fps=_parse_rate(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0"),
        codec=str(v.get("codec_name") or "unknown"),
        has_audio=a is not None,
        size_bytes=path.stat().st_size,
    )


def build_transcode_command(src: Path, dst: Path, rec: dict[str, Any], *,
                            trim_lead_seconds: float = 0.0) -> list[str]:
    """ffmpeg command: CFR 30fps H.264 1920x1080 yuv420p, faststart, no audio."""
    width = int(rec.get("width", 1920))
    height = int(rec.get("height", 1080))
    fps = int(rec.get("fps", 30))
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if trim_lead_seconds and trim_lead_seconds > 0:
        cmd += ["-ss", f"{trim_lead_seconds:.3f}"]
    cmd += ["-i", str(src)]
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=white,"
          f"fps={fps},format={rec.get('pix_fmt', 'yuv420p')}")
    cmd += ["-vf", vf, "-fps_mode", "cfr", "-r", str(fps)]
    cmd += ["-c:v", rec.get("video_codec", "libx264"), "-preset", str(rec.get("preset", "medium")),
            "-crf", str(rec.get("crf", 18)), "-pix_fmt", str(rec.get("pix_fmt", "yuv420p"))]
    if not rec.get("audio", False):
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", str(dst)]
    return cmd


def transcode(src: Path, dst: Path, rec: dict[str, Any], *, trim_lead_seconds: float = 0.0,
              timeout: int = 1800) -> ProbeResult:
    if not src.exists() or src.stat().st_size == 0:
        raise RecorderError(f"raw recording missing or empty: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_transcode_command(src, dst, rec, trim_lead_seconds=trim_lead_seconds)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        raise RecorderError(f"ffmpeg transcode failed: {proc.stderr[-600:]}")
    return probe_video(dst)


def finalize_recording(raw_webm: Path, final_mp4: Path, rec: dict[str, Any], *,
                       trim_lead_seconds: float = 0.0) -> dict[str, Any]:
    """Transcode, probe, hash; delete the raw WebM unless keep_raw_webm."""
    probe = transcode(raw_webm, final_mp4, rec, trim_lead_seconds=trim_lead_seconds)
    digest = sha256_file(final_mp4)
    raw_kept: Optional[str] = None
    if rec.get("keep_raw_webm", False):
        raw_kept = str(raw_webm)
    else:
        try:
            raw_webm.unlink()
        except OSError:
            raw_kept = str(raw_webm)
    return {
        "path": str(final_mp4.resolve()),
        "sha256": digest,
        "probe": probe.to_dict(),
        "raw_webm_kept": raw_kept,
        "trim_lead_seconds": round(float(trim_lead_seconds or 0.0), 3),
        "encode": {
            "container": rec.get("container", "mp4"), "video_codec": rec.get("video_codec", "libx264"),
            "crf": rec.get("crf", 18), "preset": rec.get("preset", "medium"),
            "pix_fmt": rec.get("pix_fmt", "yuv420p"), "fps": rec.get("fps", 30),
            "audio": bool(rec.get("audio", False)),
            "note": "Playwright VP8/WebM capture transcoded to constant-frame-rate H.264 by ffmpeg",
        },
    }
