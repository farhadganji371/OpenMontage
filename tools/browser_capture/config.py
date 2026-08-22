"""Configuration for the Learning Hub capture layer.

Layering (later wins for the keys it sets):

    1. tracked  config/boiler-academy-learning-hub-capture.yaml   (reusable logic)
    2. local    config/boiler-academy-learning-hub-capture.local.yaml (gitignored;
                the real URL, machine paths)
    3. env      BA_LEARNING_HUB_BASE_URL, BA_LEARNING_HUB_LOGIN_PATH,
                BA_LEARNING_HUB_PROFILE_DIR, BA_LEARNING_HUB_CAPTURE_ROOT,
                BA_LEARNING_HUB_BROWSERS_PATH

No credentials are read or stored by this module, ever.
"""

from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TRACKED_CONFIG = REPO_ROOT / "config" / "boiler-academy-learning-hub-capture.yaml"
LOCAL_CONFIG = REPO_ROOT / "config" / "boiler-academy-learning-hub-capture.local.yaml"

EXAMPLE_LOCAL_CONFIG = REPO_ROOT / "config" / "boiler-academy-learning-hub-capture.local.yaml.example"
LOCAL_CONFIG_DISPLAY = str(Path("config") / LOCAL_CONFIG.name)   # owner-facing relative path

ENV_BASE_URL = "BA_LEARNING_HUB_BASE_URL"
ENV_LOGIN_PATH = "BA_LEARNING_HUB_LOGIN_PATH"
ENV_PROFILE_DIR = "BA_LEARNING_HUB_PROFILE_DIR"
ENV_CAPTURE_ROOT = "BA_LEARNING_HUB_CAPTURE_ROOT"
ENV_BROWSERS_PATH = "BA_LEARNING_HUB_BROWSERS_PATH"

# Keys the local override may set. Anything else in the local file is ignored
# (and reported) so environment files cannot silently rewrite policy.
LOCAL_OVERRIDABLE = {
    "learning_hub": {"base_url", "login_path", "allowed_hosts", "login_url_markers",
                     "logged_in_selector", "locked_text_markers"},
    "paths": {"profile_dir", "capture_root", "browsers_path", "channel_library"},
    "browser": {"headless", "locale", "timezone", "color_scheme"},
}


class ConfigError(ValueError):
    """Raised for unusable configuration (missing/invalid URL, bad paths)."""


# ---------------------------------------------------------------------------
# Placeholder / non-real host detection. The shipped template value is checked
# explicitly (constant + whatever the .example file currently ships), then
# generic placeholder shapes, then RFC 2606 reserved example/test domains.
# Loopback hosts stay valid so local fixtures can be used.
# ---------------------------------------------------------------------------
EXAMPLE_PLACEHOLDER_HOST = "replace-with-the-real-learning-hub-host"
_PLACEHOLDER_HOST_RE = re.compile(
    r"(replace[-_ ]?with|your[-_ ]|placeholder|change[-_]?me|<[^>]*>|^xxx|\bxxx\b|\btodo\b|"
    r"learning[-_]hub[-_]host|real[-_]host|insert[-_]|fill[-_]in|enter[-_]your)", re.I)
_RESERVED_TLDS = ("example", "invalid", "test")
_RESERVED_HOSTS = ("example.com", "example.net", "example.org")


def _shipped_placeholder_hosts() -> set[str]:
    hosts = {EXAMPLE_PLACEHOLDER_HOST}
    try:
        data = yaml.safe_load(EXAMPLE_LOCAL_CONFIG.read_text(encoding="utf-8")) or {}
        url = (data.get("learning_hub") or {}).get("base_url")
        host = urlsplit(str(url)).hostname if url else None
        if host:
            hosts.add(host.lower())
    except (OSError, ValueError, yaml.YAMLError):
        pass
    return hosts


def placeholder_reason(host: Optional[str]) -> Optional[str]:
    """Why a host is obviously not a real Learning Hub host, or None if it may be real."""
    h = (host or "").strip().strip(".").lower()
    if not h:
        return "missing host"
    if h in _shipped_placeholder_hosts():
        return "it is the shipped template placeholder"
    if _PLACEHOLDER_HOST_RE.search(h):
        return "it looks like a placeholder, not a real host"
    labels = h.split(".")
    if h in _RESERVED_HOSTS or any(h.endswith("." + r) for r in _RESERVED_HOSTS) or labels[-1] in _RESERVED_TLDS:
        return "it uses a reserved example/test domain"
    return None


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _set_it_hint() -> str:
    return (f"Set the real Learning Hub URL in:\n  {LOCAL_CONFIG_DISPLAY}\n"
            f"(learning_hub.base_url — or env {ENV_BASE_URL}); https:// is recommended. "
            "No login is performed by validation.")


