"""Live inspection — map member areas, classify journeys AND training channels.

`inspect` opens the Learning Hub with the saved demo-member profile, verifies
the session, records the navigation map (all same-origin links in nav/header/
sidebar), then:

  * FEATURE dimension — visits each journey's area and classifies it
        AVAILABLE | AVAILABLE_WITH_PRIVACY_RISK | UNAVAILABLE_TO_DEMO_ACCOUNT |
        EMPTY | REQUIRES_STATE_CHANGE | NOT_PRESENT
  * CHANNEL dimension — for each planned training channel (content family)
    looks for member-visible evidence (nav link / candidate path) and
    classifies it the same way (never REQUIRES_STATE_CHANGE; NOT_INSPECTED
    until observed); then builds a content inventory of the Courses /
    Resources / Discussions / Events areas and assigns each item to a channel
    ONLY on explicit evidence (listed on the channel's own page, or the label
    names the channel) — otherwise UNCLASSIFIED.

Results are written under <capture_root>/inspections/ and summarised into
<capture_root>/journey-availability.json (journeys + channels + inventory),
which `list` shows and `capture` uses as its approval list. Inspection is
read-only (no recording, no state change).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from tools.browser_capture.channels import (
    CHANNEL_CAPTURABLE, CHANNEL_NOT_INSPECTED, UNCLASSIFIED, Channel, ChannelLibrary, assign_channel,
)
from tools.browser_capture.config import CaptureConfig
from tools.browser_capture.driver import BrowserDriver, SessionExpired
from tools.browser_capture.journeys import Journey
from tools.browser_capture.manifest import now_iso, ui_fingerprint
from tools.browser_capture.privacy import (
    CLASS_AVAILABLE, CLASS_PRIVACY, CLASS_STATE, analyse_scan, classify,
)
from tools.browser_capture.session import touch_verified

AVAILABILITY_FILE = "journey-availability.json"
CAPTURABLE = {CLASS_AVAILABLE, CLASS_PRIVACY}

# READ-ONLY: list the item links inside the main content region.
MAIN_ITEMS_JS = """
(limit) => {
  const main = document.querySelector("main, [role=main], #main, .main-content, #content, .content") || document.body;
  const out = []; const seen = new Set();
  for (const a of Array.from(main.querySelectorAll("a[href]"))) {
    const href = a.href || ""; if (!href || href.startsWith("javascript:") || href.startsWith("mailto:")) continue;
    const label = ((a.innerText || a.textContent || a.getAttribute("aria-label") || "").trim()).replace(/\\s+/g, " ").slice(0, 120);
    if (!label) continue;
    let u; try { u = new URL(href); } catch (e) { continue; }
    const path = u.pathname;
    if (path === "/" || seen.has(path)) continue;
    seen.add(path);
    // nearest heading / section label gives breadcrumb-like context
    let ctx = "";
    let node = a;
    for (let i = 0; i < 6 && node; i++) {
      const h = node.querySelector ? node.querySelector("h1, h2, h3, h4, [class*='breadcrumb' i], [class*='tag' i], [class*='category' i], [class*='badge' i]") : null;
      if (h && h !== a) { ctx = (h.innerText || "").trim().replace(/\\s+/g, " ").slice(0, 160); break; }
      node = node.parentElement;
    }
    out.push({label: label, path: path, host: u.host, context: ctx});
    if (out.length >= limit) break;
  }
  return out;
}
"""


class InspectionError(RuntimeError):
    pass


def availability_path(cfg: CaptureConfig) -> Path:
    return cfg.capture_root / AVAILABILITY_FILE


def read_availability(cfg: CaptureConfig) -> Optional[dict[str, Any]]:
    p = availability_path(cfg)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def channel_status(cfg: CaptureConfig, channel_id: str) -> Optional[dict[str, Any]]:
    """Last observed status of a channel, or None (= NOT_INSPECTED)."""
    av = read_availability(cfg) or {}
    return (av.get("channels") or {}).get(channel_id)


def is_empty(scan: dict[str, Any], inspection_cfg: dict[str, Any]) -> bool:
    text = (scan.get("main_text_sample") or scan.get("text_sample") or "").lower()
    for marker in inspection_cfg.get("empty_text_markers", []):
        if marker.lower() in text:
            return True
    main_len = int(scan.get("main_text_length") if scan.get("main_text_length", -1) >= 0
                   else scan.get("text_length") or 0)
    return main_len < int(inspection_cfg.get("empty_text_threshold", 120))


def probe_session(driver: BrowserDriver, cfg: CaptureConfig) -> dict[str, Any]:
    """Open the hub root and decide whether the saved profile is still logged in.

    No cookie is read, written or extended here: Chromium keeps exactly the
    session the Learning Hub granted. A redirect to the login screen means
    the owner must log in manually again — never an automatic bypass.
    """
    r = driver.goto("/")
    scan = driver.scan_page()
    login = driver.is_login_screen(scan)
    ok = r.ok and not login
    result = {
        "ok": ok,
        "url": driver.current_url(),
        "http_status": r.extra.get("http_status"),
        "looks_like_login": login,
        "title": scan.get("title"),
        "nav_link_count": len(scan.get("nav_links") or []),
        "ui_fingerprint": ui_fingerprint(scan.get("title", ""),
                                         [l.get("label", "") for l in scan.get("nav_links") or []],
                                         scan.get("headings") or []),
        "manual_login_required": not ok,
    }
    if ok:
        touch_verified(cfg)
    return result


def nav_map(scan: dict[str, Any], cfg: CaptureConfig) -> list[dict[str, str]]:
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for link in scan.get("nav_links") or []:
        href = link.get("href") or ""
        if not cfg.url_allowed(href):
            continue
        path = urlsplit(href).path or "/"
        key = path + "#" + (link.get("label") or "").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"label": link.get("label") or "", "path": path})
    return out


def _observe_area(driver: BrowserDriver, cfg: CaptureConfig, *, nav_names: list[str],
                  candidate_paths: list[str], expected_privacy: str, declared_state_change: str = "none"
                  ) -> dict[str, Any]:
    """Shared observation for a journey area or a channel: open, scan, classify."""
    r = driver.open_area(nav_names=nav_names, candidate_paths=candidate_paths)
    scan = driver.scan_page()
    findings = analyse_scan(scan, cfg.privacy)
    redirected = driver.is_login_screen(scan)
    locked = driver.looks_locked(scan)
    status = r.extra.get("http_status")
    nav_present = bool((r.extra.get("resolved") or {}).get("via") == "nav_link") or bool(r.extra.get("nav_present"))
    reachable = r.ok
    empty = is_empty(scan, cfg.inspection) if reachable else False
    cls, reasons = classify(reachable=reachable, redirected_to_login=redirected, locked=locked,
                            http_status=status, nav_present=nav_present, empty=empty,
                            declared_state_change=declared_state_change, findings=findings,
                            expected_privacy=expected_privacy)
    items: list[dict[str, Any]] = []
    if reachable and not redirected:
        try:
            items = [it for it in driver.page.evaluate(MAIN_ITEMS_JS, 200)
                     if cfg.url_allowed("https://" + (it.get("host") or ""))]
        except Exception:
            items = []
    return {
        "classification": cls,
        "reasons": reasons,
        "resolved_entry": r.extra.get("resolved"),
        "final_url_path": urlsplit(driver.current_url()).path,
        "http_status": status,
        "title": scan.get("title"),
        "headings": (scan.get("headings") or [])[:12],
        "privacy": findings.to_dict(),
        "open_area_detail": r.detail,
        "redirected_to_login": redirected,
        "ui_fingerprint": ui_fingerprint(scan.get("title", ""),
                                         [l.get("label", "") for l in scan.get("nav_links") or []],
                                         scan.get("headings") or []),
        "items": items,
    }


def inspect_journey(driver: BrowserDriver, cfg: CaptureConfig, journey: Journey,
                    log: Callable[[str], None]) -> dict[str, Any]:
    """Visit one journey's area and classify from observed facts."""
    rec: dict[str, Any] = {"journey_id": journey.id, "journey_name": journey.name,
                           "inspected_at": now_iso(), "declared_state_change": journey.state_change}
    if journey.state_change == "required":
        cls, reasons = classify(reachable=True, redirected_to_login=False, locked=False, http_status=None,
                                nav_present=False, empty=False, declared_state_change="required",
                                findings=None, expected_privacy=journey.expected_privacy)
        rec.update({"classification": cls, "reasons": reasons, "resolved_entry": None})
        return rec
    obs = _observe_area(driver, cfg, nav_names=journey.nav_names, candidate_paths=journey.candidate_paths,
                        expected_privacy=journey.expected_privacy, declared_state_change=journey.state_change)
    items = obs.pop("items", [])
    rec.update(obs)
    rec["item_count"] = len(items)
    if obs.get("redirected_to_login"):
        raise SessionExpired(f"journey {journey.id}: the session was redirected to the login screen")
    return rec


