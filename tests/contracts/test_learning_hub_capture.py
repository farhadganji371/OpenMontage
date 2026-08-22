"""Contract tests for the Boiler Academy Learning Hub DEMO CAPTURE SYSTEM.

No live Learning Hub, no credentials. A loopback fixture "Learning Hub" (a
tiny HTTP server with a cookie "session") stands in for the real platform, so
the same code path — persistent profile, session probe, read-only navigation,
recording, transcode, manifest, privacy flags, handoff — is exercised end to
end with Playwright/Chromium headless when available. Pure-logic tests
(config, policy, journeys, manifest, staleness, handoff records) always run.

Guarantees proven here:
  * session paths live outside the repo; the session marker holds no secrets
  * the local URL override / profiles / captures are gitignored; tracked
    config has no URL
  * journey parsing + read-only vocabulary; state-changing journeys need an
    owner approval block AND --allow-state-change
  * the click guard refuses submit/keyword/off-origin/mailto/toggle targets
  * invalid URLs are rejected; off-origin goto is refused
  * failed navigation -> NOT_PRESENT / FAILED without killing the run
  * expired/missing auth -> SessionExpired (exit 3) — never a silent capture
  * recording metadata (1920x1080, 30 fps, SHA-256, timestamps) in the manifest
  * privacy findings are masked and raise the classification
  * resume skips captured journeys; failures are recorded and the run continues
  * handoff record references absolute path + SHA, detects tampering, and the
    printed command is the existing `scripts/boiler_academy.py new --mode hybrid`
  * AUTHENTICATION SEMANTICS ARE PRESERVED: cookies are never read, extended,
    converted or logged by the capture layer; a site-granted persistent session
    is reused unchanged; session-only cookies / expiry => clean manual login
  * CHANNEL dimension: five planned channels, observed-state classification,
    explicit-evidence content assignment (else UNCLASSIFIED), channel metadata
    in manifests, refusal to capture unobserved / empty / inaccessible channels
  * LIFECYCLE: the persistent context keeps a keepalive page and never passes
    through zero pages (create-then-close), so new_page()/login/sequential
    captures never hit Target.createTarget "Failed to open a new tab"
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.browser_capture import config as cfgmod  # noqa: E402
from tools.browser_capture.config import ConfigError, load_config, validate_base_url  # noqa: E402
from tools.browser_capture.journeys import JourneyError, load_journey_library, parse_journey, select_journeys  # noqa: E402
from tools.browser_capture.manifest import (  # noqa: E402
    RunManifest, latest_capture_for, make_run_id, resolve_run, staleness, ui_fingerprint, verify_video_hash,
)
from tools.browser_capture.policy import ClickGuard, validate_journey_actions  # noqa: E402
from tools.browser_capture.privacy import (  # noqa: E402
    CLASS_AVAILABLE, CLASS_EMPTY, CLASS_NOT_PRESENT, CLASS_PRIVACY, CLASS_STATE, CLASS_UNAVAILABLE,
    analyse_scan, classify, mask_email,
)
from tools.browser_capture.recorder import build_transcode_command, sha256_file  # noqa: E402
from tools.browser_capture.session import (  # noqa: E402
    ensure_profile_dir, read_state, seed_profile_preferences, session_status, write_state,
)
from tools.browser_capture import cli  # noqa: E402
from tools.browser_capture.channels import (  # noqa: E402
    CHANNEL_NOT_INSPECTED, UNCLASSIFIED, ChannelError, assign_channel, build_channel_journey,
    channel_capturability, channel_journey_id, load_channel_library,
)

CHANNELS = REPO_ROOT / "config" / "boiler-academy-learning-hub-channels.yaml"
PERSISTENT_TOKEN = "pt-SECRET-9f8e7d6c5b4a"     # fixture cookie VALUE — must never appear in any output

TRACKED = REPO_ROOT / "config" / "boiler-academy-learning-hub-capture.yaml"
JOURNEYS = REPO_ROOT / "config" / "boiler-academy-learning-hub-journeys.yaml"

try:
    from importlib.metadata import version as _v
    _v("playwright")
    from playwright.sync_api import sync_playwright  # noqa: F401
    _HAS_PW = True
except Exception:  # pragma: no cover
    _HAS_PW = False


def _chromium_ok() -> bool:
    if not _HAS_PW:
        return False
    try:
        from tools.browser_capture.driver import detect_chromium
        return bool(detect_chromium()["ok"])
    except Exception:
        return False


_HAS_BROWSER = _chromium_ok()
_HAS_FFMPEG = subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0 \
    if os.name else False
browser_required = pytest.mark.skipif(not (_HAS_BROWSER and _HAS_FFMPEG),
                                      reason="Playwright Chromium + ffmpeg required (local, no network)")


# ---------------------------------------------------------------------------
# Fixture Learning Hub (loopback)
# ---------------------------------------------------------------------------

PAGE = """<!doctype html><html><head><title>{title}</title></head><body>
<header><nav>
 <a href="/">Home</a> <a href="/courses">Courses</a> <a href="/discussions">Discussions</a>
 <a href="/members">Members</a> <a href="/resources">Resources</a> <a href="/settings">Settings</a>
 <a href="/locked">Locked</a> <a href="/empty">Empty</a> <a href="https://example.invalid/away">External</a>
 <a href="/channels/heating-gas">Heating &amp; Gas</a> <a href="/channels/f-gas-heat-pump">F-Gas / Heat Pump</a>
 <a href="/channels/homecare-club">HomeCare Club</a> <a href="/channels/mentors-trainers">Mentors &amp; Trainers</a>
 <a href="/logout">Log out</a>
