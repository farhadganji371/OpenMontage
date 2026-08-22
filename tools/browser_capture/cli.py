"""Owner commands for the Learning Hub capture system.

    doctor                      environment + config + git-safety checks (no browser login)
    login                       visible Chromium; owner logs in manually; profile saved outside Git
    session [--probe]           saved-session status (offline) / live probe
    inspect                     map member areas, classify journeys (read-only, no recording)
    list [--runs]               journey library + last inspection + last capture per journey
    capture <journey...|all>    record approved journeys as clean source MP4s
    handoff --journeys ...      write OpenMontage Hybrid handoff record + print/run the command
    verify [run]                re-hash captured videos and report staleness
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

from tools.browser_capture import __version__
from tools.browser_capture.channels import (
    CHANNEL_NOT_INSPECTED, ChannelError, ChannelLibrary, build_channel_journey, channel_capturability,
    channel_journey_id, load_channel_library,
)
from tools.browser_capture.config import (
    ENV_BASE_URL, LOCAL_CONFIG, LOCAL_CONFIG_DISPLAY, REPO_ROOT, CaptureConfig, ConfigError, load_config,
)
from tools.browser_capture.journeys import JourneyError, load_journey_library, select_journeys
from tools.browser_capture.manifest import (
    RunManifest, latest_capture_for, list_runs, resolve_run, staleness, verify_video_hash,
)
from tools.browser_capture.session import (
    clear_state, ensure_profile_dir, read_state, session_status, write_state,
)

NEVER_BY_DEFAULT = [
    "buy / pay / checkout / subscribe / upgrade", "change account details, passwords or preferences",
    "post, comment, reply, like, react or message members", "create discussions or invites",
    "enrol in or activate any product", "mark lessons complete", "submit any form",
    "delete anything", "download files", "log out", "leave the Learning Hub origin",
    "use admin controls or admin accounts", "store credentials, cookies, tokens or OTP codes",
]


def _print(msg: str = "") -> None:
    print(msg, flush=True)


def _cfg_from_args(args) -> CaptureConfig:
    overrides: dict[str, Any] = {}
    if getattr(args, "base_url", None):
        overrides.setdefault("learning_hub", {})["base_url"] = args.base_url
    if getattr(args, "profile_dir", None):
        overrides.setdefault("paths", {})["profile_dir"] = args.profile_dir
    if getattr(args, "capture_root", None):
        overrides.setdefault("paths", {})["capture_root"] = args.capture_root
    if getattr(args, "headless", None):
        overrides.setdefault("browser", {})["headless"] = True
    tracked = Path(args.config) if getattr(args, "config", None) else None
    local = Path(args.local_config) if getattr(args, "local_config", None) else LOCAL_CONFIG
    if tracked:
        return load_config(tracked, local, overrides=overrides)
    return load_config(local_path=local, overrides=overrides)


def _journeys(cfg: CaptureConfig):
    path = cfg.journey_library_path
    return load_journey_library(path, cfg.policy)


def _channels(cfg: CaptureConfig) -> ChannelLibrary:
    return load_channel_library(cfg.channel_library_path)


def _resolve_capture_selection(cfg: CaptureConfig, selectors: list[str]):
    """'courses' / '06' / 'all' -> feature journeys; 'channel:<id>' / 'channel:all' -> channel journeys."""
    feature_sel = [s for s in selectors if not s.lower().startswith("channel:")]
    channel_sel = [s[len("channel:"):] for s in selectors if s.lower().startswith("channel:")]
    journeys = []
    if feature_sel:
        journeys.extend(select_journeys(_journeys(cfg), feature_sel))
    if channel_sel:
        lib = _channels(cfg)
        chans = lib.channels if any(c.lower() == "all" for c in channel_sel) else [lib.get(c) for c in channel_sel]
        for ch in chans:
            journeys.append(build_channel_journey(ch, lib, cfg.policy))
    return journeys


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

def cmd_doctor(args) -> int:
    checks: list[tuple[str, bool, str]] = []
    try:
        cfg = _cfg_from_args(args)
        checks.append(("tracked config", True, str(cfg.tracked_path)))
    except Exception as exc:
        _print(f"FAIL tracked config: {exc}")
        return 2
    # base URL — validation only; no connection, no login
    url_ok = False
    url_problem = ""
    try:
        cfg.require_base_url()
        url_ok = True
        from urllib.parse import urlsplit as _us
        scheme = _us(cfg.base_url).scheme
        loopback = (cfg.base_host or "").lower() in ("localhost", "127.0.0.1", "::1")
        note = "" if scheme == "https" or loopback else "  [note: http:// — https:// is recommended for production]"
        checks.append(("learning hub base_url", True, f"set ({cfg.base_host}) via "
                       f"{'env' if os.environ.get(ENV_BASE_URL) else (cfg.local_path or 'override')}{note}"))
    except ConfigError as exc:
        first_line = (cfg.base_url_error or str(exc)).splitlines()[0]
        # short reason for the Next: line ("it is the shipped template placeholder", "not set (empty/null)" …)
        url_problem = first_line.split("is not usable: ", 1)[1].rstrip(".") if "is not usable: " in first_line \
            else first_line.rstrip(".")
        checks.append(("learning hub base_url", False,
                       f"{first_line}\n{'':49}Set the real Learning Hub URL in: {LOCAL_CONFIG_DISPLAY}"))
    # playwright
    try:
        from importlib.metadata import version
        pw_ver = version("playwright")
        checks.append(("playwright (python)", True, pw_ver))
    except Exception:
        pw_ver = None
        checks.append(("playwright (python)", False, "pip install playwright"))
    if pw_ver:
        cfg.apply_browsers_path_env()
        from tools.browser_capture.driver import detect_chromium
        try:
            info = detect_chromium()   # launches + closes headless Chromium; clean lifecycle
        except Exception as exc:  # pragma: no cover - defensive
            info = {"ok": False, "error": f"{exc.__class__.__name__}: {str(exc)[:120]}"}
        if info["ok"]:
            checks.append(("chromium", True, f"{info['version']} launches OK — {info['executable']}"))
        else:
            checks.append(("chromium", False, (info.get("error") or "not installed")
                           + " — run: python -m playwright install chromium"))
    checks.append(("ffmpeg", shutil.which("ffmpeg") is not None, shutil.which("ffmpeg") or "not on PATH"))
    checks.append(("ffprobe", shutil.which("ffprobe") is not None, shutil.which("ffprobe") or "not on PATH"))
    # paths
    checks.append(("profile_dir outside repo", not cfg.profile_is_inside_repo(), str(cfg.profile_dir)))
    checks.append(("capture_root outside repo", not cfg.capture_root_is_inside_repo(), str(cfg.capture_root)))
    for label, p in (("profile_dir drive", cfg.profile_dir), ("capture_root drive", cfg.capture_root)):
        anchor = Path(p.anchor) if p.anchor else p
        checks.append((label, anchor.exists(), f"{anchor} {'exists' if anchor.exists() else 'MISSING'}"))
    # git safety
    gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8") if (REPO_ROOT / ".gitignore").exists() else ""
    checks.append((".gitignore covers local config", "boiler-academy-learning-hub-capture.local.yaml" in gi,
                   LOCAL_CONFIG.name))
    checks.append((".gitignore covers browser profiles/captures",
                   "browser-profiles/" in gi and "captures/" in gi, "browser-profiles/, captures/"))
    tracked_local = False
    try:
        out = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "--error-unmatch", str(LOCAL_CONFIG)],
                             capture_output=True, text=True, timeout=20)
        tracked_local = out.returncode == 0
    except Exception:
        pass
    checks.append(("local config NOT tracked by git", not tracked_local, "ok" if not tracked_local else "TRACKED!"))
    # journeys
    try:
        js = _journeys(cfg)
        checks.append(("journey library", True, f"{len(js)} journeys, all pass the read-only policy"))
    except (JourneyError, OSError) as exc:
        checks.append(("journey library", False, str(exc)[:160]))
    try:
        cl = _channels(cfg)
        checks.append(("channel library", True, f"{len(cl.channels)} planned channels (all NOT_INSPECTED until `inspect`)"))
    except (ChannelError, OSError) as exc:
        checks.append(("channel library", False, str(exc)[:160]))
    # session
    st = session_status(cfg)
    checks.append(("saved session", st["status"] == "PRESENT", f"{st['status']} — {st['next_action']}"))

    _print(f"Boiler Academy Learning Hub capture — doctor (v{__version__})\n")
    worst = 0
    for name, ok, detail in checks:
        _print(f"  [{'OK ' if ok else 'MISSING'}] {name:<36} {detail}")
        if not ok and name != "saved session":
            worst = 1      # a missing session is expected before the first login; everything else is a defect
    _print("")
    if cfg.local_ignored_keys:
        _print(f"  note: local config keys ignored (not overridable): {cfg.local_ignored_keys}")
    if not url_ok:
        # never recommend login while the URL is unusable
        _print(f"  Next: set the real Learning Hub URL in {LOCAL_CONFIG_DISPLAY} "
               f"(learning_hub.base_url; currently: {url_problem or 'not set'}), then run doctor again.")
    elif st["status"] != "PRESENT":
        _print("  Next: python scripts/boiler_academy_capture.py login")
    else:
        _print("  Next: python scripts/boiler_academy_capture.py inspect")
    return worst


# ---------------------------------------------------------------------------
# login / session
# ---------------------------------------------------------------------------

def cmd_login(args) -> int:
    cfg = _cfg_from_args(args)
    try:
        login_url = cfg.login_url
    except ConfigError as exc:
        _print(f"ERROR: {exc}")
        return 2
    from tools.browser_capture.driver import BrowserDriver, playwright_versions
    ensure_profile_dir(cfg)
    _print("=" * 70)
    _print("  Boiler Academy Learning Hub — manual login (demo MEMBER account)")
    _print("=" * 70)
    _print(f"  Opening:  {login_url}")
    _print(f"  Profile:  {cfg.profile_dir}  (outside Git; never copied)")
    _print("")
    _print("  1. Enter the DEMO MEMBER credentials yourself in the browser window.")
    _print("  2. Complete any OTP / MFA step yourself.")
    _print("  3. When you can see the member dashboard, come back here and press ENTER.")
    _print("     (type q + ENTER to abort without saving anything)")
    _print("")
    _print("  OpenMontage never reads, types or stores the password/OTP, and never")
    _print("  touches cookies: Chromium keeps exactly the session the Learning Hub grants.")
    _print("  If the site uses session-only cookies you will simply log in again next time.")
    _print("  A small marker file records the time and host — no secrets.")
    _print("")
    with BrowserDriver(cfg, headless=bool(getattr(args, "headless", False)), log=_print) as driver:
        driver.new_page()
        r = driver.goto(login_url)
        if not r.ok:
            _print(f"ERROR: could not open {login_url}: {r.detail}")
            return 1
        try:
            answer = input("  Press ENTER once you are logged in (q to abort): ").strip().lower()
        except EOFError:
            answer = "q"
        if answer == "q":
            _print("  Aborted — nothing recorded.")
            return 1
        scan = driver.scan_page()
        if driver.is_login_screen(scan):
            _print("  WARNING: the browser still looks like a login screen (password field or login URL).")
            _print("  The profile was saved anyway; run `session --probe` to check, or `login` again.")
        st = write_state(cfg, landing_url=driver.current_url(),
                         playwright_version=playwright_versions().get("playwright", ""),
                         browser_version=driver.browser_version)
        _print(f"  Session marker written: {cfg.profile_dir / 'session-state.json'}")
        _print(f"  Landing path: {st.landing_path}")
    _print("\n  Done. Next: python scripts/boiler_academy_capture.py inspect")
    return 0


def cmd_session(args) -> int:
    cfg = _cfg_from_args(args)
    st = session_status(cfg)
    _print(f"Saved session: {st['status']}")
    _print(f"  profile_dir : {st['profile_dir']}")
    if st["state"]:
        s = st["state"]
        _print(f"  host        : {s.get('base_host')}")
        _print(f"  logged in   : {s.get('logged_in_at')}")
        _print(f"  verified    : {s.get('last_verified_at')}")
    _print(f"  next        : {st['next_action']}")
    if getattr(args, "clear", False):
        clear_state(cfg)
        _print("  session marker cleared (the Chromium profile itself is untouched; log in again to refresh it)")
        return 0
    if getattr(args, "probe", False):
        try:
            cfg.require_base_url()
        except ConfigError as exc:
            _print(f"ERROR: {exc}")
            return 2
        from tools.browser_capture.driver import BrowserDriver
        from tools.browser_capture.inspector import probe_session
        with BrowserDriver(cfg, headless=args.headless or None, log=_print) as driver:
            driver.new_page()
            probe = probe_session(driver, cfg)
        _print(f"Live probe: {'OK — logged in' if probe['ok'] else 'EXPIRED/MISSING — run login'}")
        _print(f"  landed on : {probe['url']}")
        return 0 if probe["ok"] else 1
    return 0 if st["status"] == "PRESENT" else 1


# ---------------------------------------------------------------------------
# inspect / list
# ---------------------------------------------------------------------------

def cmd_inspect(args) -> int:
    cfg = _cfg_from_args(args)
    try:
        cfg.require_base_url()
        journeys = _journeys(cfg)
        if args.journeys:
            journeys = select_journeys(journeys, args.journeys)
    except (ConfigError, JourneyError) as exc:
        _print(f"ERROR: {exc}")
        return 2
    from tools.browser_capture.driver import DriverError, SessionExpired
    from tools.browser_capture.inspector import run_inspection
    channels = None
    if not args.no_channels:
        try:
            channels = _channels(cfg)
        except ChannelError as exc:
            _print(f"ERROR: {exc}")
            return 2
    try:
        report = run_inspection(cfg, journeys, headless=args.headless or None, channels=channels,
                                inventory=not args.no_inventory, log=_print)
    except SessionExpired as exc:
        _print(f"\nSESSION EXPIRED: {exc}")
        _print("Manual login required: python scripts/boiler_academy_capture.py login")
        return 3
    except DriverError as exc:
        _print(f"\nERROR: {exc}")
        return 1
    _print("\nFeature journeys:")
    for k, v in report["summary"].items():
        _print(f"  {k:<30} {v}")
    if report.get("channels"):
        _print("\nTraining channels (content families):")
        for cid, rec in report["channels"].items():
            _print(f"  {rec.get('channel_name'):<26} {rec.get('classification'):<30} "
                   f"items={rec.get('item_count', 0)}")
    if report.get("content_inventory"):
        _print("\nContent inventory (explicit-evidence channel assignment; else UNCLASSIFIED):")
        for key, area in report["content_inventory"].items():
            by = ", ".join(f"{k}={v}" for k, v in sorted((area.get("by_channel") or {}).items())) or "-"
            _print(f"  {area.get('label', key):<14} {area.get('classification'):<30} {area.get('item_count', 0)} item(s): {by}")
    _print(f"\nReport: {report['paths']['json']}")
    _print(f"Availability: {report['paths']['availability']}")
    _print("\nNext: python scripts/boiler_academy_capture.py list   (then capture <journey> | all)")
    return 0


def cmd_list(args) -> int:
    cfg = _cfg_from_args(args)
    if args.channels:
        return _list_channels(cfg)
    if args.runs:
        runs = list_runs(cfg.capture_root)
        if not runs:
            _print(f"No capture runs under {cfg.capture_root / 'runs'}")
            return 0
        for m in runs:
            s = m.data.get("summary", {})
            _print(f"{m.run_id:<40} captured={s.get('captured', 0)} failed={s.get('failed', 0)} "
                   f"skipped={s.get('skipped', 0)} blocked={s.get('blocked', 0)}  {m.run_dir}")
        return 0
    try:
        journeys = _journeys(cfg)
    except JourneyError as exc:
        _print(f"ERROR: {exc}")
        return 2
    from tools.browser_capture.inspector import read_availability
    av = read_availability(cfg) or {}
    avj = av.get("journeys") or {}
    max_age = int(cfg.staleness.get("max_age_days", 30))
    _print(f"Journey library: {cfg.journey_library_path}")
    _print(f"Last inspection: {av.get('inspected_at') or '(none — run inspect)'}\n")
    _print(f"{'id':<30} {'name':<30} {'state':<9} {'privacy':<8} {'inspection':<28} last capture")
    for j in journeys:
        insp = (avj.get(j.id) or {}).get("classification") or "-"
        found = latest_capture_for(cfg.capture_root, j.id)
        if found:
            run, rec = found
            st = staleness(rec, max_age_days=max_age, current_fingerprint=av.get("home_ui_fingerprint")
                           if (av.get("home_ui_fingerprint") and rec.get("ui_fingerprint") == av.get("home_ui_fingerprint"))
                           else None)
            last = f"{run.run_id} ({st['status']}, {st['age_days']}d)"
        else:
            last = "-"
        _print(f"{j.id:<30} {j.name[:29]:<30} {j.state_change:<9} {j.expected_privacy:<8} {insp:<28} {last}")
    _print("\nSelect journeys by id, number or slug: capture 06 | capture courses | capture all")
    return 0


def _list_channels(cfg: CaptureConfig) -> int:
    from tools.browser_capture.inspector import read_availability
    try:
        lib = _channels(cfg)
    except ChannelError as exc:
        _print(f"ERROR: {exc}")
        return 2
    av = read_availability(cfg) or {}
    avc = av.get("channels") or {}
    inv = av.get("content_inventory") or {}
    _print(f"Channel library: {cfg.channel_library_path}")
    _print(f"Last inspection: {av.get('inspected_at') or '(none — run inspect; every channel is NOT_INSPECTED)'}\n")
    _print(f"{'channel id':<24} {'name':<26} {'status':<30} {'capturable':<11} {'items':<6} last capture")
    for ch in lib.channels:
        st = avc.get(ch.id)
        cls = (st or {}).get("classification") or CHANNEL_NOT_INSPECTED
        ok, _why = channel_capturability(st)
        jid = channel_journey_id(ch, lib.walkthrough_template)
        found = latest_capture_for(cfg.capture_root, jid)
        last = f"{found[0].run_id}" if found else "-"
        _print(f"{ch.id:<24} {ch.name[:25]:<26} {cls:<30} {'yes' if ok else 'no':<11} "
               f"{(st or {}).get('item_count', '-') if st else '-':<6} {last}")
    if inv:
        _print("\nContent areas (items by channel; UNCLASSIFIED = no explicit evidence):")
        for key, area in inv.items():
            by = ", ".join(f"{k}={v}" for k, v in sorted((area.get("by_channel") or {}).items())) or "-"
            _print(f"  {area.get('label', key):<14} {area.get('classification'):<30} {area.get('item_count', 0)} item(s): {by}")
    _print("\nCapture a channel overview only when its status is AVAILABLE / AVAILABLE_WITH_PRIVACY_RISK:")
    _print("  python scripts/boiler_academy_capture.py capture channel:<id>   (or channel:all)")
    return 0


# ---------------------------------------------------------------------------
# capture
# ---------------------------------------------------------------------------

def cmd_capture(args) -> int:
    cfg = _cfg_from_args(args)
    try:
        cfg.require_base_url()
        journeys = _resolve_capture_selection(cfg, args.journeys)
    except (ConfigError, JourneyError, ChannelError) as exc:
        _print(f"ERROR: {exc}")
        return 2
    if not journeys:
        _print("ERROR: nothing selected")
        return 2
    from tools.browser_capture.capture import CaptureError, run_capture
    from tools.browser_capture.driver import DriverError, SessionExpired
    resume = None
    if args.resume:
        try:
            resume = resolve_run(cfg.capture_root, args.resume)
        except FileNotFoundError as exc:
            _print(f"ERROR: {exc}")
            return 2
    label = "all" if any(s.lower() in ("all", "channel:all") for s in args.journeys) \
        else "-".join(j.slug for j in journeys)[:32]
    single = len(journeys) == 1 and not any(s.lower() in ("all", "channel:all") for s in args.journeys)
    try:
        manifest = run_capture(
            cfg, journeys, label=label, headless=args.headless or None,
            allow_state_change=bool(args.allow_state_change), resume_run=resume,
            require_inspection=not (args.no_inspection_check or single), log=_print)
    except SessionExpired as exc:
        _print(f"\nSESSION EXPIRED: {exc}")
        _print("Manual login required: python scripts/boiler_academy_capture.py login")
        return 3
    except (CaptureError, DriverError) as exc:
        _print(f"\nERROR: {exc}")
        return 1
    s = manifest.data["summary"]
    _print(f"\nRun {manifest.run_id}: captured={s['captured']} failed={s['failed']} "
           f"skipped={s['skipped']} blocked={s['blocked']}")
    _print(f"Manifest: {manifest.path}")
    if s["captured"]:
        _print("\nNext: python scripts/boiler_academy_capture.py handoff --run "
               f"{manifest.run_id} --journeys <ids> --title \"...\"")
    return 0 if s["failed"] == 0 else 1


# ---------------------------------------------------------------------------
# handoff / verify
# ---------------------------------------------------------------------------

def cmd_handoff(args) -> int:
    cfg = _cfg_from_args(args)
    from tools.browser_capture.handoff import (
        HandoffError, select_sources, start_production, write_handoff_record,
    )
    from tools.browser_capture.inspector import read_availability
    try:
        journeys = _journeys(cfg)
        manifest: Optional[RunManifest] = None
        if args.run:
            manifest = resolve_run(cfg.capture_root, args.run)
        if args.full_walkthrough:
            selected = [j for j in journeys if j.include_in_full_walkthrough]
            title = args.title or cfg.handoff.get("full_walkthrough_title")
            kind = "complete_walkthrough"
        else:
            if not args.journeys:
                _print("ERROR: --journeys <ids> (or --full-walkthrough) is required")
                return 2
            selected = _resolve_capture_selection(cfg, args.journeys)
            title = args.title or (selected[0].production_label if len(selected) == 1
                                   else "Boiler Academy Learning Hub walkthrough")
            kind = "short_walkthrough" if len(selected) == 1 else "complete_walkthrough"
        av = read_availability(cfg) or {}
        ids = [j.id for j in selected]
        if args.full_walkthrough:
            # only journeys that actually have a capture
            have = [jid for jid in ids if latest_capture_for(cfg.capture_root, jid) or
                    (manifest and (manifest.journey(jid) or {}).get("status") == "CAPTURED")]
            missing = [jid for jid in ids if jid not in have]
            if missing:
                _print(f"note: no capture yet for {', '.join(missing)} — they are left out of this handoff")
            ids = have
            if not ids:
                _print("ERROR: no captured journeys available for the full walkthrough")
                return 1
        sources = select_sources(cfg, manifest, ids, current_fingerprint=av.get("home_ui_fingerprint"))
        run_dir = manifest.run_dir if manifest else (
            resolve_run(cfg.capture_root, "latest").run_dir)
        path, record = write_handoff_record(
            cfg, run_dir=run_dir, title=title, kind=kind,
            lesson_type=args.type or cfg.handoff.get("default_lesson_type", "platform-update"),
            sources=sources, notes=args.note)
    except (JourneyError, ChannelError, HandoffError, FileNotFoundError, ConfigError) as exc:
        _print(f"ERROR: {exc}")
        return 2
    _print(f"Handoff record: {path}")
    _print(f"  title   : {title}")
    _print(f"  sources : {len(sources)} capture(s), read-only, referenced by absolute path + SHA-256")
    for s in sources:
        flag = " MASKING" if s["masking_required"] else ""
        stale = s["staleness"]["status"]
        _print(f"    - {s['journey_id']:<30} {s['duration_seconds']}s  {stale}{flag}")
    if record["privacy"]["masking_required_any"]:
        _print("  privacy : masking required for " + ", ".join(record["privacy"]["journeys_requiring_masking"]))
    if record["staleness"]["any_possibly_stale"]:
        _print("  WARNING : at least one capture is POSSIBLY_STALE — re-capture before production if the UI changed")
    _print("\nStart the Hybrid production with the existing owner command:\n")
    _print("  " + record["command"]["display"] + "\n")
    if args.start:
        try:
            res = start_production(record, projects_dir=Path(args.projects_dir) if args.projects_dir else None)
        except HandoffError as exc:
            _print(f"ERROR: {exc}")
            return 1
        _print(f"Project created: {res['project_id']}  ({res['project_dir']})")
        _print(f"Handoff copied to: {res['handoff_copy']}")
    return 0


def cmd_verify(args) -> int:
    cfg = _cfg_from_args(args)
    try:
        m = resolve_run(cfg.capture_root, args.run or "latest")
    except FileNotFoundError as exc:
        _print(f"ERROR: {exc}")
        return 2
    from tools.browser_capture.inspector import read_availability
    av = read_availability(cfg) or {}
    max_age = int(cfg.staleness.get("max_age_days", 30))
    bad = 0
    _print(f"Run {m.run_id}")
    for jid in m.data["order"]:
        rec = m.journey(jid) or {}
        if rec.get("status") != "CAPTURED":
            _print(f"  {jid:<30} {rec.get('status')}")
            continue
        h = verify_video_hash(rec)
        st = staleness(rec, max_age_days=max_age, current_fingerprint=av.get("home_ui_fingerprint"))
        if not h["ok"]:
            bad += 1
        _print(f"  {jid:<30} hash={'OK' if h['ok'] else 'MISMATCH'} {st['status']} "
               f"{('; '.join(st['reasons'])) if st['reasons'] else ''}")
    return 0 if bad == 0 else 1


def cmd_policy(args) -> int:
    cfg = _cfg_from_args(args)
    _print("Automation will NEVER do these by default:")
    for item in NEVER_BY_DEFAULT:
        _print(f"  - {item}")
    _print("\nAllowed actions: " + ", ".join(cfg.policy.get("allowed_actions", [])))
    _print("State-changing actions (need owner approval + --allow-state-change): "
           + ", ".join(cfg.policy.get("state_changing_actions", [])))
    _print(f"Blocked click keywords: {len(cfg.policy.get('blocked_click_keywords', []))}")
    return 0


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="boiler_academy_capture.py",
                                description="Boiler Academy Learning Hub demo capture system")
    p.add_argument("--config", help="override the tracked config path (tests)")
    p.add_argument("--local-config", help="override the local config path (tests)")
    p.add_argument("--base-url", help="Learning Hub base URL (prefer the local config / env)")
    p.add_argument("--profile-dir", help="override the browser profile directory")
    p.add_argument("--capture-root", help="override the capture output root")
    p.add_argument("--headless", action="store_true", help="run the browser headless (tests/CI only)")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="check environment, config and git safety")
    sub.add_parser("login", help="open a visible browser for manual demo-member login")
    s = sub.add_parser("session", help="saved session status")
    s.add_argument("--probe", action="store_true", help="launch the browser and verify the session live")
    s.add_argument("--clear", action="store_true", help="remove the session marker (profile untouched)")
    i = sub.add_parser("inspect", help="map member areas, classify journeys AND training channels (read-only)")
    i.add_argument("journeys", nargs="*", help="optional subset of feature journeys (default: all)")
    i.add_argument("--no-channels", action="store_true", help="skip the channel dimension")
    i.add_argument("--no-inventory", action="store_true", help="skip the content inventory")
    ls = sub.add_parser("list", help="journeys, inspection results and captures")
    ls.add_argument("--runs", action="store_true", help="list capture runs instead")
    ls.add_argument("--channels", action="store_true", help="list training channels and their observed status")
    c = sub.add_parser("capture", help="record journeys as clean source MP4s")
    c.add_argument("journeys", nargs="+",
                   help="feature journeys: ids/numbers/slugs or 'all'; channels: channel:<id> or channel:all")
    c.add_argument("--resume", help="continue an existing run id (skips captured journeys)")
    c.add_argument("--allow-state-change", action="store_true",
                   help="permit owner-approved state-changing journeys (requires approval block)")
    c.add_argument("--no-inspection-check", action="store_true",
                   help="capture without a prior inspection (single journeys already skip the check)")
    h = sub.add_parser("handoff", help="create an OpenMontage Hybrid handoff from captures")
    h.add_argument("--run", help="capture run id (default: newest capture of each journey)")
    h.add_argument("--journeys", help="comma-separated journey ids/slugs")
    h.add_argument("--full-walkthrough", action="store_true",
                   help="all captured journeys flagged include_in_full_walkthrough")
    h.add_argument("--title")
    h.add_argument("--type", help="Boiler Academy lesson type (default: platform-update)")
    h.add_argument("--note")
    h.add_argument("--start", action="store_true", help="also create the project via scripts/boiler_academy.py")
    h.add_argument("--projects-dir", help="override projects root (tests)")
    v = sub.add_parser("verify", help="re-hash captured videos and report staleness")
    v.add_argument("run", nargs="?")
    sub.add_parser("policy", help="print what automation never does by default")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):   # legacy Windows consoles: never crash on a dash
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "journeys", None) and isinstance(args.journeys, str):
        args.journeys = [s.strip() for s in args.journeys.split(",") if s.strip()]
    handlers = {
        "doctor": cmd_doctor, "login": cmd_login, "session": cmd_session, "inspect": cmd_inspect,
        "list": cmd_list, "capture": cmd_capture, "handoff": cmd_handoff, "verify": cmd_verify,
        "policy": cmd_policy,
    }
    try:
        return handlers[args.command](args)
    except ConfigError as exc:
        _print(f"ERROR: {exc}")
        return 2
    except KeyboardInterrupt:
        _print("\nInterrupted.")
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
