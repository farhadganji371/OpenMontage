"""Authenticated browser session — owner logs in manually, profile lives outside Git.

What this module does:
  * prepares the persistent Chromium profile directory (outside the repo),
    writing a tiny Preferences file that disables the password manager;
  * records a *state* file (no secrets: timestamps, host, landing path) after
    the owner has logged in manually;
  * decides whether the saved session looks usable (present / missing / expired)
    from that state file plus a live probe performed by the driver.

What it never does: read cookies, tokens or storage; type credentials; touch
OTP/MFA; copy the profile anywhere.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from tools.browser_capture.config import REPO_ROOT, CaptureConfig, ConfigError

STATE_FILE = "session-state.json"
STATE_VERSION = "1.0"


class SessionError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SessionState:
    version: str
    profile_dir: str
    base_host: str
    logged_in_at: str
    last_verified_at: str
    landing_path: str
    playwright_version: str
    browser_version: str
    note: str = ("Marker only. Authentication data lives in the Chromium profile next to "
                 "this file and is never copied, read or committed by OpenMontage.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def ensure_profile_dir(cfg: CaptureConfig) -> Path:
    """Create the profile dir (outside the repo) and seed Preferences."""
    if cfg.profile_is_inside_repo():
        raise ConfigError(
            f"profile_dir {cfg.profile_dir} is inside the repository {REPO_ROOT}. "
            "The authenticated browser profile must live outside Git "
            "(default D:/OpenMontageData/browser-profiles/boiler-academy-demo)."
        )
    prof = cfg.profile_dir
    prof.mkdir(parents=True, exist_ok=True)
    seed_profile_preferences(prof, cfg.browser.get("profile_preferences") or {})
    # Belt and braces: a .gitignore inside the profile root, in case someone
    # ever initialises a repo above it.
    gi = prof / ".gitignore"
    if not gi.exists():
        gi.write_text("*\n!.gitignore\n", encoding="utf-8")
    return prof


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def seed_profile_preferences(profile_dir: Path, prefs: dict[str, Any]) -> Path:
    """Merge password-manager-off prefs into <profile>/Default/Preferences.

    Chromium reads this file at launch. We only ever *add* our keys; existing
    unrelated keys (and the logged-in state, which lives elsewhere) are kept.
    """
    default_dir = profile_dir / "Default"
    default_dir.mkdir(parents=True, exist_ok=True)
    pref_path = default_dir / "Preferences"
    existing: dict[str, Any] = {}
    if pref_path.exists():
        try:
            existing = json.loads(pref_path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            existing = {}
    merged = _deep_merge(existing, prefs or {})
    if merged != existing or not pref_path.exists():
        pref_path.write_text(json.dumps(merged), encoding="utf-8")
    return pref_path


def state_path(cfg: CaptureConfig) -> Path:
    return cfg.profile_dir / STATE_FILE


def read_state(cfg: CaptureConfig) -> Optional[SessionState]:
    p = state_path(cfg)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return SessionState(**{k: data.get(k, "") for k in SessionState.__dataclass_fields__})
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def write_state(cfg: CaptureConfig, *, landing_url: str, playwright_version: str,
                browser_version: str, logged_in_at: Optional[str] = None) -> SessionState:
    base_host = cfg.base_host or ""
    parts = urlsplit(landing_url)
    st = SessionState(
        version=STATE_VERSION,
        profile_dir=str(cfg.profile_dir),
        base_host=base_host,
        logged_in_at=logged_in_at or _now(),
        last_verified_at=_now(),
        landing_path=parts.path or "/",
        playwright_version=playwright_version,
        browser_version=browser_version,
    )
    state_path(cfg).write_text(json.dumps(st.to_dict(), indent=2), encoding="utf-8")
    return st


def touch_verified(cfg: CaptureConfig) -> None:
    st = read_state(cfg)
    if st:
        st.last_verified_at = _now()
        state_path(cfg).write_text(json.dumps(st.to_dict(), indent=2), encoding="utf-8")


def clear_state(cfg: CaptureConfig) -> None:
    p = state_path(cfg)
    if p.exists():
        p.unlink()


def looks_like_login_url(url: str, cfg: CaptureConfig) -> bool:
    low = (url or "").lower()
    path = urlsplit(low).path or ""
    return any(marker in path or marker in low for marker in cfg.login_url_markers)


def session_status(cfg: CaptureConfig) -> dict[str, Any]:
    """Offline view of the saved session (no browser launched)."""
    prof = cfg.profile_dir
    st = read_state(cfg)
    exists = prof.exists() and any(prof.iterdir()) if prof.exists() else False
    status = "MISSING"
    if exists and st:
        status = "PRESENT"
        if cfg.base_host and st.base_host and st.base_host.lower() != cfg.base_host.lower():
            status = "HOST_MISMATCH"
    elif exists and not st:
        status = "PROFILE_WITHOUT_STATE"
    return {
        "status": status,
        "profile_dir": str(prof),
        "profile_exists": exists,
        "inside_repo": cfg.profile_is_inside_repo(),
        "state": st.to_dict() if st else None,
        "next_action": {
            "MISSING": "run: python scripts/boiler_academy_capture.py login",
            "PROFILE_WITHOUT_STATE": "run: python scripts/boiler_academy_capture.py login",
            "HOST_MISMATCH": "profile was logged into a different host — run login again",
            "PRESENT": "ok — a live probe (session --probe / inspect) confirms it is still valid",
        }[status],
    }