</nav></header>
<main>{main}</main>
<footer>Fixture Learning Hub — demo member view</footer></body></html>"""

LOREM = ("Welcome back to the Boiler Academy Learning Hub. This dashboard shows your courses, the latest "
         "discussions, resources for gas engineers and the F.L.A.M.E. training pathway. " * 3)


def _pages() -> dict[str, str]:
    return {
        "/": PAGE.format(title="Dashboard · Learning Hub", main=f"<h1>Welcome, Demo Member</h1><p>{LOREM}</p>"
                         "<form method='post' action='/post'><textarea name='t'></textarea>"
                         "<button>Post</button></form><a href='/checkout'>Buy now</a>"
                         "<button type='button' id='menu'>Open menu</button>"),
        "/courses": PAGE.format(title="Courses", main="<h1>Courses</h1>" +
                                "".join(f"<article class='course-card'><a href='/courses/c{i}'>Course {i}: "
                                        f"Boiler basics module {i}</a><p>{LOREM[:200]}</p></article>"
                                        for i in range(1, 3)) +
                                "<article class='course-card'><a href='/courses/c3'>F-Gas / Heat Pump: "
                                f"Refrigerant basics</a><p>{LOREM[:200]}</p></article>"
                                "<article class='course-card'><a href='/courses/c4'>Electrical &amp; Renewables: "
                                f"Solar PV intro</a><p>{LOREM[:200]}</p></article>"
                                "<article class='course-card'><a href='/courses/c5'>Course 5: General site "
                                f"safety</a><p>{LOREM[:200]}</p></article>"),
        "/channels/heating-gas": PAGE.format(title="Heating & Gas", main="<h1>Heating &amp; Gas</h1>"
                                             f"<p>{LOREM}</p><ul><li><a href='/courses/c1'>Course 1: Boiler basics "
                                             "module 1</a></li><li><a href='/courses/c2'>Course 2: Boiler basics "
                                             "module 2</a></li><li><a href='/resources/r1'>Resource 1.pdf</a></li></ul>"),
        "/channels/f-gas-heat-pump": PAGE.format(title="F-Gas / Heat Pump", main="<h1>F-Gas / Heat Pump</h1>"
                                                 "<p>Nothing here yet</p>"),
        "/channels/homecare-club": PAGE.format(title="HomeCare Club", main="<h1>HomeCare Club</h1>"
                                               f"<p>Upgrade to unlock this content. {LOREM}</p>"),
        "/channels/mentors-trainers": PAGE.format(title="Mentors & Trainers", main="<h1>Mentors &amp; Trainers</h1>"
                                                  "<div class='member-list'>" +
                                                  "".join(f"<div class='member'><img class='avatar' alt='avatar' "
                                                          f"src='/a{i}.png'><span>Mentor {i}</span> "
                                                          f"<span>mentor{i}@example.org</span></div>" for i in range(1, 5))
                                                  + f"</div><p>{LOREM}</p>"),
        "/courses/c1": PAGE.format(title="Course 1", main="<h1>Course 1: Boiler basics</h1>"
                                   f"<p>{LOREM}</p><ul>" +
                                   "".join(f"<li class='lesson'><a href='/courses/c1/lessons/{i}'>Lesson {i}</a></li>"
                                           for i in range(1, 4)) +
                                   "</ul><form method='post' action='/complete'><button>Mark complete</button></form>"),
        "/courses/c1/lessons/1": PAGE.format(title="Lesson 1", main="<h1>Lesson 1</h1><div class='player'>"
                                             "<video controls width='640'></video></div>"
                                             f"<p>{LOREM}</p><form method='post' action='/complete'>"
                                             "<button>Mark complete</button></form>"),
        "/discussions": PAGE.format(title="Discussions", main="<h1>Discussions</h1>" +
                                    "".join(f"<article><img class='avatar' alt='avatar of Member {i}' src='/a{i}.png'>"
                                            f"<a href='/discussions/{i}'>Thread {i} about flue gas analysis</a>"
                                            f"<p>by Member {i} — {LOREM[:120]}</p></article>" for i in range(1, 6))),
        "/discussions/1": PAGE.format(title="Thread 1", main=f"<h1>Thread 1</h1><p>{LOREM}</p>"
                                      "<form method='post' action='/reply'><button>Reply</button></form>"),
        "/members": PAGE.format(title="Members", main="<h1>Members</h1><div class='member-list'>" +
                                "".join(f"<div class='member'><img class='avatar' alt='avatar' src='/a{i}.png'>"
                                        f"<span>Member {i}</span> <span>member{i}@example.org</span></div>"
                                        for i in range(1, 6)) + "</div>"),
        "/resources": PAGE.format(title="Resources", main="<h1>Resources</h1>" +
                                  "".join(f"<p class='resource'><a href='/resources/r{i}'>Resource {i}.pdf</a></p>"
                                          for i in range(1, 6)) + f"<p>{LOREM}</p>"),
        "/settings": PAGE.format(title="Settings", main="<h1>Settings</h1><form method='post' action='/save'>"
                                 "<input name='name' value='Demo Member'><input type='checkbox' name='n'>"
                                 "<button type='submit'>Save changes</button></form>"
                                 f"<p>{LOREM}</p>"),
        "/locked": PAGE.format(title="Locked", main="<h1>Premium</h1><p>Upgrade to unlock this content. "
                               f"{LOREM}</p>"),
        "/empty": PAGE.format(title="Empty", main="<p>Nothing here yet</p>"),
        "/login": "<!doctype html><html><head><title>Sign in</title></head><body><h1>Sign in</h1>"
                  "<form method='post' action='/login'><input name='u'><input type='password' name='p'>"
                  "<button>Sign in</button></form></body></html>",
    }


class _Hub:
    """Loopback fixture hub with a cookie session; counts any non-GET as a state change."""

    def __init__(self):
        self.pages = _pages()
        self.require_cookie = True
        self.expired = False
        self.non_get: list[str] = []
        self.hits: list[str] = []
        hub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def _send(self, code, body, headers=None):
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                path = self.path.split("?")[0]
                hub.hits.append(path)
                if path == "/dev-login":
                    # SESSION-ONLY cookie (no expiry) — the hardest case
                    self._send(302, "", {"Location": "/", "Set-Cookie": "demo_session=1; Path=/"})
                    return
                if path == "/dev-login-persistent":
                    # the SITE grants a persistent login (1 h); the capture layer must reuse it UNCHANGED
                    self._send(302, "", {"Location": "/",
                                         "Set-Cookie": f"demo_session=1; Path=/; Max-Age=3600",
                                         "X-Extra": "1"})
                    return
                if path == "/dev-login-persistent-token":
                    data = b""
                    self.send_response(302)
                    self.send_header("Location", "/")
                    self.send_header("Set-Cookie", "demo_session=1; Path=/; Max-Age=3600")
                    self.send_header("Set-Cookie", f"persist_token={PERSISTENT_TOKEN}; Path=/; Max-Age=3600; HttpOnly")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path == "/logout":
                    hub.non_get.append("GET /logout")
                    self._send(302, "", {"Location": "/login", "Set-Cookie": "demo_session=; Max-Age=0; Path=/"})
                    return
                if path == "/login":
                    self._send(200, hub.pages["/login"])
                    return
                cookie = self.headers.get("Cookie", "")
                if hub.require_cookie and (hub.expired or "demo_session=1" not in cookie):
                    self._send(302, "", {"Location": "/login"})
                    return
                if path in hub.pages:
                    self._send(200, hub.pages[path])
                elif path.startswith("/a") and path.endswith(".png"):
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                else:
                    self._send(404, "<html><head><title>Not found</title></head><body>404</body></html>")

            def do_POST(self):
                hub.non_get.append(f"POST {self.path}")
                self._send(405, "state change attempted")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def hub():
    h = _Hub()
    yield h
    h.close()


FAST = {
    "pauses": {"after_navigation": 0.15, "after_click": 0.15, "after_scroll": 0.05, "after_hover": 0.05,
               "before_screenshot": 0.05, "journey_tail": 0.2, "network_idle_timeout": 1.0,
               "scroll_step_pixels": 400, "scroll_step_interval": 0.01},
    "browser": {"headless": True, "navigation_timeout_seconds": 15, "action_timeout_seconds": 4},
    "recording": {"preset": "ultrafast", "crf": 28, "max_journey_seconds": 120},
}


def _cfg(tmp_path: Path, base_url: str | None, **extra):
    overrides = {"paths": {"profile_dir": str(tmp_path / "profile"),
                           "capture_root": str(tmp_path / "captures")}}
    if base_url:
        overrides["learning_hub"] = {"base_url": base_url}
    for k, v in FAST.items():
        overrides.setdefault(k, {}).update(v)
    for k, v in extra.items():
        overrides.setdefault(k, {}).update(v)
    return load_config(TRACKED, None, env={}, overrides=overrides)


def _journey(jid="06-courses", number=6, name="Courses", steps=None, **kw):
    raw = {"id": jid, "number": number, "name": name,
           "area": {"nav_names": [name], "candidate_paths": [f"/{name.lower()}"]},
           "privacy": {"expected": "low"}, "state_change": "none",
           "steps": steps or [{"action": "open_area"}, {"action": "settle"},
                              {"action": "screenshot", "name": "overview"},
                              {"action": "scroll", "direction": "down", "pixels": 400}]}
    raw.update(kw)
    return raw


def _login(cfg, *, session_only: bool = False, with_token: bool = False):
    """Simulate the owner's manual login with the profile and write the secret-free marker.

    By default the fixture site grants a 1-hour persistent login (the normal
    case for a real platform). session_only=True uses a session cookie, which
    Chromium legitimately drops on exit — the capture layer must NOT rescue it.
    """
    from tools.browser_capture.driver import BrowserDriver
    with BrowserDriver(cfg, headless=True) as d:
        d.new_page()
        path = "/dev-login" if session_only else ("/dev-login-persistent-token" if with_token else "/dev-login-persistent")
        r = d.goto(path)
        assert r.ok
        write_state(cfg, landing_url=d.current_url(), playwright_version="test", browser_version=d.browser_version)


def _profile_cookies(cfg):
    """TEST-ONLY read of the profile's cookie jar (via Playwright), to prove the layer changed nothing."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(cfg.profile_dir), headless=True)
        try:
            return ctx.cookies()
        finally:
            ctx.close()


# ===========================================================================
# 1. Config / URL handling / git safety
# ===========================================================================

class TestConfigAndSecrets:
    def test_tracked_config_has_no_url_and_no_secret_fields(self):
        raw = yaml.safe_load(TRACKED.read_text(encoding="utf-8"))
        assert raw["learning_hub"]["base_url"] is None
        blob = TRACKED.read_text(encoding="utf-8").lower()
        for forbidden in ("password:", "token:", "cookie:", "otp:", "secret:"):
            assert forbidden not in blob

    def test_journey_library_has_no_absolute_urls(self):
        blob = JOURNEYS.read_text(encoding="utf-8")
        assert "http://" not in blob and "https://" not in blob

    def test_local_override_and_data_dirs_are_gitignored(self):
        gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        assert "config/boiler-academy-learning-hub-capture.local.yaml" in gi
        assert "browser-profiles/" in gi and "captures/" in gi and "session-state.json" in gi
        for rel in ("config/boiler-academy-learning-hub-capture.local.yaml",
                    "browser-profiles/boiler-academy-demo/Default/Cookies",
                    "captures/boiler-academy-learning-hub/runs/x/videos/a.mp4"):
            out = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", rel], capture_output=True)
            assert out.returncode == 0, f"{rel} is not ignored"
        tracked = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files",
                                  "config/boiler-academy-learning-hub-capture.local.yaml"],
                                 capture_output=True, text=True).stdout.strip()
        assert tracked == ""

    def test_example_local_config_is_tracked_and_placeholder_only(self):
        ex = REPO_ROOT / "config" / "boiler-academy-learning-hub-capture.local.yaml.example"
        assert ex.exists()
        data = yaml.safe_load(ex.read_text(encoding="utf-8"))
        assert "REPLACE" in data["learning_hub"]["base_url"]

    def test_missing_base_url_is_a_clear_error(self, tmp_path):
        cfg = _cfg(tmp_path, None)
        with pytest.raises(ConfigError) as exc:
            cfg.require_base_url()
        assert "BA_LEARNING_HUB_BASE_URL" in str(exc.value)

    @pytest.mark.parametrize("bad", ["ftp://hub.demo-fixture.internal", "hub.demo-fixture.internal", "https://", "https:// hub.com",
                                     "https://user:pw@hub.demo-fixture.internal", "", "   ", None, "javascript:alert(1)",
                                     # placeholders / reserved example domains (DEFECT 1)
                                     "https://REPLACE-WITH-THE-REAL-LEARNING-HUB-HOST",
                                     "https://replace-with-the-real-learning-hub-host/",
                                     "https://learn.example.com", "https://example.com", "https://hub.example.org",
                                     "https://your-learning-hub.co.uk", "https://<your-host>", "https://hub.invalid",
                                     "https://learning.test", "https://placeholder.academy"])
    def test_invalid_urls_rejected(self, bad):
        with pytest.raises(ConfigError):
            validate_base_url(bad)

    def test_valid_url_normalised(self):
        assert validate_base_url("https://learn.demo-fixture.internal/") == "https://learn.demo-fixture.internal"

    def test_env_and_local_layering(self, tmp_path):
        local = tmp_path / "local.yaml"
        local.write_text(yaml.safe_dump({"learning_hub": {"base_url": "https://local.demo-fixture.internal"},
                                         "policy": {"blocked_click_keywords": []},   # must be IGNORED
                                         "paths": {"profile_dir": str(tmp_path / "p")}}), encoding="utf-8")
        cfg = load_config(TRACKED, local, env={})
        assert cfg.base_url == "https://local.demo-fixture.internal"
        assert any(k.startswith("policy") for k in cfg.local_ignored_keys)
        assert len(cfg.policy["blocked_click_keywords"]) > 10
        cfg2 = load_config(TRACKED, local, env={cfgmod.ENV_BASE_URL: "https://env.demo-fixture.internal/"})
        assert cfg2.base_url == "https://env.demo-fixture.internal"
        assert cfg2.url_allowed("https://env.demo-fixture.internal/courses")
        assert cfg2.url_allowed("https://cdn.env.demo-fixture.internal/x")
        assert not cfg2.url_allowed("https://evil.example.net/")

    def test_default_paths_outside_repo(self):
        cfg = load_config(TRACKED, None, env={})
        assert not cfg.profile_is_inside_repo()
        assert not cfg.capture_root_is_inside_repo()
        assert str(cfg.profile_dir).replace("\\", "/").startswith("D:/OpenMontageData/browser-profiles")


