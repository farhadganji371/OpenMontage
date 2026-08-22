"""Journey runner — records each approved journey as its own clean source video.

Per journey: new page (own Playwright video) -> steps under the read-only
policy -> screenshots/evidence -> close page -> transcode to MP4 1920x1080/30fps
-> SHA-256 -> manifest row. The manifest is saved after every journey, so a
crash leaves a truthful partial run and `--resume` can continue it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable, Optional

from tools.browser_capture.channels import channel_capturability
from tools.browser_capture.config import CaptureConfig
from tools.browser_capture.driver import BrowserDriver, SessionExpired, StepResult
from tools.browser_capture.inspector import (
    CAPTURABLE, channel_status, is_empty, probe_session, read_availability,
)
from tools.browser_capture.journeys import Journey
from tools.browser_capture.manifest import (
    STATUS_BLOCKED, STATUS_CAPTURED, STATUS_FAILED, STATUS_SKIPPED, RunManifest, make_run_id, now_iso,
    ui_fingerprint,
)
from tools.browser_capture.policy import validate_journey_actions
from tools.browser_capture.privacy import CLASS_PRIVACY, PrivacyFindings, analyse_scan, merge_findings
from tools.browser_capture.recorder import RecorderError, ffmpeg_available, finalize_recording


class CaptureError(RuntimeError):
    pass


def _slug_name(i: int, name: str) -> str:
    import re
    s = re.sub(r"[^a-z0-9]+", "-", (name or "shot").lower()).strip("-")[:40] or "shot"
    return f"{i:02d}-{s}.png"


def run_steps(driver: BrowserDriver, cfg: CaptureConfig, journey: Journey, *, shots_dir: Path,
              preferred_entry: Optional[dict[str, Any]], log: Callable[[str], None]) -> dict[str, Any]:
    """Execute a journey's steps; returns evidence dict (never raises for step failures)."""
    steps_log: list[dict[str, Any]] = []
    findings: list[PrivacyFindings] = []
    shot_index = 0
    entry_path: Optional[str] = None
    fingerprint: Optional[str] = None
    first_paint_at: Optional[float] = None
    fatal: Optional[str] = None
    deadline = time.monotonic() + float(cfg.recording.get("max_journey_seconds", 600))

    for n, step in enumerate(journey.steps, 1):
        if time.monotonic() > deadline:
            fatal = "journey exceeded max_journey_seconds"
            break
        action = step.get("action")
        optional = bool(step.get("optional", False))
        r: StepResult
        try:
            if action == "open_area":
                r = driver.open_area(nav_names=journey.nav_names, candidate_paths=journey.candidate_paths,
                                     preferred=preferred_entry)
                if r.ok:
                    from urllib.parse import urlsplit
                    entry_path = urlsplit(driver.current_url()).path
            elif action == "goto":
                r = driver.goto(step.get("path") or step.get("url"))
            elif action == "settle":
                driver.settle()
                r = StepResult("settle", True, "ok", driver.current_url())
            elif action == "wait":
                driver.pause(float(step.get("seconds", 1.0)))
                r = StepResult("wait", True, f"{step.get('seconds', 1.0)}s", driver.current_url())
            elif action == "scroll":
                r = driver.scroll(direction=str(step.get("direction", "down")), pixels=int(step.get("pixels", 800)))
            elif action == "hover":
                r = driver.hover(step["target"])
            elif action == "focus":
                r = driver.focus(step["target"])
            elif action == "click":
                r = driver.click(step["target"])
            elif action == "key":
                r = driver.key(str(step.get("key")))
            elif action == "back":
                r = driver.back()
            elif action == "screenshot":
                shot_index += 1
                r = driver.screenshot(shots_dir / _slug_name(shot_index, str(step.get("name", "shot"))))
            elif action == "note":
                r = StepResult("note", True, str(step.get("text", ""))[:300], driver.current_url())
            else:
                r = StepResult(str(action), False, "action not allowed by policy", driver.current_url(), blocked=True)
        except SessionExpired:
            raise
        except Exception as exc:  # defensive: a step must never kill the run
            r = StepResult(str(action), False, f"{exc.__class__.__name__}: {str(exc)[:200]}", driver.current_url())

        entry = {"n": n, **r.to_dict(), "optional": optional}
        steps_log.append(entry)
        log(f"    {n:02d} {action:<11} {'ok ' if r.ok else ('BLOCKED' if r.blocked else 'FAIL')} {r.detail[:90]}")

        # after navigation-like steps: session check, privacy scan, fingerprint
        if action in ("open_area", "goto", "click", "back") and r.ok:
            if first_paint_at is None:
                first_paint_at = driver.first_nav_ready_seconds
            scan = driver.scan_page()
            if driver.is_login_screen(scan):
                raise SessionExpired("redirected to the login screen mid-journey — session expired")
            findings.append(analyse_scan(scan, cfg.privacy))
            if fingerprint is None:
                fingerprint = ui_fingerprint(scan.get("title", ""),
                                             [l.get("label", "") for l in scan.get("nav_links") or []],
                                             scan.get("headings") or [])
            entry["empty_heuristic"] = is_empty(scan, cfg.inspection)
        if not r.ok and not optional:
            if action in ("open_area", "goto") or (action == "click" and not r.blocked):
                fatal = f"step {n} ({action}) failed: {r.detail}"
                break
            if r.blocked and action == "click":
                # a refused non-optional click is a library defect: stop this journey, keep the evidence
                fatal = f"step {n} click refused by policy: {r.detail}"
                break
    driver.pause(cfg.pauses.get("journey_tail", 1.5))
    merged = merge_findings(findings) if findings else PrivacyFindings()
    return {
        "steps": steps_log,
        "entry_path": entry_path,
        "ui_fingerprint": fingerprint,
        "first_paint_seconds": first_paint_at,
        "privacy": merged.to_dict(),
        "fatal": fatal,
        "blocked_steps": [s["n"] for s in steps_log if s.get("blocked")],
        "failed_steps": [s["n"] for s in steps_log if not s.get("ok") and not s.get("blocked")],
        "non_get_requests": {"count": len(driver.non_get_requests),
                             "sample": driver.non_get_requests[:15]},
        "console_errors": driver.console_errors,
        "popups_closed": driver.closed_popups,
        "dialogs_dismissed": driver.dismissed_dialogs,
    }


