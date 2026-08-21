"""Final-master audio contract: measure the ENCODED file, never assume.

Promoted from the owner-use and promo productions, where the first encode
failed the true-peak contract twice in ways no filter-chain reasoning
predicted (loudnorm overshoot on gappy speech; AAC intersample overshoot;
boundary-rounding false passes). The rule is therefore structural:

* acceptance is decided ONLY by measuring the final encoded master
  (ffprobe + ebur128 true-peak) — never by construction;
* a failing encode is corrected CONSERVATIVELY (measured static trim, just
  enough plus a small margin) and RE-MEASURED;
* a boundary result (true peak within display-rounding of the limit) is not
  certified — it is corrected and re-measured like any failure.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# Owner acceptance: 48 kHz AAC, ~-16 LUFS integrated, final TP <= -1.5 dBTP.
DEFAULT_CONTRACT: dict[str, Any] = {
    "codec": "aac",
    "sample_rate": 48000,
    "integrated_lufs_target": -16.0,
    "integrated_lufs_min": -17.2,
    "integrated_lufs_max": -14.8,
    "true_peak_max_dbtp": -1.5,
    # Do not certify a TP within this distance of the limit: one-decimal
    # ebur128 display rounding can hide a real failure.
    "true_peak_boundary_guard": 0.05,
    # Corrections aim the peak here, leaving real margin under the limit.
    "true_peak_correction_target": -1.8,
}


class MasterContractError(RuntimeError):
    """The final encoded master could not be brought into contract."""


def measure_encoded_master(path: str | Path) -> dict[str, Any]:
    """Measure the final ENCODED file: stream facts + ebur128 with true peak."""
    path = Path(path)
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
         str(path)], capture_output=True, text=True, timeout=120).stdout)
    vstream = next((s for s in probe["streams"] if s["codec_type"] == "video"), {})
    astream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    eb = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a",
         "-filter:a", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600).stderr
    tail = eb[eb.rfind("Summary:"):]
    lufs = float(re.search(r"I:\s+(-?[\d.]+) LUFS", tail).group(1))
    tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail).group(1))
    fps = 0.0
    if vstream.get("avg_frame_rate") and "/" in vstream["avg_frame_rate"]:
        num, den = vstream["avg_frame_rate"].split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    return {
        "resolution": (f"{vstream.get('width')}x{vstream.get('height')}"
                       if vstream else None),
        "fps": round(fps, 3),
        "vcodec": vstream.get("codec_name"),
        "acodec": astream["codec_name"],
        "sample_rate": int(astream["sample_rate"]),
        "duration": round(float(probe["format"]["duration"]), 2),
        "size": int(probe["format"]["size"]),
        "integrated_lufs": lufs,
        "true_peak_dbtp": tp,
        "measured_on": "final encoded master (ffprobe + ebur128 peak=true)",
    }


def verify_contract(measured: dict[str, Any],
                    contract: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    """Judge a measurement. A boundary-riding true peak does not pass."""
    c = {**DEFAULT_CONTRACT, **(contract or {})}
    reasons = []
    if measured["acodec"] != c["codec"]:
        reasons.append(f"codec {measured['acodec']} != {c['codec']}")
    if measured["sample_rate"] != c["sample_rate"]:
        reasons.append(f"sample rate {measured['sample_rate']} != {c['sample_rate']}")
    tp_limit = c["true_peak_max_dbtp"] - c["true_peak_boundary_guard"]
    if measured["true_peak_dbtp"] > tp_limit:
        reasons.append(
            f"true peak {measured['true_peak_dbtp']} dBTP exceeds "
            f"{c['true_peak_max_dbtp']} (boundary guard {c['true_peak_boundary_guard']})")
    if not (c["integrated_lufs_min"] <= measured["integrated_lufs"]
            <= c["integrated_lufs_max"]):
        reasons.append(
            f"integrated {measured['integrated_lufs']} LUFS outside "
            f"[{c['integrated_lufs_min']}, {c['integrated_lufs_max']}]")
    return (not reasons, reasons)


@dataclass
class ContractOutcome:
    ok: bool
    measured: dict[str, Any]
    attempts: list[dict[str, Any]] = field(default_factory=list)
    final_trim_db: float = 0.0


def compose_with_verified_audio(
    *,
    compose: Callable[[Path], Any],
    audio_mix: str | Path,
    master: str | Path,
    contract: dict[str, Any] | None = None,
    max_attempts: int = 4,
    workdir: str | Path | None = None,
) -> ContractOutcome:
    """Compose, MEASURE the final encode, correct conservatively, re-measure.

    ``compose(audio_path)`` performs the caller's composition (video source,
    captions, output path are the caller's concern) writing ``master``. Each
    attempt is measured on the real encoded file; on failure a measured
    static trim (never a blanket attenuation, never a re-normalize) is
    applied to a COPY of the mix and composition is retried. Raises
    :class:`MasterContractError` when the contract cannot be met.
    """
    c = {**DEFAULT_CONTRACT, **(contract or {})}
    audio_mix, master = Path(audio_mix), Path(master)
    workdir = Path(workdir) if workdir else audio_mix.parent
    attempts: list[dict[str, Any]] = []
    audio, trim_db = audio_mix, 0.0

    for attempt in range(1, max_attempts + 1):
        compose(audio)
        if not master.is_file():
            raise MasterContractError(f"composition produced no master at {master}")
        measured = measure_encoded_master(master)
        ok, reasons = verify_contract(measured, c)
        attempts.append({"attempt": attempt, "trim_db": trim_db,
                         **measured, "ok": ok, "reasons": reasons})
        if ok:
            return ContractOutcome(ok=True, measured=measured,
                                   attempts=attempts, final_trim_db=trim_db)
        # Conservative measured correction: just enough for the tighter of
        # the two constraints, with margin — never a big blind cut.
        extra = max(measured["true_peak_dbtp"] - c["true_peak_correction_target"],
                    measured["integrated_lufs"] - c["integrated_lufs_target"],
                    0.2)
        trim_db = round(trim_db - extra, 1)
        trimmed = workdir / f"{audio_mix.stem}_trim{abs(trim_db):.1f}db.wav"
        proc = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(audio_mix),
             "-af", f"volume={trim_db}dB", "-ar", str(c["sample_rate"]),
             "-c:a", "pcm_s16le", str(trimmed)],
            capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            raise MasterContractError(
                f"correction trim failed: {(proc.stderr or '')[-300:]}")
        audio = trimmed

    raise MasterContractError(
        "final encoded master still fails the audio contract after "
        f"{max_attempts} measured attempts: {attempts[-1]['reasons']}")