def inspect_channel(driver: BrowserDriver, cfg: CaptureConfig, channel: Channel,
                    log: Callable[[str], None]) -> dict[str, Any]:
    """Observe one planned training channel. Evidence only — never assumed present."""
    rec: dict[str, Any] = {"channel_id": channel.id, "channel_name": channel.name, "number": channel.number,
                           "inspected_at": now_iso(), "planned": True}
    obs = _observe_area(driver, cfg, nav_names=channel.aliases, candidate_paths=channel.candidate_paths,
                        expected_privacy=channel.expected_privacy)
    items = obs.pop("items", [])
    rec.update(obs)
    rec["items"] = items[:200]
    rec["item_count"] = len(items)
    rec["capturable"] = rec["classification"] in CHANNEL_CAPTURABLE
    if obs.get("redirected_to_login"):
        raise SessionExpired(f"channel {channel.id}: the session was redirected to the login screen")
    return rec


def build_content_inventory(driver: BrowserDriver, cfg: CaptureConfig, library: ChannelLibrary,
                            channel_records: dict[str, dict[str, Any]], log: Callable[[str], None]
                            ) -> dict[str, Any]:
    """Inventory of Courses/Resources/Discussions/Events with explicit-evidence channel assignment."""
    channel_item_paths: dict[str, set[str]] = {
        cid: {it.get("path") for it in (rec.get("items") or []) if it.get("path")}
        for cid, rec in channel_records.items()
        if rec.get("classification") in CHANNEL_CAPTURABLE or rec.get("classification") == "EMPTY"
    }
    unclassified = str(library.assignment.get("unclassified") or UNCLASSIFIED)
    max_items = int(library.assignment.get("max_items_per_area") or 200)
    inventory: dict[str, Any] = {}
    for area in library.content_areas:
        key = area["key"]
        log(f"[inventory] {area.get('label', key)} ...")
        obs = _observe_area(driver, cfg, nav_names=list(area.get("nav_names") or []),
                            candidate_paths=list(area.get("candidate_paths") or []), expected_privacy="low")
        if obs.get("redirected_to_login"):
            raise SessionExpired(f"content area {key}: redirected to the login screen")
        items_out: list[dict[str, Any]] = []
        per_channel: dict[str, int] = {}
        for it in (obs.get("items") or [])[:max_items]:
            cid, evidence = assign_channel(it, library.channels, channel_item_paths=channel_item_paths,
                                           unclassified=unclassified)
            items_out.append({"label": it.get("label"), "path": it.get("path"), "channel": cid,
                              "evidence": evidence})
            per_channel[cid] = per_channel.get(cid, 0) + 1
        inventory[key] = {
            "label": area.get("label", key),
            "classification": obs["classification"],
            "reasons": obs["reasons"],
            "resolved_entry": obs.get("resolved_entry"),
            "item_count": len(items_out),
            "by_channel": per_channel,
            "channel_specific": bool([c for c in per_channel if c != unclassified]),
            "items": items_out,
        }
        log(f"    -> {obs['classification']}, {len(items_out)} item(s): "
            + ", ".join(f"{k}={v}" for k, v in sorted(per_channel.items())))
    return inventory