# ===========================================================================
# 2. Session handling (no secrets, outside git)
# ===========================================================================

class TestSession:
    def test_profile_inside_repo_refused(self, tmp_path):
        cfg = _cfg(tmp_path, "https://hub.demo-fixture.internal",
                   paths={"profile_dir": str(REPO_ROOT / "scratch-profile")})
        with pytest.raises(ConfigError):
            ensure_profile_dir(cfg)
        assert not (REPO_ROOT / "scratch-profile").exists()

    def test_profile_dir_seeded_with_password_manager_off(self, tmp_path):
        cfg = _cfg(tmp_path, "https://hub.demo-fixture.internal")
        prof = ensure_profile_dir(cfg)
        prefs = json.loads((prof / "Default" / "Preferences").read_text(encoding="utf-8"))
        assert prefs["credentials_enable_service"] is False
        assert prefs["profile"]["password_manager_enabled"] is False
        assert (prof / ".gitignore").read_text().startswith("*")
        # merge keeps unrelated keys
        (prof / "Default" / "Preferences").write_text(json.dumps({"other": 1, "profile": {"x": 2}}))
        seed_profile_preferences(prof, cfg.browser["profile_preferences"])
        prefs = json.loads((prof / "Default" / "Preferences").read_text(encoding="utf-8"))
        assert prefs["other"] == 1 and prefs["profile"]["x"] == 2
        assert prefs["profile"]["password_manager_enabled"] is False

    def test_state_marker_has_no_secrets_and_status_transitions(self, tmp_path):
        cfg = _cfg(tmp_path, "https://hub.demo-fixture.internal")
        assert session_status(cfg)["status"] == "MISSING"
        ensure_profile_dir(cfg)
        st = write_state(cfg, landing_url="https://hub.demo-fixture.internal/dashboard?x=1",
                         playwright_version="1.62.0", browser_version="151")
        data = json.loads((cfg.profile_dir / "session-state.json").read_text(encoding="utf-8"))
        for forbidden in ("cookie", "token", "password", "otp", "secret", "session_id"):
            assert forbidden not in json.dumps(data).lower()
        assert data["landing_path"] == "/dashboard"
        assert data["base_host"] == "hub.demo-fixture.internal"
        assert read_state(cfg).logged_in_at == st.logged_in_at
        assert session_status(cfg)["status"] == "PRESENT"
        cfg2 = _cfg(tmp_path, "https://other.demo-fixture.internal")
        assert session_status(cfg2)["status"] == "HOST_MISMATCH"


# ===========================================================================
# 3. Journey parsing + read-only policy
# ===========================================================================

class TestJourneysAndPolicy:
    def test_library_loads_14_proposed_journeys(self):
        cfg = load_config(TRACKED, None, env={})
        js = load_journey_library(JOURNEYS, cfg.policy)
        assert len(js) == 14
        assert [j.number for j in js] == list(range(1, 15))
        names = {j.name for j in js}
        for expected in ("Welcome / Dashboard", "Profile & Settings", "Notifications", "Main Navigation",
                         "Discussions", "Courses", "Inside a Course", "Lesson Player",
                         "Progress / Mark Complete", "F.L.A.M.E. Training", "Resources", "Members",
                         "Online Members / Leaderboard", "Affiliate Offers"):
            assert expected in names
        mark = next(j for j in js if j.id == "09-progress-mark-complete")
        assert mark.state_change == "required"
        assert mark.include_in_full_walkthrough is False
        high = {j.id for j in js if j.expected_privacy == "high"}
        assert {"12-members", "05-discussions", "14-affiliate-offers", "02-profile-settings"} <= high

    def test_select_journeys_variants(self):
        cfg = load_config(TRACKED, None, env={})
        js = load_journey_library(JOURNEYS, cfg.policy)
        assert [j.id for j in select_journeys(js, ["courses"])] == ["06-courses"]
        assert [j.id for j in select_journeys(js, ["6"])] == ["06-courses"]
        assert [j.id for j in select_journeys(js, ["06-courses", "resources"])] == ["06-courses", "11-resources"]
        assert len(select_journeys(js, ["all"])) == 14
        with pytest.raises(JourneyError):
            select_journeys(js, ["nope"])

    def test_unknown_action_rejected(self):
        cfg = load_config(TRACKED, None, env={})
        with pytest.raises(JourneyError):
            parse_journey(_journey(steps=[{"action": "open_area"}, {"action": "inject_dom"}]), cfg.policy)

    def test_absolute_goto_and_bad_key_rejected(self):
        cfg = load_config(TRACKED, None, env={})
        with pytest.raises(JourneyError):
            parse_journey(_journey(steps=[{"action": "goto", "path": "https://evil.example/x"}]), cfg.policy)
        with pytest.raises(JourneyError):
            parse_journey(_journey(steps=[{"action": "key", "key": "Enter"}]), cfg.policy)

    def test_state_changing_journey_needs_approval_and_flag(self):
        cfg = load_config(TRACKED, None, env={})
        raw = _journey(steps=[{"action": "open_area"}, {"action": "fill", "target": {"selector": "#x"}, "value": "y"}])
        problems = validate_journey_actions(raw, cfg.policy, allow_state_change_flag=True)
        assert any("state_change is not 'approved'" in p for p in problems)
        assert any("owner_approval" in p for p in problems)
        raw["state_change"] = "approved"
        raw["owner_approval"] = {"approved_by": "owner", "approved_at": "2026-08-22", "reason": "demo"}
        assert validate_journey_actions(raw, cfg.policy, allow_state_change_flag=True) == []
        flagless = validate_journey_actions(raw, cfg.policy, allow_state_change_flag=False)
        assert any("--allow-state-change" in p for p in flagless)
        # structurally valid, so the library accepts it; the runner re-checks the flag
        j = parse_journey(raw, cfg.policy)
        assert j.state_change == "approved"

    @pytest.mark.parametrize("facts,allowed,why", [
        ({"tag": "a", "href": "/courses", "resolved_href": "https://hub.demo-fixture.internal/courses", "text": "Courses"}, True, "ok"),
        ({"tag": "button", "type": "button", "text": "Open menu"}, True, "ok"),
        ({"tag": "button", "type": "submit", "in_form": True, "is_submit": True, "text": "Go"}, False, "submit"),
        ({"tag": "button", "type": "button", "text": "Mark complete"}, False, "keyword"),
        ({"tag": "a", "href": "/buy", "resolved_href": "https://hub.demo-fixture.internal/buy", "text": "Buy now"}, False, "keyword"),
        ({"tag": "a", "href": "https://evil.example.net/x", "resolved_href": "https://evil.example.net/x", "text": "Partner"}, False, "origin"),
        ({"tag": "a", "href": "mailto:someone@demo-fixture.internal", "text": "Email"}, False, "mailto"),
        ({"tag": "input", "type": "checkbox", "checkbox_like": True}, False, "toggle"),
        ({"tag": "input", "type": "text"}, False, "typing"),
        ({"tag": "a", "href": "/logout", "resolved_href": "https://hub.demo-fixture.internal/logout", "text": "Log out"}, False, "keyword"),
        ({"tag": "button", "type": "button", "text": "Postcode lookup"}, True, "word boundary"),
        ({"tag": "button", "type": "button", "text": "Next", "disabled": True}, False, "disabled"),
    ])
    def test_click_guard(self, facts, allowed, why):
        cfg = load_config(TRACKED, None, env={})
        guard = ClickGuard(cfg.policy, allowed_hosts={"hub.demo-fixture.internal"})
        d = guard.decide(facts)
        assert d.allowed is allowed, f"{why}: {d.reason}"

    def test_guard_relaxes_only_with_owner_flag_but_never_origin_or_mailto(self):
        cfg = load_config(TRACKED, None, env={})
        guard = ClickGuard(cfg.policy, allowed_hosts={"hub.demo-fixture.internal"}, allow_state_change=True)
        assert guard.decide({"tag": "button", "type": "submit", "is_submit": True, "in_form": True,
                             "text": "Mark complete"}).allowed
        assert not guard.decide({"tag": "a", "href": "https://evil.example.net/", "resolved_href":
                                 "https://evil.example.net/", "text": "x"}).allowed
        assert not guard.decide({"tag": "a", "href": "mailto:x@y.z", "text": "x"}).allowed


# ===========================================================================
# 4. Privacy + classification (pure)
# ===========================================================================

class TestPrivacyAndClassification:
    def test_mask_email(self):
        assert mask_email("demo.user@example.co.uk") == "d***@e***.co.uk"
        assert "@" not in mask_email("nonsense")

    def test_analyse_scan_masks_and_scores(self):
        cfg = load_config(TRACKED, None, env={})
        f = analyse_scan({"email_count": 2, "email_samples": ["a@b.com", "c@d.org"], "avatar_count": 5,
                          "member_block_count": 4, "text_sample": "your referral link is here",
                          "password_fields": 0}, cfg.privacy)
        assert f.email_samples_masked == ["a***@b***.com", "c***@d***.org"]
        assert "a@b.com" not in json.dumps(f.to_dict())
        assert f.risk_level == "high"
        assert "referral link" in f.sensitive_markers

    def test_classify_matrix(self):
        k = dict(reachable=True, redirected_to_login=False, locked=False, http_status=200, nav_present=True,
                 empty=False, declared_state_change="none", findings=None)
        assert classify(**k)[0] == CLASS_AVAILABLE
        assert classify(**{**k, "declared_state_change": "required"})[0] == CLASS_STATE
        assert classify(**{**k, "redirected_to_login": True})[0] == CLASS_UNAVAILABLE
        assert classify(**{**k, "locked": True})[0] == CLASS_UNAVAILABLE
        assert classify(**{**k, "http_status": 403})[0] == CLASS_UNAVAILABLE
        assert classify(**{**k, "empty": True})[0] == CLASS_EMPTY
        assert classify(**{**k, "reachable": False, "nav_present": False, "http_status": 404})[0] == CLASS_NOT_PRESENT
        assert classify(**{**k, "reachable": False, "nav_present": True, "http_status": 500})[0] == CLASS_UNAVAILABLE
        assert classify(**{**k, "expected_privacy": "high"})[0] == CLASS_PRIVACY
        cfg = load_config(TRACKED, None, env={})
        f = analyse_scan({"email_count": 1, "email_samples": ["a@b.c"], "text_sample": ""}, cfg.privacy)
        assert classify(**{**k, "findings": f})[0] == CLASS_PRIVACY