def validate_base_url(url: Optional[str]) -> str:
    """Accept only absolute http(s) URLs with a real-looking host; return normalised form.

    Rejects: empty/null, non-http(s), missing host, embedded credentials,
    whitespace, the shipped template placeholder, generic placeholder shapes and
    RFC 2606 reserved example/test domains. Never contacts the URL.
    """
    if url is None or not isinstance(url, str) or not url.strip():
        raise ConfigError("Learning Hub base URL is not set (empty/null).\n" + _set_it_hint())
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ConfigError(f"Invalid Learning Hub URL {url!r}: scheme must be http:// or https://.\n" + _set_it_hint())
    if not parts.netloc or not parts.hostname:
        raise ConfigError(f"Invalid Learning Hub URL {url!r}: missing host.\n" + _set_it_hint())
    if parts.username or parts.password:
        raise ConfigError("Learning Hub URL must not embed credentials (user:pass@host).\n" + _set_it_hint())
    if any(ch.isspace() for ch in url):
        raise ConfigError(f"Invalid Learning Hub URL {url!r}: contains whitespace.\n" + _set_it_hint())
    reason = placeholder_reason(parts.hostname)
    if reason:
        raise ConfigError(f"Learning Hub base URL {url!r} is not usable: {reason}.\n" + _set_it_hint())
    return url.rstrip("/")


@dataclass
class CaptureConfig:
    raw: dict[str, Any]
    tracked_path: Path
    local_path: Optional[Path]
    local_ignored_keys: list[str] = field(default_factory=list)
    # Set when the configured base_url failed validation (placeholder, reserved
    # domain, bad syntax). Loading never fails on it so `doctor` can report it;
    # every browser command calls require_base_url() and refuses to start.
    base_url_error: Optional[str] = None

    # ----- learning hub -----
    @property
    def base_url(self) -> Optional[str]:
        return self.raw["learning_hub"].get("base_url")

    @property
    def base_url_valid(self) -> bool:
        return bool(self.base_url) and self.base_url_error is None

    def require_base_url(self) -> str:
        return validate_base_url(self.base_url)

    @property
    def base_host(self) -> Optional[str]:
        if not self.base_url_valid:
            return None
        return urlsplit(self.base_url).hostname

    @property
    def login_url(self) -> str:
        base = self.require_base_url()
        lp = self.raw["learning_hub"].get("login_path")
        if not lp:
            return base
        if lp.startswith("http://") or lp.startswith("https://"):
            return lp
        return base + "/" + lp.lstrip("/")

    @property
    def allowed_hosts(self) -> set[str]:
        hosts = set(h.lower() for h in (self.raw["learning_hub"].get("allowed_hosts") or []))
        if self.base_host:
            hosts.add(self.base_host.lower())
        return hosts

    def url_allowed(self, url: str) -> bool:
        """Same-origin rule: only hosts in allowed_hosts (and their subdomains)."""
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            return False
        if not host:
            return url.startswith("about:blank")
        for allowed in self.allowed_hosts:
            if host == allowed or host.endswith("." + allowed):
                return True
        return False

    def resolve_path(self, path_or_url: str) -> str:
        """Turn a journey path into an absolute same-origin URL."""
        if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
            return path_or_url
        return self.require_base_url() + "/" + path_or_url.lstrip("/")

    @property
    def login_url_markers(self) -> list[str]:
        return [m.lower() for m in self.raw["learning_hub"].get("login_url_markers") or []]

    @property
    def locked_text_markers(self) -> list[str]:
        return [m.lower() for m in self.raw["learning_hub"].get("locked_text_markers") or []]

    @property
    def logged_in_selector(self) -> Optional[str]:
        return self.raw["learning_hub"].get("logged_in_selector") or None

    # ----- paths -----
    @property
    def profile_dir(self) -> Path:
        return Path(self.raw["paths"]["profile_dir"]).expanduser()

    @property
    def capture_root(self) -> Path:
        return Path(self.raw["paths"]["capture_root"]).expanduser()

    @property
    def browsers_path(self) -> Optional[Path]:
        bp = self.raw["paths"].get("browsers_path")
        return Path(bp).expanduser() if bp else None

    @property
    def journey_library_path(self) -> Path:
        p = Path(self.raw["paths"]["journey_library"])
        return p if p.is_absolute() else REPO_ROOT / p

    @property
    def channel_library_path(self) -> Path:
        p = Path(self.raw["paths"].get("channel_library") or "config/boiler-academy-learning-hub-channels.yaml")
        return p if p.is_absolute() else REPO_ROOT / p

    # ----- sections -----
    @property
    def browser(self) -> dict[str, Any]:
        return self.raw["browser"]

    @property
    def recording(self) -> dict[str, Any]:
        return self.raw["recording"]

    @property
    def pauses(self) -> dict[str, Any]:
        return self.raw["pauses"]

    @property
    def policy(self) -> dict[str, Any]:
        return self.raw["policy"]

    @property
    def privacy(self) -> dict[str, Any]:
        return self.raw["privacy"]

    @property
    def inspection(self) -> dict[str, Any]:
        return self.raw["inspection"]

    @property
    def staleness(self) -> dict[str, Any]:
        return self.raw["staleness"]

    @property
    def handoff(self) -> dict[str, Any]:
        return self.raw["handoff"]

    @property
    def classifications(self) -> list[str]:
        return list(self.raw["classifications"])

    def profile_is_inside_repo(self) -> bool:
        try:
            self.profile_dir.resolve().relative_to(REPO_ROOT.resolve())
            return True
        except (ValueError, OSError):
            return False

    def capture_root_is_inside_repo(self) -> bool:
        try:
            self.capture_root.resolve().relative_to(REPO_ROOT.resolve())
            return True
        except (ValueError, OSError):
            return False

    def apply_browsers_path_env(self) -> None:
        """Honour paths.browsers_path by exporting PLAYWRIGHT_BROWSERS_PATH."""
        if self.browsers_path and not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(self.browsers_path)

    def public_summary(self) -> dict[str, Any]:
        """Safe-to-print view (no secrets exist, but keep it short)."""
        return {
            "base_url": (self.base_url if self.base_url_valid else
                         ("(not set)" if not self.base_url else "(INVALID: " + (self.base_url_error or "").splitlines()[0] + ")")),
            "login_url": (self.login_url if self.base_url_valid else "(not set)"),
            "profile_dir": str(self.profile_dir),
            "capture_root": str(self.capture_root),
            "journey_library": str(self.journey_library_path),
            "headless": bool(self.browser.get("headless")),
            "viewport": self.browser.get("viewport"),
            "recording": {k: self.recording.get(k) for k in ("width", "height", "fps", "container")},
            "local_config": str(self.local_path) if self.local_path else None,
            "local_ignored_keys": list(self.local_ignored_keys),
        }


