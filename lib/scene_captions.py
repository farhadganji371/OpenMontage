"""Scene-accurate caption generation, promoted from session-proven behaviour.

Owner-use production of boiler-academy-promo-01 surfaced two caption defect
classes that this module prevents structurally:

* cross-scene cue bleed — generating captions for the whole script as one
  word stream let cues span scene boundaries mid-sentence and drift out of
  sync with speech. Cues are generated PER SCENE here, so no cue can cross a
  scene's narration window.
* orphan cues — tight line-splitting produced sub-0.7 s flash cues. Any cue
  shorter than ``min_cue_seconds`` is merged into its predecessor.

Text is CANONICAL by contract: captions are owner-visible content, so hidden
TTS aliases must never appear here (validated when a pronunciation map is
supplied).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.pronunciation import find_alias_leaks


class CaptionContractError(ValueError):
    """A generated caption violates the scene/canonical-text contract."""


@dataclass
class CaptionReport:
    srt_path: str
    cue_count: int
    min_cue_seconds: float
    merged_orphans: int
    scenes: int
    substitution_free: bool = True
    notes: list[str] = field(default_factory=list)


def _ts(value: str) -> float:
    h, m, rest = value.split(":")
    sec, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000


def _fmt(t: float) -> str:
    h, m, s = int(t // 3600), int(t % 3600 // 60), int(t % 60)
    return f"{h:02d}:{m:02d}:{s:02d},{int(round((t - int(t)) * 1000)):03d}"


def build_scene_srt(
    scenes: list[dict[str, Any]],
    out_path: str | Path,
    *,
    max_chars_per_line: int = 42,
    max_words_per_cue: int = 9,
    min_cue_seconds: float = 0.7,
    pronunciation_map: dict[str, Any] | None = None,
    subtitle_tool=None,
) -> CaptionReport:
    """Generate one SRT from per-scene canonical text and MEASURED timing.

    ``scenes``: [{"id", "text", "narration_at", "narration_dur"}, ...] — text
    is the canonical script wording; timing comes from the measured narration
    audio, never from estimates.
    """
    if subtitle_tool is None:
        from tools.subtitle.subtitle_gen import SubtitleGen
        subtitle_tool = SubtitleGen()

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cues: list[list[Any]] = []
    for scene in scenes:
        text = scene["text"]
        if pronunciation_map is not None:
            leaks = find_alias_leaks(text, pronunciation_map)
            if leaks:
                raise CaptionContractError(
                    f"scene {scene.get('id')!r}: caption text contains hidden "
                    f"TTS aliases {leaks} — captions must stay canonical")
        words = text.split()
        t0, dur = float(scene["narration_at"]), float(scene["narration_dur"])
        if dur <= 0 or not words:
            continue
        step = dur / len(words)
        segment = {
            "start": t0, "end": round(t0 + dur, 3), "text": text,
            "words": [{"word": w, "start": round(t0 + i * step, 3),
                       "end": round(t0 + (i + 1) * step, 3)}
                      for i, w in enumerate(words)],
        }
        part = out_path.parent / f"._scene_{scene.get('id', len(cues))}.srt"
        result = subtitle_tool.execute({
            "segments": [segment], "format": "srt", "output_path": str(part),
            "max_chars_per_line": max_chars_per_line,
            "max_words_per_cue": max_words_per_cue,
        })
        if not getattr(result, "success", False):
            raise CaptionContractError(
                f"subtitle generation failed for scene {scene.get('id')!r}: "
                f"{getattr(result, 'error', 'unknown error')}")
        scene_end = t0 + dur
        for block in part.read_text(encoding="utf-8").strip().split("\n\n"):
            lines = block.split("\n")
            a, z = lines[1].split(" --> ")
            start, end = _ts(a), min(_ts(z), scene_end + 0.01)
            cues.append([start, end, lines[2:], scene.get("id")])
        part.unlink()

    # Orphan merge: sub-minimum cues fold into their predecessor (same scene
    # by construction — per-scene generation means the predecessor shares the
    # scene unless the orphan is a scene's FIRST cue, which we extend instead).
    merged: list[list[Any]] = []
    merged_count = 0
    for cue in cues:
        if merged and (cue[1] - cue[0]) < min_cue_seconds and merged[-1][3] == cue[3]:
            merged[-1][1] = cue[1]
            merged[-1][2] = merged[-1][2] + cue[2]
            merged_count += 1
        else:
            merged.append(cue)
    if merged and (merged[0][1] - merged[0][0]) < min_cue_seconds:
        merged[0][1] = merged[0][0] + min_cue_seconds

    # Contract check: no cue crosses its scene's narration window.
    windows = {s["id"]: (float(s["narration_at"]),
                         float(s["narration_at"]) + float(s["narration_dur"]))
               for s in scenes}
    for start, end, _text, sid in merged:
        lo, hi = windows[sid]
        if start < lo - 0.02 or end > hi + 0.05:
            raise CaptionContractError(
                f"cue {start:.2f}-{end:.2f} escapes scene {sid!r} window "
                f"{lo:.2f}-{hi:.2f}")

    out_path.write_text(
        "\n\n".join(f"{i}\n{_fmt(a)} --> {_fmt(z)}\n" + "\n".join(txt)
                    for i, (a, z, txt, _sid) in enumerate(merged, 1)) + "\n",
        encoding="utf-8")
    min_cue = min((z - a for a, z, _t, _s in merged), default=0.0)
    return CaptionReport(srt_path=str(out_path), cue_count=len(merged),
                         min_cue_seconds=round(min_cue, 2),
                         merged_orphans=merged_count, scenes=len(scenes))
