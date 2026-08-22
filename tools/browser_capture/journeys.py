"""Journey library — parsing, validation and selection.

A journey is a named, read-only walkthrough of one Learning Hub area. The
library is data (YAML) so the owner can refine entry points and selectors
after the first live inspection without touching code.

Journey schema (YAML):

    - id: "06-courses"              # stable id, also the video file stem
      number: 6
      name: "Courses"
      production_label: "Courses walkthrough"
      description: "..."
      area:
        nav_names: ["Courses", "Classroom"]     # link text to look for (case-insensitive)
        candidate_paths: ["/courses"]          # same-origin paths tried if no nav link
      privacy:
        expected: low | medium | high
        masking_hints: ["..."]                 # for downstream Hybrid production
      state_change: none | required | approved
      owner_approval: {approved_by, approved_at, reason}   # only with 'approved'
      include_in_full_walkthrough: true
      steps:
        - {action: open_area}
        - {action: settle}
        - {action: screenshot, name: "overview"}
        - {action: scroll, direction: down, pixels: 900}
        - {action: hover, target: {role: link, name: "Courses"}}
        - {action: click, target: {selector_any: ["main a[href*='course']"], nth: 0}, optional: true}
        - {action: key, key: "Escape"}
        - {action: back}
        - {action: wait, seconds: 1.0}
        - {action: note, text: "..."}            # appears in evidence only
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from tools.browser_capture.policy import validate_journey_actions

JOURNEY_ID_RE = re.compile(r"^[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")


class JourneyError(ValueError):
    """Invalid journey library or selection."""


@dataclass
class Journey:
    id: str
    number: int
    name: str
    production_label: str
    description: str
    area: dict[str, Any]
    privacy: dict[str, Any]
    state_change: str
    owner_approval: Optional[dict[str, Any]]
    include_in_full_walkthrough: bool
    steps: list[dict[str, Any]]
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def slug(self) -> str:
        return self.id.split("-", 1)[1] if "-" in self.id else self.id

    @property
    def nav_names(self) -> list[str]:
        return list(self.area.get("nav_names") or [])

    @property
    def candidate_paths(self) -> list[str]:
        return list(self.area.get("candidate_paths") or [])

    @property
    def expected_privacy(self) -> str:
        return str(self.privacy.get("expected") or "low")

    @property
    def masking_hints(self) -> list[str]:
        return list(self.privacy.get("masking_hints") or [])

    def to_summary(self) -> dict[str, Any]:
        return {
            "id": self.id, "number": self.number, "name": self.name,
            "production_label": self.production_label,
            "state_change": self.state_change,
            "expected_privacy": self.expected_privacy,
            "include_in_full_walkthrough": self.include_in_full_walkthrough,
            "steps": len(self.steps),
        }


def _require(d: dict[str, Any], key: str, ctx: str) -> Any:
    if key not in d or d[key] in (None, ""):
        raise JourneyError(f"{ctx}: missing required field {key!r}")
    return d[key]


def parse_journey(raw: dict[str, Any], policy: dict[str, Any]) -> Journey:
    if not isinstance(raw, dict):
        raise JourneyError("journey entry must be a mapping")
    jid = str(_require(raw, "id", "journey"))
    ctx = f"journey {jid!r}"
    if not JOURNEY_ID_RE.match(jid):
        raise JourneyError(f"{ctx}: id must look like '06-courses' (NN-kebab-case)")
    number = int(_require(raw, "number", ctx))
    name = str(_require(raw, "name", ctx))
    steps = raw.get("steps") or []
    if not isinstance(steps, list) or not steps:
        raise JourneyError(f"{ctx}: needs a non-empty 'steps' list")
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or "action" not in s:
            raise JourneyError(f"{ctx}: step {i} must be a mapping with an 'action'")
    state_change = str(raw.get("state_change") or "none")
    problems = validate_journey_actions(raw, policy, allow_state_change_flag=True)
    # the CLI flag is re-checked at run time; here we only enforce the structural rules
    if problems:
        raise JourneyError(f"{ctx}: " + "; ".join(problems))
    area = raw.get("area") or {}
    if not isinstance(area, dict):
        raise JourneyError(f"{ctx}: 'area' must be a mapping")
    for p in area.get("candidate_paths") or []:
        if str(p).startswith(("http://", "https://")):
            raise JourneyError(f"{ctx}: candidate_paths must be same-origin paths, not absolute URLs")
    privacy = raw.get("privacy") or {}
    if str(privacy.get("expected", "low")) not in ("low", "medium", "high"):
        raise JourneyError(f"{ctx}: privacy.expected must be low|medium|high")
    return Journey(
        id=jid, number=number, name=name,
        production_label=str(raw.get("production_label") or f"{name} walkthrough"),
        description=str(raw.get("description") or ""),
        area=area, privacy=privacy, state_change=state_change,
        owner_approval=raw.get("owner_approval"),
        include_in_full_walkthrough=bool(raw.get("include_in_full_walkthrough", True)),
        steps=steps, raw=raw,
    )


def load_journey_library(path: Path, policy: dict[str, Any]) -> list[Journey]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if isinstance(data, dict):
        entries = data.get("journeys")
    else:
        entries = data
    if not isinstance(entries, list) or not entries:
        raise JourneyError(f"{path}: expected a 'journeys' list")
    journeys = [parse_journey(e, policy) for e in entries]
    ids = [j.id for j in journeys]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise JourneyError(f"{path}: duplicate journey ids {dupes}")
    return sorted(journeys, key=lambda j: (j.number, j.id))


def select_journeys(journeys: list[Journey], selectors: list[str]) -> list[Journey]:
    """Resolve owner-friendly selectors: 'all', '06', '06-courses', 'courses'."""
    if not selectors:
        raise JourneyError("no journey selected")
    if any(s.lower() == "all" for s in selectors):
        return list(journeys)
    out: list[Journey] = []
    for sel in selectors:
        s = sel.strip().lower()
        match = [j for j in journeys if j.id == s or j.slug == s
                 or (s.isdigit() and j.number == int(s))
                 or j.name.lower() == s
                 or j.slug.replace("-", " ") == s.replace("_", " ")]
        if not match:
            known = ", ".join(j.id for j in journeys)
            raise JourneyError(f"unknown journey {sel!r}. Known: {known}")
        for j in match:
            if j not in out:
                out.append(j)
    return out
