"""Boiler Academy pronunciation-map layer.

One authoritative, reusable separation between what the owner (and every
viewer) SEES and what a TTS engine is FED:

* ``canonical`` text — scripts, captions, storyboards, metadata, UI, delivery
  records. Never rewritten by this module.
* ``synthesis`` text — hidden TTS input only, produced by
  :func:`apply_synthesis_aliases` from owner-APPROVED aliases.

Rules enforced here (and proven by tests/contracts):

* Only entries with ``status == "approved"`` and a non-empty ``synthesis``
  value substitute. ``pending``/``rejected``/unknown terms stay canonical.
* Every substitution is logged in the returned result — nothing is silent.
* Aliases are never invented: the map file is the single source of truth.
* :func:`find_alias_leaks` lets owner-visible surfaces prove no alias ever
  leaked into them.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MAP_PATH = REPO_ROOT / "config" / "boiler-academy-pronunciation.json"


class PronunciationMapError(ValueError):
    """The pronunciation map file is missing or malformed."""


def load_pronunciation_map(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate the authoritative pronunciation map."""
    map_path = Path(path) if path else DEFAULT_MAP_PATH
    if not map_path.is_file():
        raise PronunciationMapError(f"pronunciation map not found: {map_path}")
    try:
        data = json.loads(map_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PronunciationMapError(f"pronunciation map is not valid JSON: {exc}") from exc
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise PronunciationMapError("pronunciation map has no 'entries' object")
    for name, entry in entries.items():
        if entry.get("canonical") != name:
            raise PronunciationMapError(
                f"entry {name!r}: canonical spelling must equal the entry key "
                f"(got {entry.get('canonical')!r}) — canonical text is never rewritten")
        if entry.get("status") == "approved" and not entry.get("synthesis"):
            raise PronunciationMapError(
                f"entry {name!r} is approved but has no synthesis alias")
    return data


@dataclass
class SubstitutionResult:
    canonical_text: str
    synthesis_text: str
    substitutions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.synthesis_text != self.canonical_text


def apply_synthesis_aliases(
    text: str, pronunciation_map: dict[str, Any] | None = None,
) -> SubstitutionResult:
    """Return the hidden TTS synthesis text for ``text``.

    Only approved aliases substitute, on whole-word boundaries. The canonical
    text is returned untouched alongside, and every substitution is logged.
    """
    pmap = pronunciation_map or load_pronunciation_map()
    synthesis = text
    log: list[dict[str, Any]] = []
    # Longest canonical first so multi-word names (e.g. "Worcester Bosch")
    # are matched before any of their component words.
    entries = sorted(pmap["entries"].values(),
                     key=lambda e: len(e["canonical"]), reverse=True)
    for entry in entries:
        if entry.get("status") != "approved" or not entry.get("synthesis"):
            continue  # pending/rejected/unknown terms remain canonical
        pattern = re.compile(rf"\b{re.escape(entry['canonical'])}\b")
        synthesis, count = pattern.subn(entry["synthesis"], synthesis)
        if count:
            log.append({"canonical": entry["canonical"],
                        "alias": entry["synthesis"], "count": count})
    return SubstitutionResult(canonical_text=text, synthesis_text=synthesis,
                              substitutions=log)


def find_alias_leaks(
    text: str, pronunciation_map: dict[str, Any] | None = None,
) -> list[str]:
    """Aliases found in owner-visible text. Must always be empty.

    Call this on captions, scripts, storyboards and delivery metadata to
    prove no hidden synthesis spelling ever leaked into visible content.
    """
    pmap = pronunciation_map or load_pronunciation_map()
    leaks = []
    for entry in pmap["entries"].values():
        alias = entry.get("synthesis")
        if alias and re.search(rf"\b{re.escape(alias)}\b", text):
            leaks.append(alias)
    return leaks
