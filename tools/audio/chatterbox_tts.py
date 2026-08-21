"""Chatterbox TTS adapter — governed boundary around the ISOLATED runtime.

Chatterbox (Resemble AI) is deliberately NOT installed into the accepted
OpenMontage .venv. This tool shells out to the dedicated environment
(default ``D:/OpenMontageData/chatterbox/venv``) so the production system can
use owner-voice synthesis without destabilising accepted dependencies.

Contract (owner-authorised setup pass, 2026-08-21):

* explicit runtime + voice-reference paths — no discovery magic;
* local/offline only (``HF_HUB_OFFLINE=1``); no cloud and no paid fallback of
  any kind — an unavailable runtime is reported honestly, never worked around;
* the Perth implicit AI-audio watermark stays enabled (model default);
* owner-approved pronunciation aliases are applied to the HIDDEN synthesis
  text only; the canonical text is returned untouched in the result;
* measured output duration is returned; stderr is surfaced on failure;
* deterministic output path chosen by the caller; no silent failure.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import yaml

from tools.base_tool import (
    BaseTool, Determinism, ExecutionMode, ToolResult, ToolStability, ToolTier,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_BA_CONFIG = REPO_ROOT / "config" / "boiler-academy.yaml"

_DRIVER = """\
import json, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
import torchaudio
from chatterbox.tts import ChatterboxTTS
model = ChatterboxTTS.from_pretrained(device="cpu")
kwargs = {}
for key in ("exaggeration", "cfg_weight", "temperature"):
    if cfg.get(key) is not None:
        kwargs[key] = cfg[key]
