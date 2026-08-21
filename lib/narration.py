"""Narration-engine abstraction and voice governance for Boiler Academy.

One place that answers: which narration engines exist, what is their honest
evidence status, and is a given engine ALLOWED for this content?

Policy (owner decisions, recorded in config/boiler-academy.yaml `narration:`):

* Genuine technical teaching uses the owner's/instructor's REAL recorded
  voice. A synthetic engine on technical content requires an explicit owner
  override recorded in the project — no flag, no synthesis.
* Non-technical content may use approved synthetic local narration.
* There is NO silent fallback between engines. An engine failure is an error
  the caller sees; it never becomes a different engine's output.
* Engine statuses are evidence, not marketing: Piper and Kokoro remain
  installed-and-rejected for the current promo; Chatterbox is the preferred
  EXPERIMENTAL engine and is not production-approved until the final
  acceptance campaign passes.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
_BA_CONFIG = REPO_ROOT / "config" / "boiler-academy.yaml"

KNOWN_ENGINES = ("owner_recorded", "piper", "kokoro", "chatterbox")
SYNTHETIC_ENGINES = ("piper", "kokoro", "chatterbox")


class NarrationPolicyError(PermissionError):
    """The requested engine is not allowed for this content class."""


class EngineNotWiredError(RuntimeError):
    """The engine is recognized but has no governed production synthesis path."""


def load_narration_config(path: str | Path | None = None) -> dict[str, Any]:
    with open(Path(path) if path else _BA_CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    return cfg.get("narration", {}) or {}


@dataclass
class EngineSelection:
    engine: str
    kind: str                 # "recorded" | "synthetic"
    status: str               # honest evidence line from config
    technical_override: bool  # True only when an explicit owner override applied


def select_engine(
    engine: str,
    *,
    technical: bool,
    technical_synthetic_override: str | None = None,
    narration_cfg: dict[str, Any] | None = None,
) -> EngineSelection:
    """Validate an engine choice against the voice policy.

    ``technical_synthetic_override`` must be the owner's explicit recorded
    justification (a non-empty string stored in the project) to allow a
    synthetic engine on technical content.
    """
    cfg = narration_cfg if narration_cfg is not None else load_narration_config()
    engines = cfg.get("engines", {}) or {}
    if engine not in KNOWN_ENGINES:
        raise NarrationPolicyError(
            f"unknown narration engine {engine!r}; known: {', '.join(KNOWN_ENGINES)}")

    entry = engines.get(engine, {}) or {}
    kind = entry.get("kind", "synthetic" if engine in SYNTHETIC_ENGINES else "recorded")
    override_applied = False
    if technical and kind == "synthetic":
        if not (technical_synthetic_override and technical_synthetic_override.strip()):
            raise NarrationPolicyError(
                "technical Boiler Academy content requires the owner's real "
                "recorded voice; a synthetic engine needs an explicit owner "
                "override recorded in the project (none was provided)")
        override_applied = True
    return EngineSelection(engine=engine, kind=kind,
                           status=str(entry.get("status", "unrecorded")),
                           technical_override=override_applied)


def synthesize(
    selection: EngineSelection,
    *,
    text: str,
    output_path: str | Path,
    voice_reference: str | Path | None = None,
    **engine_kwargs: Any,
):
    """Run the selected engine. Failures surface; nothing falls back.

    Returns the engine ToolResult. Only ``chatterbox`` has a governed
    synthesis path today; ``owner_recorded`` is not a synthesis engine, and
    Piper/Kokoro are recognized-but-rejected (their runtimes are preserved as
    evaluation evidence, not wired into production).
    """
    if selection.engine == "owner_recorded":
        raise EngineNotWiredError(
            "owner_recorded is not a synthesis engine — supply the owner's "
            "recorded audio as a read-only source instead")
    if selection.engine in ("piper", "kokoro"):
        raise EngineNotWiredError(
            f"{selection.engine} is installed as evaluation evidence but is "
            "REJECTED for current production and has no governed synthesis "
            "path; there is no automatic fallback — choose an approved engine "
            "explicitly")
    # chatterbox
    from tools.audio.chatterbox_tts import ChatterboxTTSAdapter
    inputs: dict[str, Any] = {"operation": "synthesize", "text": text,
                              "output_path": str(output_path)}
    if voice_reference:
        inputs["voice_reference"] = str(voice_reference)
    inputs.update(engine_kwargs)
    result = ChatterboxTTSAdapter().execute(inputs)
    # No retry with a different engine, no downgrade: the caller sees this.
    return result