def run_inspection(cfg: CaptureConfig, journeys: list[Journey], *, headless: Optional[bool] = None,
                   channels: Optional[ChannelLibrary] = None, inventory: bool = True,
                   log: Callable[[str], None] = print) -> dict[str, Any]:
    cfg.require_base_url()
    cfg.capture_root.mkdir(parents=True, exist_ok=True)
    (cfg.capture_root / "inspections").mkdir(parents=True, exist_ok=True)
    started = now_iso()
    report: dict[str, Any] = {
        "version": "1.1", "record_type": "learning_hub_inspection", "started_at": started,
        "base_host": cfg.base_host, "member_perspective": "demo member account only",
        "session": None, "navigation_map": [], "journeys": {}, "channels": {}, "content_inventory": {},
        "summary": {}, "channel_summary": {},
    }
    with BrowserDriver(cfg, headless=headless, log=log) as driver:
        driver.new_page()
        log("Probing saved session ...")
        probe = probe_session(driver, cfg)
        report["session"] = probe
        if not probe["ok"]:
            report["finished_at"] = now_iso()
            raise SessionExpired(
                "The saved demo-member session is missing or expired "
                f"(landed on {probe['url']}). Manual login required: "
                "python scripts/boiler_academy_capture.py login")
        home_scan = driver.scan_page()
        report["navigation_map"] = nav_map(home_scan, cfg)
        report["home_ui_fingerprint"] = probe["ui_fingerprint"]
        log(f"Session OK — {len(report['navigation_map'])} navigation links found on the home page")
        for j in journeys:
            log(f"[{j.id}] inspecting {j.name} ...")
            try:
                rec = inspect_journey(driver, cfg, j, log)
            except SessionExpired:
                raise
            except Exception as exc:  # keep going, record the defect
                rec = {"journey_id": j.id, "journey_name": j.name, "inspected_at": now_iso(),
                       "classification": "UNAVAILABLE_TO_DEMO_ACCOUNT",
                       "reasons": [f"inspection error: {exc.__class__.__name__}: {str(exc)[:200]}"],
                       "error": True}
            report["journeys"][j.id] = rec
            log(f"    -> {rec['classification']}: {'; '.join(rec.get('reasons') or [])[:160]}")
        if channels is not None:
            for ch in channels.channels:
                log(f"[channel {ch.id}] inspecting {ch.name} ...")
                try:
                    rec = inspect_channel(driver, cfg, ch, log)
                except SessionExpired:
                    raise
                except Exception as exc:
                    rec = {"channel_id": ch.id, "channel_name": ch.name, "number": ch.number,
                           "inspected_at": now_iso(), "classification": "UNAVAILABLE_TO_DEMO_ACCOUNT",
                           "reasons": [f"inspection error: {exc.__class__.__name__}: {str(exc)[:200]}"],
                           "error": True, "capturable": False, "items": [], "item_count": 0}
                report["channels"][ch.id] = rec
                log(f"    -> {rec['classification']}: {'; '.join(rec.get('reasons') or [])[:160]}")
            if inventory:
                report["content_inventory"] = build_content_inventory(driver, cfg, channels,
                                                                      report["channels"], log)
        report["popups_closed"] = driver.closed_popups
        report["dialogs_dismissed"] = driver.dismissed_dialogs
    counts: dict[str, int] = {}
    for rec in report["journeys"].values():
        counts[rec["classification"]] = counts.get(rec["classification"], 0) + 1
    report["summary"] = counts
    ccounts: dict[str, int] = {}
    for rec in report["channels"].values():
        ccounts[rec["classification"]] = ccounts.get(rec["classification"], 0) + 1
    report["channel_summary"] = ccounts
    report["finished_at"] = now_iso()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_json = cfg.capture_root / "inspections" / f"{ts}.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    (cfg.capture_root / "inspections" / f"{ts}.md").write_text(render_markdown(report), encoding="utf-8")
    availability = {
        "version": "1.1", "record_type": "journey_availability", "derived_from": out_json.name,
        "inspected_at": report["finished_at"], "base_host": cfg.base_host,
        "home_ui_fingerprint": report.get("home_ui_fingerprint"),
        "journeys": {jid: {
            "classification": rec["classification"], "reasons": rec.get("reasons", []),
            "resolved_entry": rec.get("resolved_entry"), "ui_fingerprint": rec.get("ui_fingerprint"),
            "capturable": rec["classification"] in CAPTURABLE,
        } for jid, rec in report["journeys"].items()},
        "channels": {cid: {
            "channel_name": rec.get("channel_name"),
            "classification": rec["classification"], "reasons": rec.get("reasons", []),
            "resolved_entry": rec.get("resolved_entry"), "ui_fingerprint": rec.get("ui_fingerprint"),
            "capturable": rec["classification"] in CHANNEL_CAPTURABLE,
            "item_count": rec.get("item_count", 0),
        } for cid, rec in report["channels"].items()},
        "content_inventory": {k: {kk: v[kk] for kk in ("label", "classification", "item_count", "by_channel",
                                                       "channel_specific")}
                              for k, v in report["content_inventory"].items()},
    }
    availability_path(cfg).write_text(json.dumps(availability, indent=2), encoding="utf-8")
    report["paths"] = {"json": str(out_json), "availability": str(availability_path(cfg))}
    return report