wav = model.generate(cfg["text"], audio_prompt_path=cfg["voice_reference"], **kwargs)
torchaudio.save(cfg["output_path"], wav, model.sr)
print(json.dumps({"sample_rate": model.sr, "samples": int(wav.shape[-1])}))
"""


def _ba_defaults() -> dict[str, Any]:
    try:
        with open(_BA_CONFIG, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        return cfg.get("chatterbox", {}) or {}
    except OSError:
        return {}


class ChatterboxTTSAdapter(BaseTool):
    name = "chatterbox_tts"
    version = "0.1.0"
    tier = ToolTier.VOICE
    capability = "speech_synthesis"
    provider = "chatterbox-local"
    stability = ToolStability.EXPERIMENTAL
    execution_mode = ExecutionMode.SYNC
    determinism = Determinism.STOCHASTIC

    dependencies = ["cmd:ffprobe"]
    install_instructions = (
        "Chatterbox runs in its own isolated environment (see "
        "config/boiler-academy.yaml `chatterbox:`). Do NOT install it into "
        "the accepted OpenMontage .venv."
    )

    input_schema = {
        "type": "object",
        "required": ["operation"],
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["check", "synthesize"],
                "description": "check: report runtime availability honestly. "
                               "synthesize: owner-voice TTS via the isolated runtime.",
            },
            "text": {"type": "string", "description": "Canonical text to speak."},
            "voice_reference": {
                "type": "string",
                "description": "Owner voice-reference WAV (default from config).",
            },
            "output_path": {"type": "string"},
            "runtime_python": {
                "type": "string",
                "description": "Isolated venv python (default from config).",
            },
            "apply_pronunciation": {
                "type": "boolean", "default": True,
                "description": "Apply owner-APPROVED synthesis aliases to the "
                               "hidden TTS text. Canonical text is never changed.",
            },
            "pronunciation_map_path": {"type": "string"},
            "exaggeration": {"type": "number"},
            "cfg_weight": {"type": "number"},
            "temperature": {"type": "number"},
            "timeout_seconds": {"type": "number", "default": 900},
        },
    }

    # ------------------------------------------------------------------

    def _runtime(self, inputs: dict[str, Any]) -> Path:
        raw = inputs.get("runtime_python") or _ba_defaults().get("runtime_python", "")
        return Path(raw) if raw else Path("")

    def _capability(self, inputs: dict[str, Any]) -> dict[str, Any]:
        runtime = self._runtime(inputs)
        if not str(runtime):
            return {"available": False,
                    "reason": "no runtime_python configured (input or "
                              "config/boiler-academy.yaml chatterbox.runtime_python)"}
        if not runtime.is_file():
            return {"available": False, "runtime_python": str(runtime),
                    "reason": f"isolated runtime not found: {runtime}"}
        probe = subprocess.run(
            [str(runtime), "-c", "import chatterbox.tts; print('ok')"],
            capture_output=True, text=True, timeout=120,
        )
        if probe.returncode != 0 or "ok" not in probe.stdout:
            return {"available": False, "runtime_python": str(runtime),
                    "reason": "chatterbox package not importable in the isolated "
                              "runtime", "stderr": (probe.stderr or "")[-500:]}
        return {"available": True, "runtime_python": str(runtime),
                "local_only": True,
                "watermark": "Perth implicit AI-audio watermark (model default, enabled)"}

    def execute(self, inputs: dict[str, Any]) -> ToolResult:
        start = time.time()
        operation = inputs.get("operation")

        if operation == "check":
            cap = self._capability(inputs)
            return ToolResult(success=True, data=cap,
                              duration_seconds=round(time.time() - start, 2))

        if operation != "synthesize":
            return ToolResult(success=False, error=f"unknown operation: {operation!r}")

        text = inputs.get("text")
        output_raw = inputs.get("output_path")
        if not text or not output_raw:
            return ToolResult(success=False,
                              error="synthesize requires 'text' and 'output_path'")

        cap = self._capability(inputs)
        if not cap.get("available"):
            # Honest capability failure. NO cloud fallback, NO other engine.
            return ToolResult(success=False, data=cap,
                              error=f"chatterbox unavailable: {cap.get('reason')}")

        voice_reference = (inputs.get("voice_reference")
                           or _ba_defaults().get("voice_reference", ""))
        if not voice_reference or not Path(voice_reference).is_file():
            return ToolResult(success=False,
                              error=f"voice reference not found: {voice_reference!r} "
                                    "(owner voice reference is required — this tool "
                                    "never substitutes another voice)")

        # Hidden synthesis text: approved aliases only, canonical preserved.
        synthesis_text, substitutions = text, []
        if inputs.get("apply_pronunciation", True):
            from lib.pronunciation import apply_synthesis_aliases, load_pronunciation_map
            pmap = load_pronunciation_map(inputs.get("pronunciation_map_path"))
            sub = apply_synthesis_aliases(text, pmap)
            synthesis_text, substitutions = sub.synthesis_text, sub.substitutions

        output_path = Path(output_raw)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        driver = output_path.parent / f".chatterbox_driver_{output_path.stem}.py"
        job = output_path.parent / f".chatterbox_job_{output_path.stem}.json"
        try:
            driver.write_text(_DRIVER, encoding="utf-8")
            job.write_text(json.dumps({
                "text": synthesis_text,
                "voice_reference": str(Path(voice_reference).resolve()),
                "output_path": str(output_path.resolve()),
                "exaggeration": inputs.get("exaggeration"),
                "cfg_weight": inputs.get("cfg_weight"),
                "temperature": inputs.get("temperature"),
            }), encoding="utf-8")
            env = dict(os.environ, HF_HUB_OFFLINE="1")  # local-only, always
            try:
                proc = subprocess.run(
                    [cap["runtime_python"], str(driver), str(job)],
                    capture_output=True, text=True, env=env,
                    timeout=float(inputs.get("timeout_seconds", 900)),
                )
            except subprocess.TimeoutExpired:
                return ToolResult(success=False,
                                  error=f"chatterbox synthesis timed out after "
                                        f"{inputs.get('timeout_seconds', 900)}s")
            if proc.returncode != 0 or not output_path.is_file():
                tail = "\n".join((proc.stderr or "").splitlines()[-15:])
                return ToolResult(success=False,
                                  error="chatterbox synthesis failed "
                                        f"(exit {proc.returncode}):\n{tail}")
            marker = {}
            for line in (proc.stdout or "").splitlines()[::-1]:
                line = line.strip()
                if line.startswith("{"):
                    try:
                        marker = json.loads(line)
                        break
                    except json.JSONDecodeError:
                        continue
        finally:
            for tmp in (driver, job):
                if tmp.exists():
                    tmp.unlink()

        duration = self._probe_duration(output_path)
        if duration is None:
            return ToolResult(success=False,
                              error=f"output written but unreadable: {output_path}")
        return ToolResult(
            success=True,
            data={
                "output_path": str(output_path),
                "duration_seconds": duration,
                "sample_rate": marker.get("sample_rate"),
                "canonical_text": text,
                "synthesis_text": synthesis_text,
                "pronunciation_substitutions": substitutions,
                "voice_reference": str(voice_reference),
                "engine": "chatterbox (isolated local runtime, offline)",
                "watermark": "Perth implicit AI-audio watermark (model default, enabled)",
            },
            artifacts=[str(output_path)],
            duration_seconds=round(time.time() - start, 2),
        )

    @staticmethod
    def _probe_duration(path: Path) -> float | None:
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(path)],
                capture_output=True, text=True, timeout=60,
            ).stdout.strip()
            return round(float(out), 2)
        except (ValueError, subprocess.SubprocessError):
            return None
