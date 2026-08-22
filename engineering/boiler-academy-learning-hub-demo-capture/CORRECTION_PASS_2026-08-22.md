# Pre-live-login correction and sealing pass — 2026-08-22

Branch `boiler-academy-learning-hub-demo-capture` · base
`e56e3faa7cca55b0876bf12bbca23631104499f8`. No real Learning Hub login, no
live footage, no real credentials during this pass.

## Correction 1 — training-channel dimension (content families)

The 14 journeys describe PLATFORM FEATURES. A second, separate dimension was
added: Boiler Academy TRAINING CHANNELS (planned inventory, never assumed
live):

1. Heating & Gas · 2. F-Gas / Heat Pump · 3. Electrical & Renewables ·
4. HomeCare Club · 5. Mentors & Trainers

* `config/boiler-academy-learning-hub-channels.yaml` — channel definitions
  (id, name, member-visible nav names/aliases, **empty** candidate_paths — URLs
  are not guessed, privacy expectation), the four content areas scanned
  (Courses, Resources, Discussions, Events), the explicit-evidence assignment
  policy and ONE channel-walkthrough template.
* `tools/browser_capture/channels.py` — library parsing, status vocabulary
  (`NOT_INSPECTED` + `AVAILABLE | AVAILABLE_WITH_PRIVACY_RISK | EMPTY |
  UNAVAILABLE_TO_DEMO_ACCOUNT | NOT_PRESENT`), `assign_channel` (evidence:
  `listed_on_channel_page`, `label_names_channel`; anything else —
  including conflicting evidence — is `UNCLASSIFIED`), run-time generation of
  a channel walkthrough journey (`5N-channel-<id>`), `channel_capturability`
  (observed AVAILABLE / PRIVACY_RISK only).
* `inspector.py` — observes each channel from member-visible evidence,
  builds the content inventory (Courses/Resources/Discussions/Events → items
  → channel or `UNCLASSIFIED`, `channel_specific` flag per area), writes
  `channels` + `content_inventory` into the inspection report, the `.md`
  summary and `journey-availability.json`.
* `capture.py` — channel journeys are BLOCKED unless the latest inspection
  observed the channel capturable; captured records carry `dimension:
  feature|channel` and optional `channel {id, name, classification_at_capture,
  inspected_at}`; `handoff.py` passes `channel` through to sources.
* `cli.py` — `list --channels` (status per channel + inventory summary),
  `capture channel:<id>` / `channel:all`, `inspect` reports channels +
  inventory (`--no-channels`, `--no-inventory`), `doctor` checks the channel
  library, `handoff --journeys channel:<id>`.
* Feature vs channel separation: feature journeys stay in the journey
  library; there are NO static per-channel capture definitions — a channel
  walkthrough exists only at run time and only after observation. Feature
  journeys keep `capture all`; channels are explicit (`channel:all`).

## Correction 2 — cookie lifetime mutation removed

* `BrowserDriver.persist_session_cookies` deleted; `login` no longer calls
  it; the owner doc paragraph replaced. The source tree
  `tools/browser_capture/` now contains no `cookies(`, `add_cookies`,
  `clear_cookies`, `storage_state` or `expires` handling at all (asserted by
  a test).
* Authentication semantics are the Learning Hub's: Chromium keeps whatever
  persistent state the site grants; session-only cookies / expiry → the next
  command reports `SESSION EXPIRED` + "Manual login required" (exit 3) and
  nothing is captured; OTP/MFA stays manual; no automatic bypass.
* The session marker keeps only: version, profile path, expected host, login
  time, last check time, landing path, versions.

## Automated coverage added (10 new tests; suite 57 → 67)

Security: site-granted 1-hour login reused with expiry **unchanged** (≈1 h,
not 30 d); session-only cookie → `manual_login_required`, `SessionExpired`
from inspection and capture, no re-login, no POST, no resurrected cookie, no
MP4; Playwright cookie APIs spied across login → inspect → capture: **zero
calls**; a distinctive cookie value never appears in logs, manifests,
evidence, inspection files or the session marker.

Channels: library parsing (5 channels, ids/names/aliases, no guessed paths,
invalid libraries rejected); explicit-evidence assignment incl. alias-in-
label, topical words not evidence, conflicting evidence → UNCLASSIFIED;
unobserved channel never capturable; channel journey generated not stored;
`list --channels` shows 5 × NOT_INSPECTED and never claims availability;
fixture-hub inspection → AVAILABLE / EMPTY / NOT_PRESENT /
UNAVAILABLE_TO_DEMO_ACCOUNT / AVAILABLE_WITH_PRIVACY_RISK exactly as the
fixture evidence dictates, inventory assignments (listed-on-page, label,
UNCLASSIFIED, Events NOT_PRESENT), masked privacy; channel capture → CAPTURED
with channel metadata for observed channels, BLOCKED for EMPTY / NOT_PRESENT
/ UNAVAILABLE and for NOT_INSPECTED, feature journeys `dimension: feature`,
handoff carries channel, owner `list --channels` after capture.

## Validation

* Capture-system suite: **67 passed, 0 failed** (≈129 s).
* Full OpenMontage regression (`pytest tests/`): **1805 passed, 11 skipped, 0 failed** (611 s; 1816 collected including the 67 capture-system tests).
* Secret/credential scan of all new and changed files: clean.
* Accepted Boiler Academy production-system files vs base: `git diff` empty.
* profile_dir / capture_root / local config: outside Git, gitignored,
  `git ls-files` clean.
* No real Learning Hub login; `D:\OpenMontageData` has no
  `browser-profiles/` or `captures/` directory; no local config file exists.