# ===========================================================================
# 5. Manifest, staleness, recorder command (pure)
# ===========================================================================

class TestManifestAndStaleness:
    def test_run_manifest_roundtrip_and_counts(self, tmp_path):
        m = RunManifest.create(tmp_path, make_run_id("all"), base_host="h", journeys=[
            {"id": "01-a", "name": "A", "number": 1}, {"id": "02-b", "name": "B", "number": 2}],
            config_summary={})
        assert m.data["summary"]["pending"] == 2
        m.set_journey("01-a", {"status": "CAPTURED", "video": {"path": "x", "sha256": "y"}})
        m.set_journey("02-b", {"status": "FAILED", "error": "boom"})
        m2 = RunManifest.load(m.run_dir)
        assert m2.data["summary"] == {"captured": 1, "failed": 1, "skipped": 0, "blocked": 0, "pending": 0}
        assert m2.captured_ids() == ["01-a"]
        assert resolve_run(tmp_path, "latest").run_id == m.run_id
        with pytest.raises(FileNotFoundError):
            resolve_run(tmp_path, "nope")

    def test_staleness_never_silently_current(self, tmp_path):
        assert staleness({}, max_age_days=30)["status"] == "UNKNOWN"
        old = {"captured_at": "2020-01-01T00:00:00+00:00"}
        s = staleness(old, max_age_days=30)
        assert s["status"] == "POSSIBLY_STALE" and any("days old" in r for r in s["reasons"])
        from tools.browser_capture.manifest import now_iso
        fresh = {"captured_at": now_iso(), "ui_fingerprint": "abc"}
        assert staleness(fresh, max_age_days=30)["status"] == "CURRENT"
        assert staleness(fresh, max_age_days=30, current_fingerprint="zzz")["status"] == "POSSIBLY_STALE"
        missing = {"captured_at": now_iso(), "video": {"path": str(tmp_path / "gone.mp4")}}
        assert "missing" in " ".join(staleness(missing, max_age_days=30)["reasons"])

    def test_ui_fingerprint_stable_and_sensitive(self):
        a = ui_fingerprint("T", ["Courses", "Members"], ["H1"])
        assert a == ui_fingerprint("T", ["Members", "courses "], ["H1"])
        assert a != ui_fingerprint("T", ["Courses", "Members", "Shop"], ["H1"])

    def test_transcode_command_contract(self, tmp_path):
        cfg = load_config(TRACKED, None, env={})
        cmd = build_transcode_command(tmp_path / "a.webm", tmp_path / "a.mp4", cfg.recording, trim_lead_seconds=0.8)
        s = " ".join(cmd)
        assert "-ss 0.800" in s and "fps=30" in s and "scale=1920:1080" in s and "-an" in s
        assert "libx264" in s and "yuv420p" in s and "+faststart" in s

    def test_sha256_file(self, tmp_path):
        p = tmp_path / "f.bin"
        p.write_bytes(b"abc")
        assert sha256_file(p) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


# ===========================================================================
# 6. CLI behaviour without a browser
# ===========================================================================

class TestCliOffline:
    """Offline CLI behaviour. Every call isolates --local-config to a nonexistent
    path so the suite never reads the owner's real local config or contacts the
    real Learning Hub, regardless of machine state."""

    def _iso(self, tmp_path, *args):
        return ["--local-config", str(tmp_path / "none.yaml"),
                "--capture-root", str(tmp_path / "c"), "--profile-dir", str(tmp_path / "p"), *args]

    def test_list_and_policy_work_without_inspection(self, tmp_path, capsys):
        rc = cli.main(self._iso(tmp_path, "list"))
        out = capsys.readouterr().out
        assert rc == 0 and "06-courses" in out and "run inspect" in out
        assert cli.main(["policy"]) == 0
        out = capsys.readouterr().out
        assert "mark lessons complete" in out and "store credentials" in out

    def test_capture_without_url_or_unknown_journey_exits_2(self, tmp_path, capsys):
        # no base_url anywhere (local config isolated) -> refuse, never contact any host
        rc = cli.main(self._iso(tmp_path, "capture", "courses"))
        assert rc == 2 and "BA_LEARNING_HUB_BASE_URL" in capsys.readouterr().out
        rc = cli.main(self._iso(tmp_path, "--base-url", "https://hub.demo-fixture.internal", "capture", "nope"))
        assert rc == 2 and "unknown journey" in capsys.readouterr().out

    def test_doctor_runs(self, tmp_path, capsys):
        rc = cli.main(self._iso(tmp_path, "doctor"))
        out = capsys.readouterr().out
        assert "journey library" in out and "outside repo" in out
        # isolated: base_url unset -> MISSING -> exit 1, and no login recommendation
        assert "[MISSING] learning hub base_url" in out and "login" not in out.split("Next:")[-1]
        assert rc == 1

    def test_handoff_without_captures_exits_2(self, tmp_path, capsys):
        rc = cli.main(self._iso(tmp_path, "handoff", "--journeys", "courses"))
        assert rc == 2


# ===========================================================================
# 7. Browser-backed contracts against the loopback fixture hub
# ===========================================================================