def _filter_local(local: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    kept: dict[str, Any] = {}
    ignored: list[str] = []
    for section, values in (local or {}).items():
        allowed = LOCAL_OVERRIDABLE.get(section)
        if allowed is None or not isinstance(values, dict):
            ignored.append(section)
            continue
        for key, val in values.items():
            if key in allowed:
                kept.setdefault(section, {})[key] = val
            else:
                ignored.append(f"{section}.{key}")
    return kept, ignored


def load_config(
    tracked_path: Path = TRACKED_CONFIG,
    local_path: Optional[Path] = LOCAL_CONFIG,
    *,
    env: Optional[dict[str, str]] = None,
    overrides: Optional[dict[str, Any]] = None,
) -> CaptureConfig:
    """Load tracked + local + env configuration.

    ``overrides`` is a programmatic layer used by the CLI flags and tests; it is
    applied last and is not filtered.
    """
    env = os.environ if env is None else env
    with open(tracked_path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    for section in ("learning_hub", "paths", "browser", "recording", "pauses",
                    "policy", "privacy", "inspection", "staleness", "handoff",
                    "classifications"):
        if section not in raw:
            raise ConfigError(f"tracked capture config missing section {section!r}")

    ignored: list[str] = []
    used_local: Optional[Path] = None
    if local_path and Path(local_path).exists():
        with open(local_path, encoding="utf-8") as f:
            local_raw = yaml.safe_load(f) or {}
        if not isinstance(local_raw, dict):
            raise ConfigError(f"local config {local_path} must be a mapping")
        kept, ignored = _filter_local(local_raw)
        raw = _deep_merge(raw, kept)
        used_local = Path(local_path)

    env_layer: dict[str, Any] = {}
    if env.get(ENV_BASE_URL):
        env_layer.setdefault("learning_hub", {})["base_url"] = env[ENV_BASE_URL]
    if env.get(ENV_LOGIN_PATH):
        env_layer.setdefault("learning_hub", {})["login_path"] = env[ENV_LOGIN_PATH]
    if env.get(ENV_PROFILE_DIR):
        env_layer.setdefault("paths", {})["profile_dir"] = env[ENV_PROFILE_DIR]
    if env.get(ENV_CAPTURE_ROOT):
        env_layer.setdefault("paths", {})["capture_root"] = env[ENV_CAPTURE_ROOT]
    if env.get(ENV_BROWSERS_PATH):
        env_layer.setdefault("paths", {})["browsers_path"] = env[ENV_BROWSERS_PATH]
    raw = _deep_merge(raw, env_layer)

    if overrides:
        raw = _deep_merge(raw, overrides)

    base_url_error: Optional[str] = None
    configured = raw["learning_hub"].get("base_url")
    if configured not in (None, ""):
        try:
            raw["learning_hub"]["base_url"] = validate_base_url(str(configured))
        except ConfigError as exc:
            # keep the raw value only so doctor can say WHY it is unusable; it is never used
            base_url_error = str(exc)
            raw["learning_hub"]["base_url"] = str(configured)

    return CaptureConfig(raw=raw, tracked_path=Path(tracked_path), local_path=used_local,
                         local_ignored_keys=ignored, base_url_error=base_url_error)
