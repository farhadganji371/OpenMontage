"""Playwright driver — clean Chromium window, persistent profile, guarded actions.

Everything the journeys do goes through this class so the read-only policy,
the same-origin rule, popup/dialog handling and pacing live in one place.
Playwright is imported lazily so the rest of the package (tests, list,
handoff) works without a browser installed.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from tools.browser_capture.config import CaptureConfig
from tools.browser_capture.policy import ELEMENT_FACTS_JS, ClickGuard, PolicyViolation
from tools.browser_capture.privacy import PAGE_SCAN_JS, PrivacyFindings, analyse_scan
from tools.browser_capture.session import ensure_profile_dir, looks_like_login_url


class DriverError(RuntimeError):
    pass


class SessionExpired(DriverError):
    """The saved profile is no longer authenticated — owner must log in again."""


class NavigationFailed(DriverError):
    pass


@dataclass
class StepResult:
    action: str
    ok: bool
    detail: str = ""
    url: str = ""
    elapsed_seconds: float = 0.0
    blocked: bool = False
    screenshot: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = {"action": self.action, "ok": self.ok, "detail": self.detail, "url": self.url,
             "elapsed_seconds": round(self.elapsed_seconds, 3), "blocked": self.blocked}
        if self.screenshot:
            d["screenshot"] = self.screenshot
        if self.extra:
            d.update(self.extra)
        return d


def detect_chromium() -> dict[str, Any]:
    """Prove Chromium is installed AND launches, with a clean Playwright lifecycle.

    Order: start Playwright -> launch headless Chromium -> read version/executable
    -> close the browser -> stop Playwright. Launching is a full driver
    round-trip, so Playwright's internal connection ``init()`` task has
    completed before ``stop()``. Stopping straight after ``start()`` without a
    round-trip (e.g. reading only ``executable_path``) leaves that task
    pending: Playwright cancels it and sets ``TargetClosedError`` on its
    un-awaited future, and asyncio then prints "Task was destroyed but it is
    pending!" / "Future exception was never retrieved" at loop close. This
    helper never does that.
    """
    info: dict[str, Any] = {"ok": False, "executable": None, "version": None, "error": None}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        info["error"] = f"playwright not installed: {exc}"
        return info
    pw = sync_playwright().start()
    browser = None
    try:
        info["executable"] = pw.chromium.executable_path
        browser = pw.chromium.launch(headless=True)
        info["version"] = browser.version
        info["ok"] = True
    except Exception as exc:
        info["error"] = f"{exc.__class__.__name__}: {str(exc)[:160]}"
    finally:
        try:
            if browser is not None:
                browser.close()
        finally:
            pw.stop()
    return info


def playwright_versions() -> dict[str, str]:
    try:
        from importlib.metadata import version
        pw = version("playwright")
    except Exception:  # pragma: no cover
        pw = "unknown"
    return {"playwright": pw}


class BrowserDriver:
    """One persistent Chromium context; one page per journey."""

    def __init__(self, cfg: CaptureConfig, *, headless: Optional[bool] = None,
                 record_video_dir: Optional[Path] = None, allow_state_change: bool = False,
                 log: Optional[Callable[[str], None]] = None) -> None:
        self.cfg = cfg
        self.headless = cfg.browser.get("headless", False) if headless is None else headless
        self.record_video_dir = record_video_dir
        self.allow_state_change = allow_state_change
        self.log = log or (lambda msg: None)
        self.guard = ClickGuard(cfg.policy, allowed_hosts=cfg.allowed_hosts,
                                allow_state_change=allow_state_change)
        self._pw = None
        self.context = None
        self.page = None
        self.browser_version = ""
        self.non_get_requests: list[dict[str, Any]] = []
        self.console_errors: int = 0
        self.closed_popups: int = 0
        self.dismissed_dialogs: int = 0
        self._page_created_at: float = 0.0
        self._last_nav_ready: float = 0.0
        self._creating_page: bool = False
        # A persistent context must never be driven through ZERO pages, or the
        # next Target.createTarget can fail ("Failed to open a new tab") on
        # Windows/Chromium 151. The bootstrap page is kept alive for the whole
        # session; working pages are created alongside it.
        self._keepalive = None
        self._keepalive_video_path: Optional[Path] = None

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> "BrowserDriver":
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - exercised by doctor
            raise DriverError("Playwright is not installed. Run: .venv/Scripts/python -m pip install playwright "
                              "&& .venv/Scripts/python -m playwright install chromium") from exc
        self.cfg.apply_browsers_path_env()
        profile = ensure_profile_dir(self.cfg)
        b = self.cfg.browser
        self._pw = sync_playwright().start()
        kwargs: dict[str, Any] = dict(
            user_data_dir=str(profile),
            headless=self.headless,
            viewport=dict(b.get("viewport") or {"width": 1920, "height": 1080}),
            device_scale_factor=b.get("device_scale_factor", 1),
            locale=b.get("locale") or None,
            timezone_id=b.get("timezone") or None,
            accept_downloads=bool(b.get("accept_downloads", False)),
            args=list(b.get("chromium_args") or []),
            ignore_default_args=list(b.get("ignore_default_args") or []),
        )
        if b.get("color_scheme"):
            kwargs["color_scheme"] = b["color_scheme"]
        if self.record_video_dir is not None:
            self.record_video_dir.mkdir(parents=True, exist_ok=True)
            rec = self.cfg.recording
            kwargs["record_video_dir"] = str(self.record_video_dir)
            kwargs["record_video_size"] = {"width": int(rec.get("width", 1920)),
                                           "height": int(rec.get("height", 1080))}
        try:
            self.context = self._pw.chromium.launch_persistent_context(**kwargs)
        except Exception as exc:
            self._pw.stop()
            self._pw = None
            raise DriverError(f"could not launch Chromium with profile {profile}: {exc}") from exc
        self.browser_version = getattr(self.context.browser, "version", "") if self.context.browser else ""
        self.context.set_default_navigation_timeout(float(b.get("navigation_timeout_seconds", 30)) * 1000)
        self.context.set_default_timeout(float(b.get("action_timeout_seconds", 10)) * 1000)
        # Keep the bootstrap page alive as a "keepalive" for the whole session
        # so the context always has >=1 page. Working pages (login / inspect /
        # each journey) are created alongside it; it is closed only by
        # context.close() in stop(). This is the fix for the owner's
        # "Target.createTarget: Failed to open a new tab" at first login.
        alive = [p for p in self.context.pages if not p.is_closed()]
        if alive:
            self._keepalive = alive[0]
            extras = alive[1:]
        else:  # pragma: no cover - a persistent context always opens one page
            self._creating_page = True
            try:
                self._keepalive = self.context.new_page()
            finally:
                self._creating_page = False
            extras = []
        try:
            self._keepalive.goto("about:blank")
        except Exception:
            pass
        if self.record_video_dir is not None:
            try:
                self._keepalive_video_path = Path(self._keepalive.video.path())
            except Exception:
                self._keepalive_video_path = None
        # any extra bootstrap pages (rare) may be closed now — the keepalive
        # remains, so the context never reaches zero pages
        for p in extras:
            try:
                p.close()
            except Exception:
                pass
        if self.cfg.policy.get("close_unexpected_pages", True):
            self.context.on("page", self._on_new_page)
        self._last_nav_ready = 0.0
        return self

    def _on_new_page(self, page) -> None:
        # a popup/new tab opened by the platform while a journey page is active
        if self._creating_page or self.page is None or page is self.page or page is self._keepalive:
            return
        self.closed_popups += 1
        try:
            page.close()
        except Exception:
            pass

    def new_page(self):
        """Fresh page (its own video when recording).

        The replacement page is created BEFORE the previous working page is
        closed, and the keepalive page is never closed here, so the persistent
        context never passes through zero pages — the create-then-close order
        is what fixes "Target.createTarget: Failed to open a new tab".
        """
        previous = self.page
        self._creating_page = True
        try:
            page = self.context.new_page()          # keepalive (+previous) still open
        finally:
            self._creating_page = False
        self.page = page
        self._page_created_at = time.monotonic()
        self._last_nav_ready = 0.0
        self.non_get_requests = []
        self.console_errors = 0
        if self.cfg.policy.get("dismiss_dialogs", True):
            page.on("dialog", self._on_dialog)
        if self.cfg.policy.get("log_non_get_requests", True):
            page.on("request", self._on_request)
        page.on("console", self._on_console)
        try:
            page.bring_to_front()
        except Exception:
            pass
        # only NOW that the replacement exists do we close the previous working
        # page (never the keepalive)
        if previous is not None and previous is not self._keepalive:
            try:
                if not previous.is_closed():
                    previous.close()
            except Exception:
                pass
        return page

    def _on_dialog(self, dialog) -> None:
        self.dismissed_dialogs += 1
        try:
            dialog.dismiss()
        except Exception:
            pass

    def _on_request(self, request) -> None:
        try:
            if request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
                if len(self.non_get_requests) < 200:
                    self.non_get_requests.append({"method": request.method,
                                                  "path": urlsplit(request.url).path[:160]})
        except Exception:
            pass

    def _on_console(self, msg) -> None:
        try:
            if msg.type == "error":
                self.console_errors += 1
        except Exception:
            pass

    def close_page(self, save_as: Optional[Path] = None) -> Optional[Path]:
        """Close the current working page; return its raw video path (if recording).

        With ``save_as`` the recording is written to that path — Playwright's
        ``save_as`` waits until the page is closed and the file fully saved —
        and the auto-named original is deleted. The keepalive page is never
        closed here, so the context keeps >=1 page for the next new_page().
        """
        if self.page is None or self.page is self._keepalive:
            return None
        video_path: Optional[Path] = None
        try:
            vid = self.page.video if self.record_video_dir is not None else None
            self.page.close()
            if vid is not None:
                if save_as is not None:
                    save_as.parent.mkdir(parents=True, exist_ok=True)
                    vid.save_as(str(save_as))
                    try:
                        vid.delete()
                    except Exception:
                        pass
                    video_path = save_as
                else:
                    video_path = Path(vid.path())
        except Exception as exc:
            self.log(f"warning: closing page: {exc}")
        self.page = None
        return video_path

    def stop(self) -> None:
        try:
            if self.page is not None:
                self.close_page()
        finally:
            try:
                if self.context is not None:
                    self.context.close()   # closes the keepalive too; finalises videos
            finally:
                self.context = None
                self._keepalive = None
                if self._pw is not None:
                    self._pw.stop()
                    self._pw = None
        # the keepalive's own blank recording is never a journey capture — drop it
        if self._keepalive_video_path is not None:
            try:
                if self._keepalive_video_path.exists():
                    self._keepalive_video_path.unlink()
            except OSError:
                pass
            self._keepalive_video_path = None

    def __enter__(self) -> "BrowserDriver":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    # ------------------------------------------------------------------ helpers
    @property
    def seconds_since_page_created(self) -> float:
        return time.monotonic() - self._page_created_at if self._page_created_at else 0.0

    @property
    def first_nav_ready_seconds(self) -> float:
        """Seconds from page creation to the first completed navigation (pre-pause)."""
        if not self._page_created_at or not self._last_nav_ready:
            return 0.0
        return max(0.0, self._last_nav_ready - self._page_created_at)

    def _mark_nav_ready(self) -> None:
        if not self._last_nav_ready:
            self._last_nav_ready = time.monotonic()

    def current_url(self) -> str:
        return self.page.url if self.page else ""

    def pause(self, seconds: float) -> None:
        if seconds and seconds > 0:
            time.sleep(min(float(seconds), 30.0))

    def settle(self, *, network_idle: bool = True) -> None:
        p = self.cfg.pauses
        if network_idle:
            try:
                self.page.wait_for_load_state("networkidle",
                                              timeout=float(p.get("network_idle_timeout", 8.0)) * 1000)
            except Exception:
                pass  # busy apps never go idle; the pause below still applies
        self.pause(p.get("after_navigation", 2.0))

    def scan_page(self) -> dict[str, Any]:
        pv = self.cfg.privacy
        ins = self.cfg.inspection
        args = {
            "text_limit": 4000,
            "avatar_selectors": pv.get("avatar_selectors", []),
            "member_list_selectors": pv.get("member_list_selectors", []),
            "email_regex": pv.get("email_regex"),
            "max_samples": int(pv.get("max_samples", 3)),
            "nav_selectors": ins.get("nav_selectors", []),
        }
        try:
            return self.page.evaluate(PAGE_SCAN_JS, args)
        except Exception as exc:
            return {"error": str(exc), "title": "", "url": self.current_url(), "nav_links": [],
                    "headings": [], "text_length": 0, "main_text_length": -1, "email_count": 0,
                    "email_samples": [], "avatar_count": 0, "member_block_count": 0,
                    "password_fields": 0, "forms": 0, "text_sample": "", "main_text_sample": ""}

    def privacy_findings(self, scan: Optional[dict[str, Any]] = None) -> PrivacyFindings:
        return analyse_scan(scan or self.scan_page(), self.cfg.privacy)

    def is_login_screen(self, scan: Optional[dict[str, Any]] = None) -> bool:
        url = self.current_url()
        if looks_like_login_url(url, self.cfg):
            return True
        scan = scan or self.scan_page()
        if int(scan.get("password_fields") or 0) > 0:
            return True
        sel = self.cfg.logged_in_selector
        if sel:
            try:
                return self.page.locator(sel).count() == 0
            except Exception:
                return False
        return False

    def looks_locked(self, scan: Optional[dict[str, Any]] = None) -> bool:
        scan = scan or self.scan_page()
        text = (scan.get("text_sample") or "").lower()
        return any(m in text for m in self.cfg.locked_text_markers)

    # ------------------------------------------------------------------ actions
    def goto(self, path_or_url: str, *, wait_until: str = "load") -> StepResult:
        url = self.cfg.resolve_path(path_or_url)
        if not self.cfg.url_allowed(url):
            return StepResult("goto", False, f"refused: {url} is not on the Learning Hub origin",
                              self.current_url(), blocked=True)
        t0 = time.monotonic()
        try:
            resp = self.page.goto(url, wait_until=wait_until)
        except Exception as exc:
            return StepResult("goto", False, f"navigation failed: {exc.__class__.__name__}: {str(exc)[:200]}",
                              self.current_url(), time.monotonic() - t0)
        status = resp.status if resp is not None else None
        self._mark_nav_ready()
        self.settle()
        return StepResult("goto", True, f"HTTP {status}" if status is not None else "navigated",
                          self.current_url(), time.monotonic() - t0, extra={"http_status": status})

    def back(self) -> StepResult:
        t0 = time.monotonic()
        try:
            self.page.go_back(wait_until="load")
        except Exception as exc:
            return StepResult("back", False, f"back failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        self.settle()
        return StepResult("back", True, "ok", self.current_url(), time.monotonic() - t0)

    def scroll(self, *, direction: str = "down", pixels: int = 800) -> StepResult:
        p = self.cfg.pauses
        step = int(p.get("scroll_step_pixels", 240))
        interval = float(p.get("scroll_step_interval", 0.12))
        t0 = time.monotonic()
        try:
            if direction == "top":
                self.page.keyboard.press("Home")
            else:
                sign = -1 if direction == "up" else 1
                remaining = int(pixels)
                # move the (invisible) mouse into the viewport centre first
                vp = self.page.viewport_size or {"width": 1920, "height": 1080}
                self.page.mouse.move(vp["width"] // 2, vp["height"] // 2)
                while remaining > 0:
                    delta = min(step, remaining)
                    self.page.mouse.wheel(0, sign * delta)
                    remaining -= delta
                    time.sleep(interval)
        except Exception as exc:
            return StepResult("scroll", False, f"scroll failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        self.pause(p.get("after_scroll", 0.8))
        return StepResult("scroll", True, f"{direction} {pixels}px", self.current_url(), time.monotonic() - t0)

    def _locate(self, target: dict[str, Any]):
        """Resolve a target spec to a Playwright locator (first visible match)."""
        page = self.page
        scope = page
        within = target.get("within")
        if within:
            scope = page.locator(within).first
        nth = int(target.get("nth", 0))
        candidates = []
        if target.get("selector_any"):
            for sel in target["selector_any"]:
                candidates.append(scope.locator(sel))
        if target.get("selector"):
            candidates.append(scope.locator(target["selector"]))
        if target.get("role"):
            name = target.get("name")
            name_arg: Any = None
            if name:
                name_arg = re.compile(str(name), re.I) if not target.get("exact") else str(name)
            candidates.append(scope.get_by_role(target["role"], name=name_arg) if name_arg is not None
                              else scope.get_by_role(target["role"]))
        if target.get("text"):
            candidates.append(scope.get_by_text(re.compile(str(target["text"]), re.I)))
        if not candidates:
            raise PolicyViolation(f"target {target!r} has no selector/role/text")
        for loc in candidates:
            try:
                count = loc.count()
            except Exception:
                continue
            if count > nth:
                cand = loc.nth(nth)
                try:
                    if cand.is_visible():
                        return cand
                except Exception:
                    continue
        return None

    def hover(self, target: dict[str, Any]) -> StepResult:
        t0 = time.monotonic()
        loc = self._locate(target)
        if loc is None:
            return StepResult("hover", False, f"target not found: {target}", self.current_url(),
                              time.monotonic() - t0)
        try:
            loc.scroll_into_view_if_needed()
            loc.hover()
        except Exception as exc:
            return StepResult("hover", False, f"hover failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        self.pause(self.cfg.pauses.get("after_hover", 0.9))
        return StepResult("hover", True, "ok", self.current_url(), time.monotonic() - t0)

    def focus(self, target: dict[str, Any]) -> StepResult:
        t0 = time.monotonic()
        loc = self._locate(target)
        if loc is None:
            return StepResult("focus", False, f"target not found: {target}", self.current_url(),
                              time.monotonic() - t0)
        try:
            loc.focus()
        except Exception as exc:
            return StepResult("focus", False, f"focus failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        self.pause(self.cfg.pauses.get("after_hover", 0.9))
        return StepResult("focus", True, "ok", self.current_url(), time.monotonic() - t0)

    def click(self, target: dict[str, Any]) -> StepResult:
        """Guarded click: DOM facts are read first; refused targets are never clicked."""
        t0 = time.monotonic()
        loc = self._locate(target)
        if loc is None:
            return StepResult("click", False, f"target not found: {target}", self.current_url(),
                              time.monotonic() - t0)
        try:
            facts = loc.evaluate(ELEMENT_FACTS_JS)
        except Exception as exc:
            return StepResult("click", False, f"could not inspect target: {str(exc)[:200]}",
                              self.current_url(), time.monotonic() - t0)
        decision = self.guard.decide(facts)
        if not decision.allowed:
            self.log(f"  click refused: {decision.reason}")
            return StepResult("click", False, f"refused by read-only policy: {decision.reason}",
                              self.current_url(), time.monotonic() - t0, blocked=True,
                              extra={"target_facts": {k: facts.get(k) for k in
                                                      ("tag", "type", "text", "href", "is_submit")}})
        before = self.current_url()
        try:
            loc.scroll_into_view_if_needed()
            loc.hover()
            self.pause(0.3)
            loc.click()
        except Exception as exc:
            return StepResult("click", False, f"click failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        self.pause(self.cfg.pauses.get("after_click", 1.5))
        try:
            self.page.wait_for_load_state("load", timeout=5000)
        except Exception:
            pass
        after = self.current_url()
        self._mark_nav_ready()
        if not self.cfg.url_allowed(after):
            # should not happen (guard checks hrefs) — go back to the hub
            self.log(f"  left origin to {after}; navigating back")
            try:
                self.page.go_back()
            except Exception:
                pass
            return StepResult("click", False, f"click left the Learning Hub origin ({after})", self.current_url(),
                              time.monotonic() - t0, blocked=True)
        if after != before:
            self.settle()
        return StepResult("click", True, f"ok ({'navigated' if after != before else 'in-page'})", after,
                          time.monotonic() - t0,
                          extra={"target_text": (facts.get("text") or "")[:80]})

    def key(self, key: str) -> StepResult:
        allowed = set(self.cfg.policy.get("allowed_keys", []))
        if key not in allowed:
            return StepResult("key", False, f"key {key!r} not allowed", self.current_url(), blocked=True)
        t0 = time.monotonic()
        try:
            self.page.keyboard.press(key)
        except Exception as exc:
            return StepResult("key", False, f"key failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        self.pause(self.cfg.pauses.get("after_hover", 0.9))
        return StepResult("key", True, key, self.current_url(), time.monotonic() - t0)

    def screenshot(self, path: Path) -> StepResult:
        t0 = time.monotonic()
        self.pause(self.cfg.pauses.get("before_screenshot", 0.4))
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.page.screenshot(path=str(path), full_page=False)
        except Exception as exc:
            return StepResult("screenshot", False, f"screenshot failed: {str(exc)[:200]}", self.current_url(),
                              time.monotonic() - t0)
        return StepResult("screenshot", True, path.name, self.current_url(), time.monotonic() - t0,
                          screenshot=str(path))

    # ------------------------------------------------------------------ area resolution
    def find_nav_link(self, names: list[str]) -> Optional[dict[str, str]]:
        """Find a same-origin navigation link whose label matches one of the names."""
        scan = self.scan_page()
        links = scan.get("nav_links") or []
        for name in names:
            pat = re.compile(r"^\s*" + re.escape(name) + r"\s*$", re.I)
            loose = re.compile(re.escape(name), re.I)
            for strict in (True, False):
                for link in links:
                    label = link.get("label") or ""
                    href = link.get("href") or ""
                    if not self.cfg.url_allowed(href):
                        continue
                    if (pat.match(label) if strict else loose.search(label)):
                        return {"label": label, "href": href, "matched": name}
        return None

    def open_area(self, *, nav_names: list[str], candidate_paths: list[str],
                  preferred: Optional[dict[str, Any]] = None) -> StepResult:
        """Resolve an area from (1) a previously resolved entry, (2) nav link, (3) candidate path."""
        t0 = time.monotonic()
        tried: list[str] = []
        if preferred and preferred.get("kind") == "path" and preferred.get("value"):
            r = self.goto(preferred["value"])
            if r.ok and not self.is_login_screen() and (r.extra.get("http_status") or 200) < 400:
                r.extra.update({"resolved": {"kind": "path", "value": preferred["value"], "via": "availability"}})
                return r
            tried.append(f"preferred path {preferred['value']}")
        # make sure we're on a hub page with navigation
        if not self.current_url() or self.current_url() == "about:blank" or \
                not self.cfg.url_allowed(self.current_url()):
            home = self.goto("/")
            if not home.ok:
                return StepResult("open_area", False, f"could not open the Learning Hub home: {home.detail}",
                                  self.current_url(), time.monotonic() - t0)
        link = self.find_nav_link(nav_names) if nav_names else None
        if link:
            r = self.click({"selector_any": [f"a[href='{link['href']}']",
                                             f"a[href='{urlsplit(link['href']).path}']"],
                            "role": "link", "name": "^" + re.escape(link["label"]) + "$"})
            if r.ok:
                r.extra.update({"resolved": {"kind": "nav", "value": urlsplit(self.current_url()).path,
                                             "label": link["label"], "via": "nav_link"}})
                r.action = "open_area"
                return r
            tried.append(f"nav link {link['label']!r} ({r.detail})")
        for path in candidate_paths:
            r = self.goto(path)
            status = r.extra.get("http_status")
            if r.ok and (status is None or status < 400) and not self.is_login_screen():
                r.extra.update({"resolved": {"kind": "path", "value": path, "via": "candidate_path"}})
                r.action = "open_area"
                return r
            tried.append(f"path {path} ({r.detail})")
        return StepResult("open_area", False, "area not found: " + ("; ".join(tried) or "no nav names/paths"),
                          self.current_url(), time.monotonic() - t0, extra={"nav_present": bool(link)})
