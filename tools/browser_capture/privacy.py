"""Privacy heuristics and classification helpers.

Runs read-only page inspections after navigation and records *masked*
findings (counts, masked samples) — never raw PII. The live site is never
modified; masking is a downstream OpenMontage concern and the manifest tells
it which regions need it.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

CLASS_AVAILABLE = "AVAILABLE"
CLASS_PRIVACY = "AVAILABLE_WITH_PRIVACY_RISK"
CLASS_UNAVAILABLE = "UNAVAILABLE_TO_DEMO_ACCOUNT"
CLASS_EMPTY = "EMPTY"
CLASS_STATE = "REQUIRES_STATE_CHANGE"
CLASS_NOT_PRESENT = "NOT_PRESENT"
CLASSIFICATIONS = [CLASS_AVAILABLE, CLASS_PRIVACY, CLASS_UNAVAILABLE, CLASS_EMPTY,
                   CLASS_STATE, CLASS_NOT_PRESENT]

# READ-ONLY page scan. Returns counts + short text for heuristics.
PAGE_SCAN_JS = """
(args) => {
  const out = {};
  const body = document.body;
  const text = body ? (body.innerText || "") : "";
  out.title = document.title || "";
  out.url = location.href;
  out.text_length = text.length;
  out.text_sample = text.slice(0, args.text_limit);
  const main = document.querySelector("main, [role=main], #main, .main-content, #content, .content");
  out.main_text_length = main ? (main.innerText || "").length : -1;
  out.main_text_sample = main ? (main.innerText || "").slice(0, args.text_limit) : "";
  out.headings = Array.from(document.querySelectorAll("h1, h2")).map(h => (h.innerText || "").trim()).filter(Boolean).slice(0, 40);
  let avatars = 0;
  for (const sel of args.avatar_selectors) { try { avatars += document.querySelectorAll(sel).length; } catch (e) {} }
  out.avatar_count = avatars;
  let members = 0;
  for (const sel of args.member_list_selectors) { try { members += document.querySelectorAll(sel).length; } catch (e) {} }
  out.member_block_count = members;
  const emails = text.match(new RegExp(args.email_regex, "g")) || [];
  out.email_count = emails.length;
  out.email_samples = emails.slice(0, args.max_samples);
  out.password_fields = document.querySelectorAll("input[type=password]").length;
  out.forms = document.querySelectorAll("form").length;
  out.nav_links = [];
  const seen = new Set();
  for (const sel of args.nav_selectors) {
    let nodes = [];
    try { nodes = Array.from(document.querySelectorAll(sel)); } catch (e) { continue; }
    for (const a of nodes) {
      const href = a.href || "";
      const label = ((a.innerText || a.textContent || a.getAttribute("aria-label") || "").trim()).replace(/\\s+/g, " ").slice(0, 80);
      if (!href || seen.has(href + "|" + label)) continue;
      seen.add(href + "|" + label);
      out.nav_links.push({href: href, label: label});
      if (out.nav_links.length >= 200) break;
    }
  }
  return out;
}
"""


def mask_email(addr: str) -> str:
    """demo.user@example.co.uk -> d***@e***.co.uk (never store the raw address)."""
    if "@" not in addr:
        return "***"
    local, _, domain = addr.partition("@")
    dom_parts = domain.split(".")
    first = dom_parts[0] if dom_parts else ""
    tld = ".".join(dom_parts[1:]) if len(dom_parts) > 1 else ""
    return f"{local[:1]}***@{first[:1]}***" + (f".{tld}" if tld else "")


@dataclass
class PrivacyFindings:
    email_count: int = 0
    email_samples_masked: list[str] = field(default_factory=list)
    avatar_count: int = 0
    member_block_count: int = 0
    sensitive_markers: list[str] = field(default_factory=list)
    password_fields: int = 0
    risk_level: str = "low"          # low | medium | high
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyse_scan(scan: dict[str, Any], privacy_cfg: dict[str, Any]) -> PrivacyFindings:
    """Turn a PAGE_SCAN_JS result into masked findings + a risk level."""
    f = PrivacyFindings()
    f.email_count = int(scan.get("email_count") or 0)
    samples = scan.get("email_samples") or []
    if privacy_cfg.get("mask_samples", True):
        f.email_samples_masked = [mask_email(s) for s in samples[: int(privacy_cfg.get("max_samples", 3))]]
    else:
        f.email_samples_masked = list(samples[: int(privacy_cfg.get("max_samples", 3))])
    f.avatar_count = int(scan.get("avatar_count") or 0)
    f.member_block_count = int(scan.get("member_block_count") or 0)
    f.password_fields = int(scan.get("password_fields") or 0)
    text = (scan.get("text_sample") or "").lower()
    for marker in privacy_cfg.get("sensitive_text_markers", []):
        if marker.lower() in text:
            f.sensitive_markers.append(marker)

    score = 0
    if f.email_count:
        score += 2
        f.notes.append(f"{f.email_count} e-mail address(es) visible")
    if f.avatar_count >= 3:
        score += 1
        f.notes.append(f"{f.avatar_count} avatar images")
    if f.member_block_count >= 3:
        score += 1
        f.notes.append("member/leaderboard blocks present")
    if f.sensitive_markers:
        score += 2
        f.notes.append("sensitive text markers: " + ", ".join(f.sensitive_markers))
    f.risk_level = "high" if score >= 3 else ("medium" if score >= 1 else "low")
    return f


def merge_findings(items: list[PrivacyFindings]) -> PrivacyFindings:
    out = PrivacyFindings()
    order = {"low": 0, "medium": 1, "high": 2}
    for it in items:
        out.email_count += it.email_count
        for s in it.email_samples_masked:
            if s not in out.email_samples_masked and len(out.email_samples_masked) < 5:
                out.email_samples_masked.append(s)
        out.avatar_count = max(out.avatar_count, it.avatar_count)
        out.member_block_count = max(out.member_block_count, it.member_block_count)
        for m in it.sensitive_markers:
            if m not in out.sensitive_markers:
                out.sensitive_markers.append(m)
        out.password_fields = max(out.password_fields, it.password_fields)
        if order[it.risk_level] > order[out.risk_level]:
            out.risk_level = it.risk_level
        for n in it.notes:
            if n not in out.notes:
                out.notes.append(n)
    return out


def classify(*, reachable: bool, redirected_to_login: bool, locked: bool, http_status: Optional[int],
             nav_present: bool, empty: bool, declared_state_change: str,
             findings: Optional[PrivacyFindings], expected_privacy: str = "low") -> tuple[str, list[str]]:
    """Map observed facts to one classification + reasons. Observed facts only."""
    reasons: list[str] = []
    if declared_state_change == "required":
        reasons.append("journey declares that a meaningful walkthrough needs a state change "
                       "(not automated without owner approval)")
        return CLASS_STATE, reasons
    if not reachable:
        if not nav_present and http_status in (404, None):
            reasons.append("no navigation link found and the candidate path did not resolve")
            return CLASS_NOT_PRESENT, reasons
        reasons.append(f"area not reachable (status={http_status}, redirected_to_login={redirected_to_login})")
        return CLASS_UNAVAILABLE, reasons
    if redirected_to_login:
        reasons.append("redirected to the login screen")
        return CLASS_UNAVAILABLE, reasons
    if locked or (http_status is not None and http_status in (401, 403)):
        reasons.append("locked/forbidden for this account" + (f" (HTTP {http_status})" if http_status else ""))
        return CLASS_UNAVAILABLE, reasons
    if http_status == 404 and not nav_present:
        reasons.append("HTTP 404 and no navigation link")
        return CLASS_NOT_PRESENT, reasons
    if empty:
        reasons.append("reachable but shows no content")
        return CLASS_EMPTY, reasons
    risk = findings.risk_level if findings else "low"
    if risk in ("medium", "high") or expected_privacy == "high":
        if findings and findings.notes:
            reasons.extend(findings.notes)
        if expected_privacy == "high":
            reasons.append("journey library expects real member/personal data here")
        return CLASS_PRIVACY, reasons
    reasons.append("reachable from the demo member account with normal content")
    return CLASS_AVAILABLE, reasons