@browser_required
class TestLiveFixtureHub:
    def test_site_granted_persistent_session_is_reused_unchanged(self, hub, tmp_path):
        """The SITE issued a 1-hour login. After restart the profile is still logged in and the
        cookie expiry is exactly what the site set — not extended, not converted."""
        import time as _t
        from tools.browser_capture.driver import BrowserDriver
        from tools.browser_capture.inspector import probe_session
        cfg = _cfg(tmp_path, hub.base_url)
        before = _t.time()
        _login(cfg)
        names = {p.name for p in cfg.profile_dir.iterdir()}
        assert "session-state.json" in names and ".gitignore" in names
        for p in cfg.profile_dir.rglob("*"):
            if p.is_file() and p.suffix in (".json", ".txt", ".yaml"):
                assert "demo_session" not in p.read_text(encoding="utf-8", errors="ignore")
        with BrowserDriver(cfg, headless=True) as d:
            d.new_page()
            probe = probe_session(driver=d, cfg=cfg)
        assert probe["ok"] and probe["manual_login_required"] is False
        jar = {c["name"]: c for c in _profile_cookies(cfg)}
        assert "demo_session" in jar
        exp = jar["demo_session"]["expires"]
        assert before + 3600 - 120 <= exp <= before + 3600 + 900, exp   # ~1 h as granted, NOT 30 days
        assert exp < before + 2 * 3600

    def test_session_only_cookie_means_manual_login_again_never_a_bypass(self, hub, tmp_path):
        """Session cookie with no expiry: Chromium drops it on exit. The next run must report a
        clean manual-login requirement; nothing may re-login, extend or rescue the session."""
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.driver import BrowserDriver, SessionExpired
        from tools.browser_capture.inspector import probe_session, run_inspection
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg, session_only=True)
        hits_after_login = len(hub.hits)
        with BrowserDriver(cfg, headless=True) as d:
            d.new_page()
            probe = probe_session(driver=d, cfg=cfg)
        assert probe["ok"] is False and probe["manual_login_required"] is True
        assert probe["looks_like_login"] is True
        js = [parse_journey(_journey(), cfg.policy)]
        with pytest.raises(SessionExpired) as exc:
            run_inspection(cfg, js, headless=True, log=lambda m: None)
        assert "Manual login required" in str(exc.value)
        with pytest.raises(SessionExpired):
            run_capture(cfg, js, label="x", headless=True, require_inspection=False, log=lambda m: None)
        # no automatic bypass: the login endpoints were never called again, nothing was POSTed,
        # and the profile's cookie jar has no resurrected session cookie
        assert "/dev-login" not in hub.hits[hits_after_login:]
        assert hub.non_get == []
        assert all(c["name"] != "demo_session" for c in _profile_cookies(cfg))
        assert not list((cfg.capture_root / "runs").glob("*/videos/*.mp4")) if (cfg.capture_root / "runs").exists() else True

    def test_capture_layer_never_calls_cookie_apis_and_never_logs_values(self, hub, tmp_path, monkeypatch):
        """Spy on Playwright's cookie APIs for the whole login -> inspect -> capture path and prove the
        capture layer never reads, adds or clears cookies, and no cookie value reaches any output."""
        from playwright.sync_api import BrowserContext
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.inspector import run_inspection
        calls: list[str] = []
        for name in ("cookies", "add_cookies", "clear_cookies", "storage_state"):
            orig = getattr(BrowserContext, name)
            def spy(self, *a, _n=name, _o=orig, **k):
                calls.append(_n)
                return _o(self, *a, **k)
            monkeypatch.setattr(BrowserContext, name, spy)
        cfg = _cfg(tmp_path, hub.base_url)
        logs: list[str] = []
        _login(cfg, with_token=True)
        js = [parse_journey(_journey(), cfg.policy)]
        run_inspection(cfg, js, headless=True, log=logs.append)
        m = run_capture(cfg, js, label="spy", headless=True, log=logs.append)
        assert m.data["summary"]["captured"] == 1
        assert calls == [], f"capture layer touched cookie APIs: {calls}"
        blob = "\n".join(logs)
        for p in list(cfg.capture_root.rglob("*.json")) + list(cfg.capture_root.rglob("*.md")) + \
                [cfg.profile_dir / "session-state.json"]:
            blob += p.read_text(encoding="utf-8", errors="ignore")
        assert PERSISTENT_TOKEN not in blob
        assert "demo_session=1" not in blob
        # and the source tree itself has no cookie handling at all
        src = "".join(f.read_text(encoding="utf-8") for f in (REPO_ROOT / "tools" / "browser_capture").glob("*.py"))
        for forbidden in (".cookies(", "add_cookies", "clear_cookies", "storage_state", "expires"):
            assert forbidden not in src, forbidden

    def test_missing_session_is_detected_not_captured(self, hub, tmp_path):
        from tools.browser_capture.driver import SessionExpired
        from tools.browser_capture.inspector import run_inspection
        cfg = _cfg(tmp_path, hub.base_url)
        js = [parse_journey(_journey(), cfg.policy)]
        with pytest.raises(SessionExpired):
            run_inspection(cfg, js, headless=True, log=lambda m: None)
        assert not (cfg.capture_root / "journey-availability.json").exists()

    def test_inspection_classifies_from_observed_states(self, hub, tmp_path):
        from tools.browser_capture.inspector import read_availability, run_inspection
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        js = [parse_journey(j, cfg.policy) for j in (
            _journey("06-courses", 6, "Courses"),
            _journey("12-members", 12, "Members", privacy={"expected": "high",
                                                           "masking_hints": ["names"]}),
            _journey("05-discussions", 5, "Discussions"),
            _journey("15-locked", 15, "Locked"),
            _journey("16-empty", 16, "Empty"),
            _journey("17-ghost", 17, "Ghost", area={"nav_names": ["Ghost area"], "candidate_paths": ["/ghost"]}),
            _journey("09-progress", 9, "Progress", state_change="required"),
        )]
        report = run_inspection(cfg, js, headless=True, log=lambda m: None)
        cls = {jid: r["classification"] for jid, r in report["journeys"].items()}
        assert cls["06-courses"] == CLASS_AVAILABLE
        assert cls["12-members"] == CLASS_PRIVACY
        assert cls["05-discussions"] == CLASS_PRIVACY       # avatars + member blocks raise it
        assert cls["15-locked"] == CLASS_UNAVAILABLE
        assert cls["16-empty"] == CLASS_EMPTY
        assert cls["17-ghost"] == CLASS_NOT_PRESENT
        assert cls["09-progress"] == CLASS_STATE
        # masked privacy evidence, never raw e-mails
        members = report["journeys"]["12-members"]
        assert members["privacy"]["email_count"] >= 5
        assert "member1@example.org" not in json.dumps(report)
        # navigation map of member areas
        paths = {l["path"] for l in report["navigation_map"]}
        assert {"/courses", "/members", "/resources"} <= paths
        assert not any("example.invalid" in l.get("path", "") for l in report["navigation_map"])
        av = read_availability(cfg)
        assert av["journeys"]["06-courses"]["capturable"] is True
        assert av["journeys"]["15-locked"]["capturable"] is False
        assert av["journeys"]["06-courses"]["resolved_entry"]["kind"] in ("nav", "path")
        # read-only: the fixture saw no POST and no logout
        assert hub.non_get == []
        md = list((cfg.capture_root / "inspections").glob("*.md"))
        assert md and "NOT_PRESENT" in md[0].read_text(encoding="utf-8")

    def test_capture_produces_clean_sources_with_metadata_and_privacy_flags(self, hub, tmp_path):
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.handoff import select_sources, write_handoff_record
        from tools.browser_capture.inspector import run_inspection
        from tools.browser_capture.recorder import probe_video
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        inside = _journey("07-inside-a-course", 7, "Inside a Course",
                          area={"nav_names": ["Courses"], "candidate_paths": ["/courses"]},
                          steps=[{"action": "open_area"},
                                 {"action": "click", "target": {"selector_any": ["main a[href*='/courses/']"], "nth": 0}},
                                 {"action": "settle"}, {"action": "screenshot", "name": "course"},
                                 {"action": "hover", "target": {"selector_any": ["main a[href*='lesson']"]}, "optional": True},
                                 # non-optional blocked click -> must be refused but NOT executed
                                 {"action": "click", "target": {"text": "Mark complete"}, "optional": True},
                                 {"action": "key", "key": "Escape"},
                                 {"action": "scroll", "direction": "down", "pixels": 300},
                                 {"action": "back"}])
        members = _journey("12-members", 12, "Members", privacy={"expected": "high", "masking_hints": ["names"]})
        js = [parse_journey(j, cfg.policy) for j in (_journey(), inside, members)]
        run_inspection(cfg, js, headless=True, log=lambda m: None)
        m = run_capture(cfg, js, label="test", headless=True, log=lambda m: None)
        s = m.data["summary"]
        assert s["captured"] == 3 and s["failed"] == 0, json.dumps(m.data, indent=1)[:2000]
        for jid in ("06-courses", "07-inside-a-course", "12-members"):
            rec = m.journey(jid)
            v = rec["video"]
            p = Path(v["path"])
            assert p.exists() and p.suffix == ".mp4" and p.is_absolute()
            assert sha256_file(p) == v["sha256"] == rec["sha256"]
            assert v["probe"]["width"] == 1920 and v["probe"]["height"] == 1080
            assert abs(v["probe"]["fps"] - 30) < 0.01
            assert v["probe"]["duration_seconds"] > 0.5
            assert v["probe"]["has_audio"] is False
            assert rec["captured_at"] and rec["journey_name"] and rec["navigation_steps"]
            assert rec["state_change_occurred"] is False
            assert rec["screenshots"] and all(Path(x).exists() for x in rec["screenshots"])
            assert Path(rec["evidence_path"]).exists()
            assert probe_video(p).codec == "h264"
        # raw webm removed (keep_raw_webm false) and no stray recordings
        assert not list((m.run_dir / "videos").glob("*.webm"))
        assert not (m.run_dir / "videos" / "raw").exists() or not list((m.run_dir / "videos" / "raw").iterdir())
        # privacy flags
        mem = m.journey("12-members")
        assert mem["classification"] == CLASS_PRIVACY and mem["masking_required"] is True
        assert mem["privacy"]["email_count"] >= 5 and "member1@example.org" not in json.dumps(m.data)
        assert "names" in mem["masking_regions"]
        assert m.journey("06-courses")["masking_required"] is False
        # the blocked 'Mark complete' click was refused, recorded, and nothing was POSTed
        steps = m.journey("07-inside-a-course")["navigation_steps"]
        blocked = [st for st in steps if st.get("blocked")]
        assert blocked and "refused" in blocked[0]["detail"]
        assert hub.non_get == []
        assert m.journey("07-inside-a-course")["entry_path"] == "/courses"
        # handoff record + command + tamper detection
        sources = select_sources(cfg, m, ["06-courses", "12-members"])
        path, record = write_handoff_record(cfg, run_dir=m.run_dir, title="Courses walkthrough",
                                            kind="short_walkthrough", lesson_type="platform-update", sources=sources)
        assert path.exists()
        argv = record["command"]["argv"]
        assert argv[:5] == ["python", "scripts/boiler_academy.py", "new", "--mode", "hybrid"]
        assert "--type" in argv and "platform-update" in argv
        assert argv.count("--source") == 2 and all(Path(a).is_absolute() for a in argv if a.endswith(".mp4"))
        assert record["privacy"]["journeys_requiring_masking"] == ["12-members"]
        assert record["sources"][0]["staleness"]["status"] == "CURRENT"
        assert "read-only" in record["source_policy"]
        # tamper -> hash mismatch -> refused
        vp = Path(m.journey("06-courses")["video"]["path"])
        vp.write_bytes(vp.read_bytes() + b"x")
        from tools.browser_capture.handoff import HandoffError
        with pytest.raises(HandoffError):
            select_sources(cfg, m, ["06-courses"])
        assert verify_video_hash(m.journey("06-courses"))["ok"] is False

    def test_failed_navigation_is_recorded_and_run_continues_then_resumes(self, hub, tmp_path):
        from tools.browser_capture.capture import run_capture
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        ghost = _journey("17-ghost", 17, "Ghost", area={"nav_names": ["Ghost"], "candidate_paths": ["/ghost"]})
        js = [parse_journey(j, cfg.policy) for j in (ghost, _journey())]
        m = run_capture(cfg, js, label="fail", headless=True, require_inspection=False, log=lambda m: None)
        assert m.journey("17-ghost")["status"] == "FAILED"
        assert "area not found" in m.journey("17-ghost")["error"]
        assert m.journey("06-courses")["status"] == "CAPTURED"
        assert not list((m.run_dir / "videos").glob("17-ghost*"))
        # resume: captured journey skipped, failed one retried (still fails) — manifest stays truthful
        m2 = run_capture(cfg, js, label="fail", headless=True, require_inspection=False,
                         resume_run=RunManifest.load(m.run_dir), log=lambda m: None)
        assert m2.run_id == m.run_id
        assert m2.journey("06-courses")["status"] == "CAPTURED"
        assert m2.journey("17-ghost")["status"] == "FAILED"
        assert latest_capture_for(cfg.capture_root, "06-courses")[0].run_id == m.run_id

    def test_expired_session_mid_capture_raises_and_marks_failed(self, hub, tmp_path):
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.driver import SessionExpired
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        js = [parse_journey(_journey(), cfg.policy)]
        hub.expired = True
        with pytest.raises(SessionExpired):
            run_capture(cfg, js, label="exp", headless=True, require_inspection=False, log=lambda m: None)
        runs = list((cfg.capture_root / "runs").iterdir())
        assert runs and not list(runs[0].glob("videos/*.mp4"))

    def test_state_change_journeys_blocked_and_offsite_goto_refused(self, hub, tmp_path):
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.driver import BrowserDriver
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        approved = _journey("20-approved", 20, "Courses", state_change="approved",
                            owner_approval={"approved_by": "o", "approved_at": "2026-08-22", "reason": "t"},
                            steps=[{"action": "open_area"}, {"action": "fill", "target": {"selector": "#x"}}])
        required = _journey("09-progress", 9, "Courses", state_change="required")
        js = [parse_journey(j, cfg.policy) for j in (approved, required)]
        m = run_capture(cfg, js, label="blocked", headless=True, require_inspection=False, log=lambda m: None)
        assert m.journey("20-approved")["status"] == "BLOCKED"
        assert "--allow-state-change" in m.journey("20-approved")["blocked_reason"]
        assert m.journey("09-progress")["status"] == "BLOCKED"
        assert hub.non_get == []
        with BrowserDriver(cfg, headless=True) as d:
            d.new_page()
            r = d.goto("https://example.invalid/away")
            assert r.ok is False and r.blocked is True
            # external nav link click is refused by the guard, logout too
            d.goto("/")
            r = d.click({"role": "link", "name": "^External$"})
            assert r.blocked and "origin" in r.detail
            r = d.click({"role": "link", "name": "^Log out$"})
            assert r.blocked
            r = d.click({"role": "button", "name": "^Post$"})
            assert r.blocked
            r = d.click({"role": "button", "name": "^Open menu$"})
            assert r.ok
        assert hub.non_get == []

    def test_cli_end_to_end_with_fixture_hub(self, hub, tmp_path, capsys, monkeypatch):
        """login (simulated), inspect, list, capture, handoff --start through the real CLI."""
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        lib = tmp_path / "journeys.yaml"
        lib.write_text(yaml.safe_dump({"journeys": [_journey(), _journey("11-resources", 11, "Resources")]}),
                       encoding="utf-8")
        tracked = tmp_path / "tracked.yaml"
        raw = yaml.safe_load(TRACKED.read_text(encoding="utf-8"))
        raw["paths"]["journey_library"] = str(lib)
        for k, v in FAST.items():
            raw[k].update(v)
        tracked.write_text(yaml.safe_dump(raw), encoding="utf-8")
        common = ["--config", str(tracked), "--local-config", str(tmp_path / "none.yaml"),
                  "--base-url", hub.base_url, "--profile-dir", str(cfg.profile_dir),
                  "--capture-root", str(cfg.capture_root), "--headless"]
        assert cli.main(common + ["session"]) == 0
        assert cli.main(common + ["inspect"]) == 0
        out = capsys.readouterr().out
        assert "AVAILABLE" in out
        assert cli.main(common + ["list"]) == 0
        assert "06-courses" in capsys.readouterr().out
        assert cli.main(common + ["capture", "all"]) == 0
        out = capsys.readouterr().out
        assert "captured=2" in out
        assert cli.main(common + ["verify"]) == 0
        projects = tmp_path / "projects"
        rc = cli.main(common + ["handoff", "--full-walkthrough", "--start", "--projects-dir", str(projects)])
        out = capsys.readouterr().out
        assert rc == 0, out
        assert "--mode hybrid" in out and "Project created: ba-" in out
        proj = next(projects.glob("ba-*"))
        intake = json.loads((proj / "artifacts" / "intake.json").read_text(encoding="utf-8"))
        assert intake["creation_mode"] == "hybrid" and intake["pipeline_type"] == "boiler-lesson"
        assert len(intake["sources"]) == 2
        for src in intake["sources"]:
            assert Path(src["path"]).exists() and src["sha256"] == sha256_file(Path(src["path"]))
        assert "Learning Hub Complete Walkthrough" in intake["title"]
        hand = json.loads((proj / "artifacts" / "learning-hub-capture-handoff.json").read_text(encoding="utf-8"))
        assert hand["record_type"] == "learning_hub_capture_handoff"
        assert "read-only" in hand["source_policy"]
        # source files untouched by the handoff (no copies written beside them)
        run_dir = next((cfg.capture_root / "runs").iterdir())
        assert sorted(p.suffix for p in (run_dir / "videos").iterdir()) == [".mp4", ".mp4"]
        assert hub.non_get == []


