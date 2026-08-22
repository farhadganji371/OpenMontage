"""Training-channel dimension (content families) — separate from feature journeys.

A *feature journey* answers "how does Courses work?"; a *channel* answers
"what does the Heating & Gas family contain?". Both share one capture engine.
This module only adds: channel library parsing, the status vocabulary
(NOT_INSPECTED plus the observed states), explicit-evidence content
assignment (else UNCLASSIFIED), run-time generation of a channel walkthrough
journey, and the capturability rule (observed AVAILABLE / PRIVACY_RISK only).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from tools.browser_capture.journeys import Journey, parse_journey
from tools.browser_capture.privacy import CLASS_AVAILABLE, CLASS_PRIVACY, CLASSIFICATIONS

CHANNEL_NOT_INSPECTED = "NOT_INSPECTED"
CHANNEL_STATES = [CHANNEL_NOT_INSPECTED] + [c for c in CLASSIFICATIONS if c != "REQUIRES_STATE_CHANGE"]
UNCLASSIFIED = "UNCLASSIFIED"
CHANNEL_CAPTURABLE = {CLASS_AVAILABLE, CLASS_PRIVACY}
CHANNEL_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ChannelError(ValueError):
    pass


@dataclass
class Channel:
    id: str
    number: int
    name: str
    nav_names: list[str]
    candidate_paths: list[str]
    privacy: dict[str, Any]
    description: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def aliases(self) -> list[str]:
        seen: list[str] = []
        for n in [self.name] + list(self.nav_names):
            if n and n.lower() not in [s.lower() for s in seen]:
                seen.append(n)
        return seen

    @property
    def expected_privacy(self) -> str:
        return str(self.privacy.get("expected") or "low")

    @property
    def masking_hints(self) -> list[str]:
        return list(self.privacy.get("masking_hints") or [])

    def to_summary(self) -> dict[str, Any]:
        return {"id": self.id, "number": self.number, "name": self.name,
                "expected_privacy": self.expected_privacy, "nav_names": list(self.nav_names),
                "candidate_paths": list(self.candidate_paths)}


@dataclass
class ChannelLibrary:
    channels: list[Channel]
    content_areas: list[dict[str, Any]]
    assignment: dict[str, Any]
    walkthrough_template: dict[str, Any]
    path: Optional[Path] = None

    def get(self, ref: str) -> Channel:
        r = ref.strip().lower()
        for c in self.channels:
            if c.id == r or c.name.lower() == r or (r.isdigit() and c.number == int(r)) \
                    or r in [a.lower() for a in c.aliases]:
                return c
        raise ChannelError(f"unknown channel {ref!r}. Known: {', '.join(c.id for c in self.channels)}")


def load_channel_library(path: Path) -> ChannelLibrary:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    entries = data.get("channels")
    if not isinstance(entries, list) or not entries:
        raise ChannelError(f"{path}: expected a 'channels' list")
    channels: list[Channel] = []
    for raw in entries:
        if not isinstance(raw, dict):
            raise ChannelError(f"{path}: channel entries must be mappings")
        cid = str(raw.get("id") or "")
        if not CHANNEL_ID_RE.match(cid):
            raise ChannelError(f"{path}: channel id {cid!r} must be kebab-case")
        if not raw.get("name"):
            raise ChannelError(f"{path}: channel {cid} needs a name")
        for p in raw.get("candidate_paths") or []:
            if str(p).startswith(("http://", "https://")):
                raise ChannelError(f"{path}: channel {cid}: candidate_paths must be same-origin paths")
        privacy = raw.get("privacy") or {}
        if str(privacy.get("expected", "low")) not in ("low", "medium", "high"):
            raise ChannelError(f"{path}: channel {cid}: privacy.expected must be low|medium|high")
        channels.append(Channel(
            id=cid, number=int(raw.get("number") or (len(channels) + 1)), name=str(raw["name"]),
            nav_names=[str(n) for n in raw.get("nav_names") or [raw["name"]]],
            candidate_paths=[str(p) for p in raw.get("candidate_paths") or []],
            privacy=privacy, description=str(raw.get("description") or ""), raw=raw))
    ids = [c.id for c in channels]
    if len(set(ids)) != len(ids):
        raise ChannelError(f"{path}: duplicate channel ids")
    areas = data.get("content_areas") or []
    for a in areas:
        if not isinstance(a, dict) or not a.get("key") or not a.get("nav_names"):
            raise ChannelError(f"{path}: content_areas entries need key + nav_names")
    tpl = data.get("walkthrough_template") or {}
    if not tpl.get("steps"):
        raise ChannelError(f"{path}: walkthrough_template.steps required")
    return ChannelLibrary(channels=sorted(channels, key=lambda c: c.number), content_areas=areas,
                          assignment=data.get("content_assignment") or {}, walkthrough_template=tpl, path=path)


# ---------------------------------------------------------------------------
# Content assignment — explicit evidence only
# ---------------------------------------------------------------------------

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def assign_channel(item: dict[str, Any], channels: list[Channel], *,
                   channel_item_paths: dict[str, set[str]], unclassified: str = UNCLASSIFIED
                   ) -> tuple[str, Optional[str]]:
    """Return (channel_id or UNCLASSIFIED, evidence_kind).

    item: {"label": str, "path": str, "context": str (optional breadcrumb/section text)}
    channel_item_paths: channel_id -> set of item paths seen on that channel's page.
    """
    path = item.get("path") or ""
    label = _norm(item.get("label", ""))
    context = _norm(item.get("context", ""))
    hits: list[tuple[str, str]] = []
    for ch in channels:
        if path and path in channel_item_paths.get(ch.id, set()):
            hits.append((ch.id, "listed_on_channel_page"))
            continue
        for alias in ch.aliases:
            a = _norm(alias)
            if not a or len(a) < 4:
                continue
            if re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", label) or \
                    (context and re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", context)):
                hits.append((ch.id, "label_names_channel"))
                break
    if len({h[0] for h in hits}) == 1:
        return hits[0]
    # none, or conflicting evidence across channels -> never guess
    return unclassified, ("conflicting_evidence" if hits else None)


# ---------------------------------------------------------------------------
# Channel walkthrough journey (generated at run time, never stored statically)
# ---------------------------------------------------------------------------

def channel_journey_id(channel: Channel, template: dict[str, Any]) -> str:
    prefix = str(template.get("id_prefix", "5"))
    return f"{prefix}{channel.number}-channel-{channel.id}"


def build_channel_journey(channel: Channel, library: ChannelLibrary, policy: dict[str, Any],
                          *, resolved_entry: Optional[dict[str, Any]] = None) -> Journey:
    tpl = library.walkthrough_template
    label = str(tpl.get("production_label", "{name} overview")).format(name=channel.name)
    raw = {
        "id": channel_journey_id(channel, tpl),
        "number": int(f"{tpl.get('id_prefix', '5')}{channel.number}"),
        "name": f"{channel.name} (channel)",
        "production_label": label,
        "description": f"Channel overview walkthrough for {channel.name} — generated from the channel "
                       f"walkthrough template; only capturable when the latest inspection observed the channel.",
        "area": {"nav_names": list(channel.aliases), "candidate_paths": list(channel.candidate_paths)},
        "privacy": {"expected": channel.expected_privacy, "masking_hints": channel.masking_hints},
        "state_change": "none",
        "include_in_full_walkthrough": False,
        "channel": channel.id,
        "channel_name": channel.name,
        "steps": [dict(s) for s in tpl["steps"]],
    }
    if resolved_entry:
        raw["area"]["resolved_entry"] = resolved_entry
    return parse_journey(raw, policy)


def channel_capturability(status: Optional[dict[str, Any]]) -> tuple[bool, str]:
    """Decide from the LAST INSPECTION record whether a channel walkthrough may be captured."""
    if not status:
        return False, f"channel {CHANNEL_NOT_INSPECTED}: run `inspect` first — an unobserved channel is never assumed available"
    cls = status.get("classification") or CHANNEL_NOT_INSPECTED
    if cls in CHANNEL_CAPTURABLE:
        return True, f"observed {cls}"
    return False, f"last inspection classified the channel {cls}; channel walkthroughs are only captured " \
                  f"for observed AVAILABLE / AVAILABLE_WITH_PRIVACY_RISK"
