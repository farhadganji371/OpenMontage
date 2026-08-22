"""Capture-run manifest and staleness.

Layout under the capture root (outside Git):

    <capture_root>/
      journey-availability.json        # derived from the latest inspection
      inspections/<ts>.json|.md
      runs/<run-id>/
        manifest.json
        screenshots/<journey-id>/NN-name.png
        videos/<journey-id>.mp4  (videos/raw/*.webm only if keep_raw_webm)
        evidence/<journey-id>.json
        handoff/<handoff-id>.json

The manifest is rewritten after every journey so a crashed run leaves a
truthful record and `capture --resume <run-id>` can skip finished journeys.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

MANIFEST_VERSION = "1.0"
STATUS_PENDING = "PENDING"
STATUS_CAPTURED = "CAPTURED"
STATUS_FAILED = "FAILED"
STATUS_SKIPPED = "SKIPPED"
STATUS_BLOCKED = "BLOCKED"   # refused by policy (state change / not approved)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_run_id(label: str, when: Optional[datetime] = None) -> str:
    when = when or datetime.now(timezone.utc)
    slug = re.sub(r"[^a-z0-9]+", "-", (label or "run").lower()).strip("-")[:32] or "run"
    return f"{when.strftime('%Y%m%d-%H%M%S')}-{slug}"


def ui_fingerprint(title: str, nav_labels: list[str], headings: list[str]) -> str:
    """sha256 of (title + sorted nav labels + headings) — cheap UI-change detector."""
    payload = json.dumps({
        "title": (title or "").strip(),
        "nav": sorted({(s or "").strip().lower() for s in nav_labels if s}),
        "headings": [(h or "").strip() for h in headings],
    }, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class RunManifest:
    def __init__(self, run_dir: Path, data: dict[str, Any]) -> None:
        self.run_dir = run_dir
        self.data = data

    # ----- construction -----
    @classmethod
    def create(cls, capture_root: Path, run_id: str, *, base_host: str, journeys: list[dict[str, Any]],
               config_summary: dict[str, Any], session_note: str = "") -> "RunManifest":
        run_dir = capture_root / "runs" / run_id
        for sub in ("screenshots", "videos", "evidence", "handoff"):
            (run_dir / sub).mkdir(parents=True, exist_ok=True)
        data = {
            "version": MANIFEST_VERSION,
            "record_type": "learning_hub_capture_run",
            "run_id": run_id,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "base_host": base_host,
            "member_perspective": "demo member account; no admin controls; live platform is authoritative",
            "read_only_policy": "no state-changing actions unless journey is owner-approved AND --allow-state-change",
            "session_note": session_note,
            "config": config_summary,
            "journeys": {j["id"]: {
                "journey_id": j["id"], "journey_name": j["name"], "number": j["number"],
                "production_label": j.get("production_label"),
                "status": STATUS_PENDING,
                "declared_state_change": j.get("state_change", "none"),
                "expected_privacy": j.get("expected_privacy", "low"),
            } for j in journeys},
            "order": [j["id"] for j in journeys],
            "summary": {"captured": 0, "failed": 0, "skipped": 0, "blocked": 0, "pending": len(journeys)},
        }
        m = cls(run_dir, data)
        m.save()
        return m

    @classmethod
    def load(cls, run_dir: Path) -> "RunManifest":
        p = run_dir / "manifest.json"
        if not p.exists():
            raise FileNotFoundError(f"no manifest.json in {run_dir}")
        return cls(run_dir, json.loads(p.read_text(encoding="utf-8")))

    @property
    def path(self) -> Path:
        return self.run_dir / "manifest.json"

    @property
    def run_id(self) -> str:
        return self.data["run_id"]

    # ----- updates -----
    def set_journey(self, journey_id: str, record: dict[str, Any]) -> None:
        cur = self.data["journeys"].setdefault(journey_id, {"journey_id": journey_id})
        cur.update(record)
        self._recount()
        self.save()

    def add_pending(self, journey: dict[str, Any]) -> None:
        if journey["id"] not in self.data["journeys"]:
            self.data["journeys"][journey["id"]] = {
                "journey_id": journey["id"], "journey_name": journey["name"], "number": journey["number"],
                "production_label": journey.get("production_label"), "status": STATUS_PENDING,
                "declared_state_change": journey.get("state_change", "none"),
                "expected_privacy": journey.get("expected_privacy", "low"),
            }
            self.data["order"].append(journey["id"])
            self._recount()
            self.save()

    def _recount(self) -> None:
        counts = {"captured": 0, "failed": 0, "skipped": 0, "blocked": 0, "pending": 0}
        for rec in self.data["journeys"].values():
            st = rec.get("status", STATUS_PENDING)
            key = {STATUS_CAPTURED: "captured", STATUS_FAILED: "failed", STATUS_SKIPPED: "skipped",
                   STATUS_BLOCKED: "blocked"}.get(st, "pending")
            counts[key] += 1
        self.data["summary"] = counts

    def save(self) -> None:
        self.data["updated_at"] = now_iso()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ----- queries -----
    def journey(self, journey_id: str) -> Optional[dict[str, Any]]:
        return self.data["journeys"].get(journey_id)

    def captured_ids(self) -> list[str]:
        return [jid for jid in self.data["order"]
                if self.data["journeys"].get(jid, {}).get("status") == STATUS_CAPTURED]


# ---------------------------------------------------------------------------
# Run discovery + staleness
# ---------------------------------------------------------------------------

def list_runs(capture_root: Path) -> list[RunManifest]:
    runs_dir = capture_root / "runs"
    if not runs_dir.exists():
        return []
    out: list[RunManifest] = []
    for d in sorted(runs_dir.iterdir()):
        if d.is_dir() and (d / "manifest.json").exists():
            try:
                out.append(RunManifest.load(d))
            except (json.JSONDecodeError, OSError):
                continue
    return out


def latest_run(capture_root: Path) -> Optional[RunManifest]:
    runs = list_runs(capture_root)
    return runs[-1] if runs else None


def resolve_run(capture_root: Path, ref: str) -> RunManifest:
    if ref in ("latest", "last", ""):
        m = latest_run(capture_root)
        if m is None:
            raise FileNotFoundError(f"no capture runs under {capture_root / 'runs'}")
        return m
    d = capture_root / "runs" / ref
    if not d.exists():
        raise FileNotFoundError(f"capture run {ref!r} not found under {capture_root / 'runs'}")
    return RunManifest.load(d)


def latest_capture_for(capture_root: Path, journey_id: str) -> Optional[tuple[RunManifest, dict[str, Any]]]:
    """Newest CAPTURED record of a journey across runs."""
    for m in reversed(list_runs(capture_root)):
        rec = m.journey(journey_id)
        if rec and rec.get("status") == STATUS_CAPTURED and rec.get("video", {}).get("path"):
            return m, rec
    return None


def staleness(record: dict[str, Any], *, max_age_days: int, current_fingerprint: Optional[str] = None,
              now: Optional[datetime] = None) -> dict[str, Any]:
    """Never silently current: returns status CURRENT | POSSIBLY_STALE | UNKNOWN + reasons."""
    now = now or datetime.now(timezone.utc)
    reasons: list[str] = []
    captured_at = record.get("captured_at")
    age_days: Optional[float] = None
    if captured_at:
        try:
            dt = datetime.fromisoformat(captured_at)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = round((now - dt).total_seconds() / 86400.0, 2)
            if age_days > max_age_days:
                reasons.append(f"capture is {age_days:.0f} days old (limit {max_age_days})")
        except ValueError:
            reasons.append("captured_at unreadable")
    else:
        reasons.append("no captured_at recorded")
    fp = record.get("ui_fingerprint")
    if current_fingerprint and fp and current_fingerprint != fp:
        reasons.append("Learning Hub UI fingerprint changed since this capture")
    video = record.get("video") or {}
    path = video.get("path")
    if path and not Path(path).exists():
        reasons.append("video file is missing on disk")
    other = [r for r in reasons if not r.startswith("no captured_at")]
    if other:
        status = "POSSIBLY_STALE"
    elif age_days is None:
        status = "UNKNOWN"
    else:
        status = "CURRENT"
    return {"status": status, "age_days": age_days, "reasons": reasons,
            "checked_against_fingerprint": bool(current_fingerprint)}


def verify_video_hash(record: dict[str, Any]) -> dict[str, Any]:
    """Re-hash the referenced file and compare with the manifest."""
    from tools.browser_capture.recorder import sha256_file
    video = record.get("video") or {}
    path = video.get("path")
    if not path or not Path(path).exists():
        return {"ok": False, "reason": "video missing", "path": path}
    actual = sha256_file(Path(path))
    ok = actual == video.get("sha256")
    return {"ok": ok, "path": path, "recorded": video.get("sha256"), "actual": actual,
            "reason": None if ok else "SHA-256 mismatch — file changed since capture"}