# ===========================================================================
# 8. CHANNEL dimension (content families) — pure
# ===========================================================================

class TestChannelsPure:
    def test_five_planned_channels_load(self):
        lib = load_channel_library(CHANNELS)
        assert [c.name for c in lib.channels] == ["Heating & Gas", "F-Gas / Heat Pump", "Electrical & Renewables",
                                                  "HomeCare Club", "Mentors & Trainers"]
        assert [c.id for c in lib.channels] == ["heating-gas", "f-gas-heat-pump", "electrical-renewables",
                                                "homecare-club", "mentors-trainers"]
        assert all(c.candidate_paths == [] for c in lib.channels)          # URLs are not guessed
        assert lib.get("Heat Pump").id == "f-gas-heat-pump"
        assert lib.get("4").id == "homecare-club"
        with pytest.raises(ChannelError):
            lib.get("plumbing")
        assert [a["key"] for a in lib.content_areas] == ["courses", "resources", "discussions", "events"]
        assert lib.assignment["evidence_kinds"] == ["listed_on_channel_page", "label_names_channel"]

    def test_invalid_channel_library_rejected(self, tmp_path):
        bad = tmp_path / "ch.yaml"
        bad.write_text(yaml.safe_dump({"channels": [{"id": "Bad Id", "name": "x"}],
                                       "walkthrough_template": {"steps": [{"action": "open_area"}]}}), encoding="utf-8")
        with pytest.raises(ChannelError):
            load_channel_library(bad)
        bad.write_text(yaml.safe_dump({"channels": [{"id": "ok", "name": "x",
                                                      "candidate_paths": ["https://guess.example/x"]}],
                                       "walkthrough_template": {"steps": [{"action": "open_area"}]}}), encoding="utf-8")
        with pytest.raises(ChannelError):
            load_channel_library(bad)

    def test_assignment_is_explicit_evidence_only(self):
        lib = load_channel_library(CHANNELS)
        paths = {"heating-gas": {"/courses/c1"}, "f-gas-heat-pump": set()}
        assert assign_channel({"label": "Course 1: Boiler basics", "path": "/courses/c1"}, lib.channels,
                              channel_item_paths=paths) == ("heating-gas", "listed_on_channel_page")
        assert assign_channel({"label": "F-Gas / Heat Pump: Refrigerant basics", "path": "/courses/c3"},
                              lib.channels, channel_item_paths=paths) == ("f-gas-heat-pump", "label_names_channel")
        assert assign_channel({"label": "Intro to heat pumps", "path": "/courses/c9"},
                              lib.channels, channel_item_paths=paths)[0] == "f-gas-heat-pump"   # alias in label
        # topical words are NOT evidence
        assert assign_channel({"label": "Boiler fault finding", "path": "/courses/c7"},
                              lib.channels, channel_item_paths=paths) == (UNCLASSIFIED, None)
        # conflicting evidence -> UNCLASSIFIED, never a guess
        assert assign_channel({"label": "Heating & Gas and F-Gas joint session", "path": "/x"},
                              lib.channels, channel_item_paths=paths) == (UNCLASSIFIED, "conflicting_evidence")
        # listed on one channel's page but labelled with another -> conflicting -> UNCLASSIFIED (never forced)
        assert assign_channel({"label": "Course 1", "path": "/courses/c1", "context": "F-Gas"},
                              lib.channels, channel_item_paths=paths) == (UNCLASSIFIED, "conflicting_evidence")

    def test_unobserved_channel_is_never_capturable(self):
        ok, why = channel_capturability(None)
        assert ok is False and CHANNEL_NOT_INSPECTED in why
        for cls in ("EMPTY", "NOT_PRESENT", "UNAVAILABLE_TO_DEMO_ACCOUNT", "NOT_INSPECTED"):
            ok, why = channel_capturability({"classification": cls})
            assert ok is False and cls in why
        for cls in ("AVAILABLE", "AVAILABLE_WITH_PRIVACY_RISK"):
            assert channel_capturability({"classification": cls})[0] is True

    def test_channel_journey_is_generated_not_stored(self):
        cfg = load_config(TRACKED, None, env={})
        lib = load_channel_library(CHANNELS)
        js = load_journey_library(JOURNEYS, cfg.policy)
        assert not any(j.raw.get("channel") for j in js)          # no static channel capture definitions
        j = build_channel_journey(lib.get("heating-gas"), lib, cfg.policy)
        assert j.id == "51-channel-heating-gas" == channel_journey_id(lib.get("heating-gas"), lib.walkthrough_template)
        assert j.raw["channel"] == "heating-gas" and j.production_label == "Heating & Gas overview"
        assert j.include_in_full_walkthrough is False and j.state_change == "none"
        assert "Heating & Gas" in j.nav_names
        m = build_channel_journey(lib.get("mentors-trainers"), lib, cfg.policy)
        assert m.expected_privacy == "high" and m.id == "55-channel-mentors-trainers"

    def test_list_channels_and_capture_refuse_before_inspection(self, tmp_path, capsys):
        common = ["--capture-root", str(tmp_path / "c"), "--profile-dir", str(tmp_path / "p")]
        assert cli.main(common + ["list", "--channels"]) == 0
        out = capsys.readouterr().out
        rows = [l for l in out.splitlines() if l.split(" ")[0] in
                ("heating-gas", "f-gas-heat-pump", "electrical-renewables", "homecare-club", "mentors-trainers")]
        assert len(rows) == 5 and all("NOT_INSPECTED" in r and " no " in r for r in rows)
        assert "Mentors & Trainers" in out
        assert not any("AVAILABLE" in r for r in rows)   # never claims availability before inspection
        rc = cli.main(common + ["--base-url", "https://hub.demo-fixture.internal", "capture", "channel:plumbing"])
        assert rc == 2 and "unknown channel" in capsys.readouterr().out


# ===========================================================================
# 9. CHANNEL dimension — browser-backed against the fixture hub
# ===========================================================================

