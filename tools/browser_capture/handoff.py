"""OpenMontage handoff — captured MP4s become OWNER SOURCE FOOTAGE.

The capture layer does not run production. It writes a handoff record that
references each selected capture by absolute path + SHA-256 (read-only, never
copied) together with privacy/masking guidance and staleness, and it prints
the exact existing owner command that starts a Hybrid production:

    python scripts/boiler_academy.py new --mode hybrid --title "..." \
        --type platform-update --source <abs.mp4> [--source ...]

With --start the command is executed in-process through scripts/boiler_academy.py
(the accepted entrypoint), and the handoff record is additionally dropped into
projects/<id>/artifacts/ so the production agent sees the masking guidance.
Nothing in the existing Hybrid/Lesson pipeline is reimplemented here.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Optional

from tools.browser_capture.config import REPO_ROOT, CaptureConfig
from tools.browser_capture.manifest import (
    RunManifest, latest_capture_for, now_iso, staleness, verify_video_hash,
)

HANDOFF_VERSION = "1.0"


class HandoffError(RuntimeError):
    pass


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "handoff"


def select_sources(cfg: CaptureConfig, manifest: Optional[RunManifest], journey_ids: list[str],
                   *, current_fingerprint: Optional[str] = None) -> list[dict[str, Any]]:
    """Resolve journey ids to captured records (from the given run or the newest run)."""
    sources: list[dict[str, Any]] = []
    max_age = int(cfg.staleness.get("max_age_days", 30))
    for jid in journey_ids:
        rec: Optional[dict[str, Any]] = None
        run: Optional[RunManifest] = None
        if manifest is not None:
            rec = manifest.journey(jid)
            run = manifest
            if rec and rec.get("status") != "CAPTURED":
                rec = None
        if rec is None:
            found = latest_capture_for(cfg.capture_root, jid)
            if found is None:
                raise HandoffError(f"journey {jid!r} has no CAPTURED video in any run under {cfg.capture_root}")
            run, rec = found
        video = rec.get("video") or {}
        if not video.get("path") or not Path(video["path"]).exists():
            raise HandoffError(f"journey {jid!r}: captured video missing on disk ({video.get('path')})")
        check = verify_video_hash(rec)
        if not check["ok"]:
            raise HandoffError(f"journey {jid!r}: {check['reason']} ({video.get('path')})")
        stale = staleness(rec, max_age_days=max_age, current_fingerprint=current_fingerprint)
        sources.append({
            "journey_id": jid,
            "journey_name": rec.get("journey_name"),
            "production_label": rec.get("production_label"),
            "capture_run_id": run.run_id if run else None,
            "path": str(Path(video["path"]).resolve()),
            "sha256": video.get("sha256"),
            "duration_seconds": (video.get("probe") or {}).get("duration_seconds"),
            "width": (video.get("probe") or {}).get("width"),
            "height": (video.get("probe") or {}).get("height"),
            "fps": (video.get("probe") or {}).get("fps"),
            "captured_at": rec.get("captured_at"),
            "source_url_path": rec.get("entry_path"),
            "privacy_classification": rec.get("classification"),
            "privacy_risk_level": (rec.get("privacy") or {}).get("risk_level"),
            "masking_required": bool(rec.get("masking_required")),
            "masking_regions": rec.get("masking_regions") or [],
            "state_change_occurred": bool(rec.get("state_change_occurred")),
            "channel": rec.get("channel"),          # optional channel metadata (content family)
            "staleness": stale,
        })
    return sources


def build_command(cfg: CaptureConfig, *, title: str, lesson_type: str, sources: list[dict[str, Any]],
                  notes: Optional[str] = None) -> list[str]:
    producer = cfg.handoff.get("producer_script", "scripts/boiler_academy.py")
    cmd = ["python", producer, "new", "--mode", cfg.handoff.get("creation_mode", "hybrid"),
           "--title", title, "--type", lesson_type]
    for s in sources:
        cmd += ["--source", s["path"]]
    if notes:
        cmd += ["--note", notes]
    return cmd


def format_command(cmd: list[str]) -> str:
    # Windows-friendly quoting: wrap args with spaces/backslashes in double quotes.
    parts = []
    for a in cmd:
        if re.search(r"[\s\"]", a) or "\\" in a:
            parts.append('"' + a.replace('"', '\\"') + '"')
        else:
            parts.append(a)
    return " ".join(parts)


def write_handoff_record(cfg: CaptureConfig, *, run_dir: Path, title: str, kind: str, lesson_type: str,
                         sources: list[dict[str, Any]], notes: Optional[str] = None) -> tuple[Path, dict[str, Any]]:
    hid = f"{_slug(title)}-{now_iso()[:19].replace(':', '').replace('-', '')}"
    cmd = build_command(cfg, title=title, lesson_type=lesson_type, sources=sources, notes=notes)
    masking_needed = [s for s in sources if s.get("masking_required")]
    stale = [s for s in sources if (s.get("staleness") or {}).get("status") != "CURRENT"]
    record = {
        "version": HANDOFF_VERSION,
        "record_type": "learning_hub_capture_handoff",
        "handoff_id": hid,
        "created_at": now_iso(),
        "production": {
            "title": title,
            "kind": kind,                       # complete_walkthrough | short_walkthrough
            "creation_mode": cfg.handoff.get("creation_mode", "hybrid"),
            "lesson_type": lesson_type,
            "pipeline_note": "starts through scripts/boiler_academy.py new — the existing Hybrid path; "
                             "this record adds source provenance and masking guidance only",
        },
        "source_policy": cfg.handoff.get("source_policy"),
        "sources": sources,
        "privacy": {
            "masking_required_any": bool(masking_needed),
            "journeys_requiring_masking": [s["journey_id"] for s in masking_needed],
            "instruction": ("Hybrid production must blur/cover the listed masking regions before any delivery; "
                            "the live platform was never altered during capture."
                            if masking_needed else "no masking flagged by capture heuristics; verify visually at G3"),
        },
        "staleness": {
            "any_possibly_stale": bool(stale),
            "journeys": {s["journey_id"]: s["staleness"] for s in sources},
        },
        "command": {"argv": cmd, "display": format_command(cmd)},
    }
    out_dir = run_dir / "handoff"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{hid}.json"
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return path, record


def start_production(record: dict[str, Any], *, projects_dir: Optional[Path] = None) -> dict[str, Any]:
    """Run the accepted owner CLI in-process and drop the handoff beside the intake."""
    scripts_dir = REPO_ROOT / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import boiler_academy as ops  # noqa: WPS433  (accepted entrypoint)

    argv = list(record["command"]["argv"])[2:]   # strip "python scripts/boiler_academy.py"
    if projects_dir is not None:
        argv = ["--projects-dir", str(projects_dir)] + argv
    rc = ops.main(argv)
    if rc != 0:
        raise HandoffError(f"scripts/boiler_academy.py new exited with {rc}")
    pdir = projects_dir or ops.PROJECTS_DIR
    # newest ba- project whose intake references our first source
    newest: Optional[Path] = None
    first_src = record["sources"][0]["path"] if record["sources"] else None
    for d in sorted(Path(pdir).glob("ba-*"), key=lambda p: p.stat().st_mtime, reverse=True):
        intake = d / "artifacts" / "intake.json"
        if intake.exists():
            try:
                data = json.loads(intake.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if any(s.get("path") == first_src for s in data.get("sources", [])):
                newest = d
                break
    if newest is None:
        raise HandoffError("project created but could not be located under the projects dir")
    dest = newest / "artifacts" / "learning-hub-capture-handoff.json"
    dest.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return {"project_id": newest.name, "project_dir": str(newest), "handoff_copy": str(dest)}