def run_capture(cfg: CaptureConfig, journeys: list[Journey], *, label: str = "capture",
                headless: Optional[bool] = None, allow_state_change: bool = False,
                resume_run: Optional[RunManifest] = None, require_inspection: bool = True,
                log: Callable[[str], None] = print, session_probe: bool = True) -> RunManifest:
    cfg.require_base_url()
    if not ffmpeg_available():
        raise CaptureError("ffmpeg/ffprobe not found on PATH — required to finalise recordings")
    if cfg.capture_root_is_inside_repo():
        raise CaptureError(f"capture_root {cfg.capture_root} is inside the repository — captures must live outside Git")
    availability = read_availability(cfg)
    if require_inspection and availability is None:
        raise CaptureError("no inspection on record — run `inspect` first so only observed-available areas are captured "
                           "(or pass --no-inspection-check for a single journey)")

    # static policy gate per journey (CLI flag re-checked here)
    summaries = [dict(j.to_summary(), expected_privacy=j.expected_privacy) for j in journeys]
    manifest = resume_run or RunManifest.create(
        cfg.capture_root, make_run_id(label), base_host=cfg.base_host or "",
        journeys=summaries, config_summary=cfg.public_summary(),
        session_note="demo member profile used; no credentials stored by OpenMontage")
    if resume_run is not None:
        for s in summaries:
            manifest.add_pending(s)
    run_dir = manifest.run_dir
    raw_dir = run_dir / "videos" / "raw"
    log(f"Capture run {manifest.run_id}\n  {run_dir}")

    def _prune_raw_webms() -> None:
        """Delete intermediate/stray .webm (probe page, keepalive bootstrap) that
        are not a kept journey recording. Safe to call before and after stop()."""
        if not raw_dir.exists():
            return
        for p in raw_dir.glob("*.webm"):
            if cfg.recording.get("keep_raw_webm", False):
                continue
            referenced = any((rec.get("raw_webm") == str(p)) or
                             ((rec.get("video") or {}).get("raw_webm_kept") == str(p))
                             for rec in manifest.data["journeys"].values())
            if not referenced:
                p.unlink(missing_ok=True)
        try:
            if not any(raw_dir.iterdir()):
                raw_dir.rmdir()
        except OSError:
            pass

    todo: list[Journey] = []
    for j in journeys:
        rec = manifest.journey(j.id) or {}
        if resume_run is not None and rec.get("status") == STATUS_CAPTURED:
            log(f"[{j.id}] already captured in this run — skipping")
            continue
        problems = validate_journey_actions(j.raw, cfg.policy, allow_state_change_flag=allow_state_change)
        if problems:
            manifest.set_journey(j.id, {"status": STATUS_BLOCKED, "blocked_reason": "; ".join(problems),
                                        "finished_at": now_iso()})
            log(f"[{j.id}] BLOCKED: {'; '.join(problems)}")
            continue
        if j.state_change == "required":
            manifest.set_journey(j.id, {"status": STATUS_BLOCKED, "finished_at": now_iso(),
                                        "blocked_reason": "journey requires a state change; not automated "
                                                          "without owner approval"})
            log(f"[{j.id}] BLOCKED: requires state change")
            continue
        channel_id = j.raw.get("channel")
        if channel_id:
            # CHANNEL dimension: only an OBSERVED available channel may be captured.
            status = channel_status(cfg, channel_id)
            ok_ch, why = channel_capturability(status)
            if not ok_ch:
                manifest.set_journey(j.id, {
                    "status": STATUS_BLOCKED, "finished_at": now_iso(),
                    "blocked_reason": f"channel {channel_id}: {why}",
                    "channel": {"id": channel_id, "name": j.raw.get("channel_name"),
                                "classification": (status or {}).get("classification") or "NOT_INSPECTED"}})
                log(f"[{j.id}] BLOCKED: channel {channel_id}: {why}")
                continue
            todo.append(j)
            continue
        if availability is not None:
            av = (availability.get("journeys") or {}).get(j.id)
            if require_inspection and av is not None and not av.get("capturable"):
                manifest.set_journey(j.id, {"status": STATUS_SKIPPED, "finished_at": now_iso(),
                                            "skip_reason": f"last inspection classified it {av.get('classification')}"})
                log(f"[{j.id}] SKIPPED: inspection says {av.get('classification')}")
                continue
            if require_inspection and av is None and len(journeys) > 1:
                manifest.set_journey(j.id, {"status": STATUS_SKIPPED, "finished_at": now_iso(),
                                            "skip_reason": "not covered by the last inspection"})
                log(f"[{j.id}] SKIPPED: not inspected")
                continue
        todo.append(j)

    if not todo:
        log("Nothing to capture.")
        return manifest

    with BrowserDriver(cfg, headless=headless, record_video_dir=raw_dir,
                       allow_state_change=allow_state_change, log=log) as driver:
        expected_raw: set[Path] = set()
        if session_probe:
            driver.new_page()
            probe = probe_session(driver, cfg)
            stray = driver.close_page()
            if stray:
                expected_raw.add(stray)  # probe video: deleted below
            if not probe["ok"]:
                raise SessionExpired("The saved demo-member session is missing or expired. "
                                     "Run: python scripts/boiler_academy_capture.py login")
            manifest.data["session_probe"] = {k: probe[k] for k in ("url", "title", "ui_fingerprint")}
            manifest.save()

        for j in todo:
            log(f"[{j.id}] capturing {j.name} ...")
            started = now_iso()
            t0 = time.monotonic()
            manifest.set_journey(j.id, {"status": "RUNNING", "started_at": started})
            shots_dir = run_dir / "screenshots" / j.id
            shots_dir.mkdir(parents=True, exist_ok=True)
            preferred = None
            channel_id = j.raw.get("channel")
            channel_meta = None
            if channel_id:
                st = channel_status(cfg, channel_id) or {}
                preferred = st.get("resolved_entry")
                channel_meta = {"id": channel_id, "name": j.raw.get("channel_name"),
                                "classification_at_capture": st.get("classification"),
                                "inspected_at": (availability or {}).get("inspected_at")}
            elif availability is not None:
                preferred = ((availability.get("journeys") or {}).get(j.id) or {}).get("resolved_entry")
            driver.new_page()
            evidence: dict[str, Any]
            raw_target = raw_dir / f"{j.id}.webm"
            try:
                evidence = run_steps(driver, cfg, j, shots_dir=shots_dir, preferred_entry=preferred, log=log)
            except SessionExpired:
                stray_raw = driver.close_page()
                if stray_raw:
                    stray_raw.unlink(missing_ok=True)
                manifest.set_journey(j.id, {"status": STATUS_FAILED, "finished_at": now_iso(),
                                            "error": "session expired during capture"})
                raise
            raw_path = driver.close_page(save_as=raw_target)
            evidence_path = run_dir / "evidence" / f"{j.id}.json"
            evidence_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            record: dict[str, Any] = {
                "journey_id": j.id, "journey_name": j.name, "number": j.number,
                "production_label": j.production_label,
                "dimension": "channel" if channel_meta else "feature",
                "channel": channel_meta,                  # optional content-family metadata
                "started_at": started, "finished_at": now_iso(),
                "captured_at": started,
                "entry_path": evidence.get("entry_path"),
                "source_page": (cfg.base_host or "") + (evidence.get("entry_path") or ""),
                "navigation_steps": evidence["steps"],
                "evidence_path": str(evidence_path),
                "screenshots": sorted(str(p) for p in shots_dir.glob("*.png")),
                "privacy": evidence["privacy"],
                "expected_privacy": j.expected_privacy,
                "masking_hints": j.masking_hints,
                "ui_fingerprint": evidence.get("ui_fingerprint"),
                "state_change_occurred": False,          # policy: no state-changing action executed
                "state_change_policy": ("allowed by owner approval" if allow_state_change and
                                        j.state_change == "approved" else "read-only"),
                "blocked_steps": evidence["blocked_steps"],
                "failed_steps": evidence["failed_steps"],
                "non_get_requests_observed": evidence["non_get_requests"]["count"],
                "wall_seconds": round(time.monotonic() - t0, 1),
            }
            risk = (evidence["privacy"] or {}).get("risk_level", "low")
            masking_required = risk in ("medium", "high") or j.expected_privacy == "high"
            record["masking_required"] = masking_required
            record["classification"] = CLASS_PRIVACY if masking_required else "AVAILABLE"
            record["masking_regions"] = list(j.masking_hints) + (evidence["privacy"].get("notes") or [])
            if evidence.get("fatal"):
                record["status"] = STATUS_FAILED
                record["error"] = evidence["fatal"]
                if raw_path and raw_path.exists():
                    keep_failed = cfg.recording.get("keep_raw_webm", False)
                    if keep_failed:
                        record["raw_webm"] = str(raw_path)
                    else:
                        raw_path.unlink(missing_ok=True)
                manifest.set_journey(j.id, record)
                log(f"[{j.id}] FAILED: {evidence['fatal']}")
                continue
            if raw_path is None or not raw_path.exists():
                record["status"] = STATUS_FAILED
                record["error"] = "no raw recording produced by the browser"
                manifest.set_journey(j.id, record)
                log(f"[{j.id}] FAILED: no raw recording")
                continue
            final_mp4 = run_dir / "videos" / f"{j.id}.mp4"
            trim = 0.0
            if cfg.recording.get("trim_lead_blank", True) and evidence.get("first_paint_seconds"):
                trim = max(0.0, float(evidence["first_paint_seconds"]) -
                           float(cfg.recording.get("trim_lead_margin_seconds", 0.25)))
            try:
                video = finalize_recording(raw_path, final_mp4, cfg.recording, trim_lead_seconds=trim)
            except RecorderError as exc:
                record["status"] = STATUS_FAILED
                record["error"] = f"transcode failed: {exc}"
                record["raw_webm"] = str(raw_path)
                manifest.set_journey(j.id, record)
                log(f"[{j.id}] FAILED: {exc}")
                continue
            record["video"] = video
            record["duration_seconds"] = video["probe"]["duration_seconds"]
            record["width"] = video["probe"]["width"]
            record["height"] = video["probe"]["height"]
            record["fps"] = video["probe"]["fps"]
            record["sha256"] = video["sha256"]
            record["status"] = STATUS_CAPTURED
            manifest.set_journey(j.id, record)
            log(f"[{j.id}] CAPTURED {final_mp4.name} {video['probe']['width']}x{video['probe']['height']} "
                f"{video['probe']['duration_seconds']}s sha256 {video['sha256'][:16]}…")
        # tidy stray raw recordings (probe page, initial blank page)
        _prune_raw_webms()
    # again after the context closed — the keepalive video is finalised at
    # context.close(), which happens on leaving the `with` block above
    _prune_raw_webms()
    manifest.data["finished_at"] = now_iso()
    manifest.save()
    return manifest