@browser_required
class TestChannelsLive:
    def test_channel_inspection_classifies_only_from_evidence(self, hub, tmp_path):
        from tools.browser_capture.inspector import read_availability, run_inspection
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        lib = load_channel_library(CHANNELS)
        js = [parse_journey(_journey(), cfg.policy)]
        report = run_inspection(cfg, js, headless=True, channels=lib, log=lambda m: None)
        ch = {cid: r["classification"] for cid, r in report["channels"].items()}
        assert ch == {"heating-gas": CLASS_AVAILABLE, "f-gas-heat-pump": CLASS_EMPTY,
                      "electrical-renewables": CLASS_NOT_PRESENT, "homecare-club": CLASS_UNAVAILABLE,
                      "mentors-trainers": CLASS_PRIVACY}
        assert report["channels"]["heating-gas"]["item_count"] >= 3
        assert "mentor1@example.org" not in json.dumps(report)
        inv = report["content_inventory"]
        courses = {it["label"][:8]: it for it in inv["courses"]["items"]}
        by = {it["path"]: (it["channel"], it["evidence"]) for it in inv["courses"]["items"]}
        assert by["/courses/c1"] == ("heating-gas", "listed_on_channel_page")
        assert by["/courses/c3"] == ("f-gas-heat-pump", "label_names_channel")
        assert by["/courses/c4"] == ("electrical-renewables", "label_names_channel")   # label evidence even though the channel page is absent
        assert by["/courses/c5"] == (UNCLASSIFIED, None)
        assert inv["courses"]["channel_specific"] is True
        assert inv["events"]["classification"] == CLASS_NOT_PRESENT and inv["events"]["item_count"] == 0
        assert inv["resources"]["by_channel"].get("heating-gas") == 1          # Resource 1 listed on the channel page
        av = read_availability(cfg)
        assert av["channels"]["heating-gas"]["capturable"] is True
        assert av["channels"]["f-gas-heat-pump"]["capturable"] is False
        assert av["channels"]["electrical-renewables"]["classification"] == CLASS_NOT_PRESENT
        assert av["content_inventory"]["courses"]["by_channel"][UNCLASSIFIED] == 1
        md = next((cfg.capture_root / "inspections").glob("*.md")).read_text(encoding="utf-8")
        assert "Training channels" in md and "UNCLASSIFIED" in md
        assert hub.non_get == []

    def test_channel_capture_records_metadata_and_refuses_unobserved(self, hub, tmp_path, capsys):
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.inspector import run_inspection
        from tools.browser_capture.handoff import select_sources, write_handoff_record
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        lib = load_channel_library(CHANNELS)
        # before inspection: every channel walkthrough is BLOCKED (NOT_INSPECTED)
        pre = [build_channel_journey(lib.get("heating-gas"), lib, cfg.policy)]
        m0 = run_capture(cfg, pre, label="pre", headless=True, require_inspection=False, log=lambda m: None)
        assert m0.journey("51-channel-heating-gas")["status"] == "BLOCKED"
        assert "NOT_INSPECTED" in m0.journey("51-channel-heating-gas")["blocked_reason"]
        run_inspection(cfg, [parse_journey(_journey(), cfg.policy)], headless=True, channels=lib,
                       inventory=False, log=lambda m: None)
        js = [build_channel_journey(c, lib, cfg.policy) for c in lib.channels]
        m = run_capture(cfg, js, label="channels", headless=True, log=lambda m: None)
        st = {jid: m.journey(jid)["status"] for jid in m.data["order"]}
        assert st["51-channel-heating-gas"] == "CAPTURED"
        assert st["55-channel-mentors-trainers"] == "CAPTURED"       # privacy-risk: captured, masking required
        assert st["52-channel-f-gas-heat-pump"] == "BLOCKED"         # EMPTY
        assert st["53-channel-electrical-renewables"] == "BLOCKED"   # NOT_PRESENT
        assert st["54-channel-homecare-club"] == "BLOCKED"           # UNAVAILABLE
        for jid in ("52-channel-f-gas-heat-pump", "53-channel-electrical-renewables", "54-channel-homecare-club"):
            assert "channel" in m.journey(jid)["blocked_reason"]
            assert not list((m.run_dir / "videos").glob(jid + "*"))
        rec = m.journey("51-channel-heating-gas")
        assert rec["dimension"] == "channel"
        assert rec["channel"] == {"id": "heating-gas", "name": "Heating & Gas",
                                  "classification_at_capture": CLASS_AVAILABLE,
                                  "inspected_at": rec["channel"]["inspected_at"]}
        assert rec["video"]["probe"]["width"] == 1920 and rec["entry_path"] == "/channels/heating-gas"
        feat = m.journey("55-channel-mentors-trainers")
        assert feat["masking_required"] is True and feat["classification"] == CLASS_PRIVACY
        # feature journeys carry dimension=feature / channel=None
        mf = run_capture(cfg, [parse_journey(_journey(), cfg.policy)], label="feat", headless=True,
                         require_inspection=False, log=lambda m: None)
        assert mf.journey("06-courses")["dimension"] == "feature" and mf.journey("06-courses")["channel"] is None
        # handoff carries channel metadata
        sources = select_sources(cfg, m, ["51-channel-heating-gas"])
        assert sources[0]["channel"]["id"] == "heating-gas"
        path, record = write_handoff_record(cfg, run_dir=m.run_dir, title="Heating & Gas overview",
                                            kind="short_walkthrough", lesson_type="platform-update", sources=sources)
        assert record["sources"][0]["channel"]["name"] == "Heating & Gas"
        # owner-facing: list --channels shows observed states + capture
        common = ["--capture-root", str(cfg.capture_root), "--profile-dir", str(cfg.profile_dir),
                  "--base-url", hub.base_url, "--headless"]
        assert cli.main(common + ["list", "--channels"]) == 0
        out = capsys.readouterr().out
        assert "EMPTY" in out and "NOT_PRESENT" in out and "UNAVAILABLE_TO_DEMO_ACCOUNT" in out
        assert "AVAILABLE_WITH_PRIVACY_RISK" in out and m.run_id in out
        assert hub.non_get == []


# ===========================================================================
# 10. DOCTOR correction — placeholder URL rejection + clean Playwright lifecycle
# ===========================================================================

NOISE_MARKERS = ("Task was destroyed", "Future exception was never retrieved", "TargetClosedError")
SCRIPT = REPO_ROOT / "scripts" / "boiler_academy_capture.py"


def _placeholder_local(tmp_path: Path, url) -> Path:
    p = tmp_path / "local.yaml"
    p.write_text(yaml.safe_dump({"learning_hub": {"base_url": url}}), encoding="utf-8")
    return p


class TestDoctorCorrection:
    def test_shipped_example_placeholder_is_rejected_explicitly(self):
        from tools.browser_capture.config import EXAMPLE_LOCAL_CONFIG, placeholder_reason
        ex = yaml.safe_load(EXAMPLE_LOCAL_CONFIG.read_text(encoding="utf-8"))
        url = ex["learning_hub"]["base_url"]
        with pytest.raises(ConfigError) as exc:
            validate_base_url(url)
        msg = str(exc.value)
        assert "template placeholder" in msg
        assert "Set the real Learning Hub URL in:" in msg
        assert "config" in msg and "boiler-academy-learning-hub-capture.local.yaml" in msg
        assert placeholder_reason("replace-with-the-real-learning-hub-host") is not None
        assert placeholder_reason("hub.boileracademy-fixture.internal") is None
        assert placeholder_reason("127.0.0.1") is None and placeholder_reason("localhost") is None

    def test_null_and_empty_rejected_with_set_it_hint(self):
        for bad in (None, "", "   "):
            with pytest.raises(ConfigError) as exc:
                validate_base_url(bad)
            assert "Set the real Learning Hub URL in:" in str(exc.value)

    def test_valid_https_accepted_and_http_loopback_tolerated(self):
        assert validate_base_url("https://members.boiler-academy-fixture.internal/") == "https://members.boiler-academy-fixture.internal"
        assert validate_base_url("https://hub.co.uk") == "https://hub.co.uk"
        assert validate_base_url("http://127.0.0.1:8123/") == "http://127.0.0.1:8123"

    def test_load_config_keeps_invalid_url_reportable_but_unusable(self, tmp_path):
        local = _placeholder_local(tmp_path, "https://REPLACE-WITH-THE-REAL-LEARNING-HUB-HOST")
        cfg = load_config(TRACKED, local, env={})
        assert cfg.base_url_valid is False and cfg.base_host is None
        assert "template placeholder" in (cfg.base_url_error or "")
        with pytest.raises(ConfigError):
            cfg.require_base_url()
        with pytest.raises(ConfigError):
            cfg.resolve_path("/courses")
        assert "INVALID" in cfg.public_summary()["base_url"]
        # env override with a real-looking URL wins and is valid
        cfg2 = load_config(TRACKED, local, env={cfgmod.ENV_BASE_URL: "https://hub.demo-fixture.internal"})
        assert cfg2.base_url_valid and cfg2.base_host == "hub.demo-fixture.internal"

    def test_doctor_reports_missing_url_and_never_recommends_login(self, tmp_path, capsys):
        local = _placeholder_local(tmp_path, "https://REPLACE-WITH-THE-REAL-LEARNING-HUB-HOST")
        rc = cli.main(["--local-config", str(local), "--capture-root", str(tmp_path / "c"),
                       "--profile-dir", str(tmp_path / "p"), "doctor"])
        out = capsys.readouterr().out
        assert rc == 1
        assert "[MISSING] learning hub base_url" in out
        assert "template placeholder" in out
        assert "Set the real Learning Hub URL in:" in out and "boiler-academy-learning-hub-capture.local.yaml" in out
        assert "[OK ] learning hub base_url" not in out
        assert "login" not in out.split("Next:")[-1]           # no login recommendation
        assert "Next: set the real Learning Hub URL" in out
        # empty / null local value behaves the same
        for val in ("", None):
            local2 = _placeholder_local(tmp_path, val)
            rc = cli.main(["--local-config", str(local2), "--capture-root", str(tmp_path / "c"),
                           "--profile-dir", str(tmp_path / "p"), "doctor"])
            out = capsys.readouterr().out
            assert rc == 1 and "[MISSING] learning hub base_url" in out and "login" not in out.split("Next:")[-1]

    def test_doctor_with_valid_url_expects_missing_session_and_recommends_login(self, tmp_path, capsys):
        local = _placeholder_local(tmp_path, "https://members.boiler-academy-fixture.internal")
        rc = cli.main(["--local-config", str(local), "--capture-root", str(tmp_path / "c"),
                       "--profile-dir", str(tmp_path / "p"), "doctor"])
        out = capsys.readouterr().out
        assert "[OK ] learning hub base_url" in out and "members.boiler-academy-fixture.internal" in out
        assert "[MISSING] saved session" in out
        assert "Next: python scripts/boiler_academy_capture.py login" in out
        assert rc == 0, out            # missing session is expected before first login — not a defect

    def test_doctor_http_url_gets_https_note(self, tmp_path, capsys):
        local = _placeholder_local(tmp_path, "http://members.boiler-academy-fixture.internal")
        cli.main(["--local-config", str(local), "--capture-root", str(tmp_path / "c"),
                  "--profile-dir", str(tmp_path / "p"), "doctor"])
        out = capsys.readouterr().out
        assert "[OK ] learning hub base_url" in out and "https:// is recommended" in out


