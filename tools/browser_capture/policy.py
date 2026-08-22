"""Read-only / member-perspective policy.

Two enforcement points:

* **Static** — `validate_journey_actions` refuses journeys that use actions
  outside the allowed vocabulary, or state-changing actions without an explicit
  owner approval block (and the matching CLI flag at run time).
* **Runtime** — `ClickGuard.decide` inspects a click target's DOM facts
  (read-only) and refuses submit controls, typing targets, blocked keywords,
  off-origin links, mailto/tel/javascript hrefs and sign-out links.

The policy never edits the page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlsplit

# JS run with locator.evaluate — READS element facts only, never mutates.
ELEMENT_FACTS_JS = """
(el) => {
  const attr = (n) => (el.getAttribute && el.getAttribute(n)) || "";
  const form = el.closest ? el.closest("form") : null;
  const anchor = el.closest ? el.closest("a[href]") : null;
  const button = el.closest ? el.closest("button, input[type=button], input[type=submit], [role=button]") : null;
  const target = button || anchor || el;
  const tag = (target.tagName || "").toLowerCase();
  const type = (target.getAttribute && target.getAttribute("type") || "").toLowerCase();
  const text = (target.innerText || target.textContent || "").trim().slice(0, 200);
  return {
    tag: tag,
    type: type,
    role: (target.getAttribute && target.getAttribute("role") || "").toLowerCase(),
    text: text,
    aria_label: (target.getAttribute && target.getAttribute("aria-label") || "").slice(0, 200),
    title: (target.getAttribute && target.getAttribute("title") || "").slice(0, 200),
    href: anchor ? (anchor.getAttribute("href") || "") : "",
    resolved_href: anchor ? anchor.href : "",
    anchor_target: anchor ? (anchor.getAttribute("target") || "") : "",
    in_form: !!form,
    form_method: form ? ((form.getAttribute("method") || "get").toLowerCase()) : "",
    is_submit: (tag === "button" && (type === "" || type === "submit") && !!form) ||
               (tag === "input" && type === "submit") ||
               (tag === "input" && type === "image"),
    disabled: !!(target.disabled),
    checkbox_like: (tag === "input" && (type === "checkbox" || type === "radio")) ||
                   (target.getAttribute && (target.getAttribute("role") === "switch" ||
                    target.getAttribute("role") === "checkbox")),
    onclick_attr: !!(target.getAttribute && target.getAttribute("onclick")),
  };
}
"""


class PolicyViolation(RuntimeError):
    """A journey or step would break the read-only / member-perspective rules."""


@dataclass
class ClickDecision:
    allowed: bool
    reason: str
    facts: dict[str, Any] = field(default_factory=dict)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


class ClickGuard:
    """Decide whether a click target is safe under the read-only policy."""

    def __init__(self, policy: dict[str, Any], *, allowed_hosts: set[str],
                 allow_state_change: bool = False) -> None:
        self.keywords = [_norm(k) for k in policy.get("blocked_click_keywords", [])]
        self.blocked_tags = set(t.lower() for t in policy.get("blocked_click_tags", []))
        self.blocked_href_prefixes = tuple(policy.get("blocked_href_prefixes", []))
        self.allowed_hosts = set(h.lower() for h in allowed_hosts)
        self.allow_state_change = allow_state_change

    def _keyword_hit(self, *texts: str) -> Optional[str]:
        blob = " | ".join(_norm(t) for t in texts if t)
        if not blob:
            return None
        for kw in self.keywords:
            # word-boundary match so "post" doesn't hit "postcode" but does hit "Post comment"
            if re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", blob):
                return kw
        return None

    def _host_allowed(self, url: str) -> bool:
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            return False
        if not host:
            return True  # relative / fragment
        return any(host == a or host.endswith("." + a) for a in self.allowed_hosts)

    def decide(self, facts: dict[str, Any]) -> ClickDecision:
        tag = (facts.get("tag") or "").lower()
        href = facts.get("href") or ""
        if facts.get("disabled"):
            return ClickDecision(False, "element is disabled", facts)
        if tag in self.blocked_tags:
            return ClickDecision(False, f"typing/select target <{tag}> is never clicked", facts)
        if facts.get("checkbox_like"):
            return ClickDecision(False, "checkbox/radio/switch toggles state", facts)
        if facts.get("is_submit") and not self.allow_state_change:
            return ClickDecision(False, "submit control inside a form", facts)
        if facts.get("in_form") and (facts.get("form_method") or "get") != "get" \
                and tag in ("button",) and not self.allow_state_change:
            return ClickDecision(False, "button inside a non-GET form", facts)
        if href:
            low = href.strip().lower()
            for prefix in self.blocked_href_prefixes:
                if low.startswith(prefix):
                    return ClickDecision(False, f"href scheme {prefix!r} is blocked", facts)
            resolved = facts.get("resolved_href") or ""
            if resolved and not self._host_allowed(resolved):
                return ClickDecision(False, f"link leaves the Learning Hub origin ({resolved})", facts)
        hit = self._keyword_hit(facts.get("text", ""), facts.get("aria_label", ""),
                                facts.get("title", ""), href)
        if hit and not self.allow_state_change:
            return ClickDecision(False, f"blocked keyword {hit!r} on click target", facts)
        if facts.get("anchor_target") == "_blank":
            # allowed but the driver will close the new tab; note it
            return ClickDecision(True, "link opens a new tab (will be closed)", facts)
        return ClickDecision(True, "ok", facts)


def validate_journey_actions(journey: dict[str, Any], policy: dict[str, Any],
                             *, allow_state_change_flag: bool = False) -> list[str]:
    """Return a list of problems (empty = valid).

    Rules:
      * every step action must be in policy.allowed_actions OR in
        policy.state_changing_actions;
      * any state-changing action requires journey.state_change == "approved"
        with an owner_approval block (approved_by, approved_at, reason);
      * at run time the CLI must also pass --allow-state-change (the flag is
        checked here when allow_state_change_flag is supplied by the runner).
      * keys must be in policy.allowed_keys.
    """
    problems: list[str] = []
    allowed = set(policy.get("allowed_actions", []))
    changing = set(policy.get("state_changing_actions", []))
    allowed_keys = set(policy.get("allowed_keys", []))
    steps = journey.get("steps") or []
    uses_changing = False
    for i, step in enumerate(steps, 1):
        action = (step or {}).get("action")
        if action not in allowed and action not in changing:
            problems.append(f"step {i}: action {action!r} is not in the allowed vocabulary")
            continue
        if action in changing:
            uses_changing = True
        if action == "key":
            key = step.get("key")
            if key not in allowed_keys:
                problems.append(f"step {i}: key {key!r} not allowed (allowed: {sorted(allowed_keys)})")
        if action == "goto":
            target = step.get("path") or step.get("url")
            if not target:
                problems.append(f"step {i}: goto needs 'path'")
            elif str(target).startswith(("http://", "https://")):
                problems.append(f"step {i}: goto must use a same-origin 'path', not an absolute URL")
        if action in ("click", "hover", "focus") and not step.get("target"):
            problems.append(f"step {i}: {action} needs a 'target'")
    declared = journey.get("state_change", "none")
    if uses_changing:
        approval = journey.get("owner_approval") or {}
        if declared != "approved":
            problems.append("journey uses state-changing actions but state_change is not 'approved'")
        missing = [k for k in ("approved_by", "approved_at", "reason") if not approval.get(k)]
        if missing:
            problems.append(f"journey uses state-changing actions without owner_approval.{'/'.join(missing)}")
        if not allow_state_change_flag:
            problems.append("state-changing journey requires the CLI flag --allow-state-change")
    if declared not in ("none", "required", "approved"):
        problems.append(f"state_change must be none|required|approved, got {declared!r}")
    return problems