def render_markdown(report: dict[str, Any]) -> str:
    lines = [f"# Learning Hub inspection — {report.get('base_host')}", "",
             f"Started {report.get('started_at')} · finished {report.get('finished_at')}", "",
             "Member perspective: demo member account. Only observed states are recorded.", "",
             "## Session", "",
             f"- ok: {report['session']['ok'] if report.get('session') else None}",
             f"- landing: {report['session']['url'] if report.get('session') else None}", "",
             "## Navigation map (same-origin links on the home page)", ""]
    for link in report.get("navigation_map") or []:
        lines.append(f"- {link['label'] or '(no label)'} → `{link['path']}`")
    lines += ["", "## Feature journeys", "", "| # | Journey | Classification | Reasons |", "|---|---|---|---|"]
    for jid, rec in (report.get("journeys") or {}).items():
        reasons = "; ".join(rec.get("reasons") or [])
        lines.append(f"| {jid} | {rec.get('journey_name')} | **{rec.get('classification')}** | {reasons} |")
    if report.get("channels"):
        lines += ["", "## Training channels (content families)", "",
                  "| Channel | Classification | Items on channel page | Reasons |", "|---|---|---|---|"]
        for cid, rec in report["channels"].items():
            reasons = "; ".join(rec.get("reasons") or [])
            lines.append(f"| {rec.get('channel_name')} (`{cid}`) | **{rec.get('classification')}** | "
                         f"{rec.get('item_count', 0)} | {reasons} |")
    if report.get("content_inventory"):
        lines += ["", "## Content inventory (explicit-evidence channel assignment; else UNCLASSIFIED)", ""]
        for key, area in report["content_inventory"].items():
            by = ", ".join(f"{k}: {v}" for k, v in sorted((area.get("by_channel") or {}).items())) or "—"
            lines.append(f"- **{area.get('label', key)}** — {area.get('classification')}, "
                         f"{area.get('item_count', 0)} item(s) — {by}")
    lines += ["", "## Summary", ""]
    for k, v in (report.get("summary") or {}).items():
        lines.append(f"- journeys {k}: {v}")
    for k, v in (report.get("channel_summary") or {}).items():
        lines.append(f"- channels {k}: {v}")
    return "\n".join(lines) + "\n"