@browser_required
class TestDoctorLifecycle:
    def test_detect_chromium_is_clean_and_reports_version(self):
        from tools.browser_capture.driver import detect_chromium
        info = detect_chromium()
        assert info["ok"] is True and info["version"] and Path(info["executable"]).exists()

    def test_doctor_subprocess_exits_without_pending_task_or_targetclosed_noise(self, tmp_path):
        """The owner's exact symptom: run the real command in a fresh interpreter and read stderr."""
        local = _placeholder_local(tmp_path, "https://members.boiler-academy-fixture.internal")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--local-config", str(local), "--capture-root", str(tmp_path / "c"),
             "--profile-dir", str(tmp_path / "p"), "doctor"],
            capture_output=True, text=True, timeout=180, cwd=str(REPO_ROOT))
        for marker in NOISE_MARKERS:
            assert marker not in proc.stderr, proc.stderr
            assert marker not in proc.stdout
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "[OK ] chromium" in proc.stdout and "launches OK" in proc.stdout
        assert "[MISSING] saved session" in proc.stdout
        assert proc.stderr.strip() == "", proc.stderr

    def test_doctor_subprocess_with_placeholder_is_clean_and_exit_1(self, tmp_path):
        local = _placeholder_local(tmp_path, "https://REPLACE-WITH-THE-REAL-LEARNING-HUB-HOST")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--local-config", str(local), "--capture-root", str(tmp_path / "c"),
             "--profile-dir", str(tmp_path / "p"), "doctor"],
            capture_output=True, text=True, timeout=180, cwd=str(REPO_ROOT))
        assert proc.returncode == 1
        assert "[MISSING] learning hub base_url" in proc.stdout and "login" not in proc.stdout.split("Next:")[-1]
        assert "[OK ] chromium" in proc.stdout
        assert proc.stderr.strip() == "", proc.stderr

    def test_session_probe_subprocess_is_clean(self, hub, tmp_path):
        """The driver's own lifecycle (persistent context -> page -> close -> stop) in a fresh interpreter."""
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--base-url", hub.base_url, "--profile-dir", str(cfg.profile_dir),
             "--capture-root", str(cfg.capture_root), "--headless", "session", "--probe"],
            capture_output=True, text=True, timeout=180, cwd=str(REPO_ROOT))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "Live probe: OK" in proc.stdout
        for marker in NOISE_MARKERS:
            assert marker not in proc.stderr
        assert proc.stderr.strip() == "", proc.stderr


# ===========================================================================
# 11. LIVE-LOGIN LIFECYCLE — persistent context never passes through zero pages
# ===========================================================================

def _live_pages(ctx):
    return [p for p in ctx.pages if not p.is_closed()]


@browser_required
class TestPageLifecycle:
    def test_start_keeps_one_bootstrap_keepalive_page(self, hub, tmp_path):
        from tools.browser_capture.driver import BrowserDriver
        cfg = _cfg(tmp_path, hub.base_url)
        d = BrowserDriver(cfg, headless=True)
        d.start()
        try:
            assert d._keepalive is not None and not d._keepalive.is_closed()
            assert len(_live_pages(d.context)) >= 1        # never zero
            assert d.page is None                          # no working page yet
        finally:
            d.stop()
        assert d.context is None

    def test_first_new_page_succeeds_and_context_has_two_pages(self, hub, tmp_path):
        from tools.browser_capture.driver import BrowserDriver
        cfg = _cfg(tmp_path, hub.base_url)
        with BrowserDriver(cfg, headless=True) as d:
            page = d.new_page()                            # the failing call in the owner report
            assert page is not None and d.page is page
            assert d._keepalive is not None and not d._keepalive.is_closed()
            assert len(_live_pages(d.context)) == 2        # keepalive + working page
            r = d.goto("/dev-login")
            assert r.ok

    def test_context_never_created_with_zero_pages(self, hub, tmp_path, monkeypatch):
        """The core regression: spy on BrowserContext.new_page and prove every
        working-page creation happens while >=1 page (the keepalive) is open."""
        from playwright.sync_api import BrowserContext
        from tools.browser_capture.capture import run_capture
        from tools.browser_capture.inspector import run_inspection
        counts: list[int] = []
        orig = BrowserContext.new_page
        def spy(self, *a, **k):
            counts.append(len([p for p in self.pages if not p.is_closed()]))
            return orig(self, *a, **k)
        monkeypatch.setattr(BrowserContext, "new_page", spy)
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        js = [parse_journey(_journey(), cfg.policy),
              parse_journey(_journey("11-resources", 11, "Resources"), cfg.policy)]
        run_inspection(cfg, js, headless=True, channels=None, inventory=False, log=lambda m: None)
        m = run_capture(cfg, js, headless=True, require_inspection=False, log=lambda m: None)
        assert m.data["summary"]["captured"] == 2
        assert counts, "no context.new_page calls were observed"
        assert min(counts) >= 1, f"a page was created in a zero-page context: {counts}"

    def test_sequential_new_page_and_close_page_stay_usable(self, hub, tmp_path):
        from tools.browser_capture.driver import BrowserDriver
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        with BrowserDriver(cfg, headless=True) as d:
            for i in range(3):
                d.new_page()
                assert len(_live_pages(d.context)) >= 1
                r = d.goto("/")
                assert r.ok, f"iteration {i}: {r.detail}"
                d.close_page()
                # after closing the working page the keepalive keeps the context alive
                assert d._keepalive is not None and not d._keepalive.is_closed()
                assert len(_live_pages(d.context)) >= 1

    def test_double_new_page_without_close_closes_previous_after_replacement(self, hub, tmp_path):
        from tools.browser_capture.driver import BrowserDriver
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        with BrowserDriver(cfg, headless=True) as d:
            p1 = d.new_page()
            d.goto("/")
            p2 = d.new_page()                              # no close_page in between
            assert p2 is not p1
            assert p1.is_closed()                          # previous working page closed…
            assert not p2.is_closed()                      # …only after the replacement existed
            assert d._keepalive is not None and not d._keepalive.is_closed()
            assert len(_live_pages(d.context)) == 2        # keepalive + p2

    def test_login_flow_opens_first_page_and_reaches_dashboard(self, hub, tmp_path, capsys, monkeypatch):
        _login(cfg := _cfg(tmp_path, hub.base_url))        # seed the persistent session
        monkeypatch.setattr("builtins.input", lambda *a, **k: "")
        rc = cli.main(["--base-url", hub.base_url, "--profile-dir", str(cfg.profile_dir),
                       "--capture-root", str(cfg.capture_root), "--headless", "login"])
        out = capsys.readouterr().out
        assert rc == 0, out
        assert "Session marker written" in out
        assert "still looks like a login screen" not in out          # actually reached the dashboard
        assert "Failed to open a new tab" not in out and "Target.createTarget" not in out
        assert read_state(cfg) is not None

    def test_recorded_two_journey_capture_keeps_independent_videos_and_no_keepalive_leftover(self, hub, tmp_path):
        from tools.browser_capture.capture import run_capture
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        js = [parse_journey(_journey(), cfg.policy),
              parse_journey(_journey("11-resources", 11, "Resources"), cfg.policy)]
        m = run_capture(cfg, js, headless=True, require_inspection=False, log=lambda mm: None)
        assert m.data["summary"]["captured"] == 2
        vids = {jid: Path(m.journey(jid)["video"]["path"]) for jid in ("06-courses", "11-resources")}
        assert all(p.exists() and p.suffix == ".mp4" for p in vids.values())
        assert vids["06-courses"] != vids["11-resources"]
        assert m.journey("06-courses")["sha256"] != m.journey("11-resources")["sha256"]
        # the keepalive's blank recording must not linger
        raw = m.run_dir / "videos" / "raw"
        assert not raw.exists() or not list(raw.glob("*.webm"))
        assert hub.non_get == []

    def test_capture_subprocess_exits_clean(self, hub, tmp_path):
        """Whole capture in a fresh interpreter: no TargetClosedError / pending-task noise."""
        cfg = _cfg(tmp_path, hub.base_url)
        _login(cfg)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--base-url", hub.base_url, "--profile-dir", str(cfg.profile_dir),
             "--capture-root", str(cfg.capture_root), "--headless", "capture", "courses"],
            capture_output=True, text=True, timeout=240, cwd=str(REPO_ROOT))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "captured=1" in proc.stdout
        assert "Failed to open a new tab" not in (proc.stdout + proc.stderr)
        for marker in NOISE_MARKERS:
            assert marker not in proc.stderr, proc.stderr
        assert proc.stderr.strip() == "", proc.stderr

    def test_no_cookie_apis_and_no_secret_logging_after_lifecycle_change(self):
        src = "".join(f.read_text(encoding="utf-8") for f in (REPO_ROOT / "tools" / "browser_capture").glob("*.py"))
        for forbidden in (".cookies(", "add_cookies", "clear_cookies", "storage_state", "expires"):
            assert forbidden not in src, forbidden
        # keepalive/lifecycle code touches pages only — no cookie/token/credential APIs
        driver_src = (REPO_ROOT / "tools" / "browser_capture" / "driver.py").read_text(encoding="utf-8")
        assert "bring_to_front" in driver_src and "_keepalive" in driver_src
        low = driver_src.lower()
        for forbidden in ("cookie", "add_cookies", "clear_cookies", "storage_state",
                          "set_extra_http_headers", "authorization"):
            assert forbidden not in low, forbidden
        # "password" only ever appears as the read-only login-screen probe field, never a value
        assert "password" not in low.replace("password_fields", "").replace("password_manager", "")
