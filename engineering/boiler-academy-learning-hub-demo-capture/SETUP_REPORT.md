# Boiler Academy Learning Hub — Demo Capture System · SETUP REPORT

Date: 2026-08-22 · Status: **SETUP COMPLETE — STOPPED AT THE LIVE-LOGIN GATE** · amended by `CORRECTION_PASS_2026-08-22.md` (channel dimension added; cookie-lifetime mutation removed; suite 67 tests)

This is a SYSTEM BUILD. No real Learning Hub login occurred, no demo video
was captured or published. Everything below was validated locally against a
loopback fixture hub.

## 1. Branch

`boiler-academy-learning-hub-demo-capture` (local only — not pushed, no PR,
`main` untouched, PR #518 untouched, accepted branches untouched).

## 2. Base SHA

`e56e3faa7cca55b0876bf12bbca23631104499f8` = HEAD of
`boiler-academy-complete-production-system` (verified identical before and
after the build).

## 3. Files created / modified

New (all untracked in the working tree; nothing committed yet — see §14):

| File | Purpose |
|---|---|
| `tools/browser_capture/__init__.py` | package doc / version |
| `tools/browser_capture/config.py` | tracked + local + env layering; URL validation; same-origin rule; path guards |
| `tools/browser_capture/session.py` | profile dir outside Git, Preferences seeding (password manager off), secret-free `session-state.json` marker, status |
| `tools/browser_capture/policy.py` | allowed action vocabulary, state-change gating, runtime `ClickGuard` |
| `tools/browser_capture/privacy.py` | read-only page scan, masked findings, six classifications |
| `tools/browser_capture/journeys.py` | journey library parsing/validation/selection |
| `tools/browser_capture/driver.py` | Playwright persistent Chromium driver: clean window, guarded actions, popups/dialogs, recording — no cookie/token handling of any kind |
| `tools/browser_capture/recorder.py` | WebM → MP4 1920×1080 30 fps CFR H.264 (silent), probe, SHA-256 |
| `tools/browser_capture/manifest.py` | run manifest, run discovery, staleness, hash verification |
| `tools/browser_capture/inspector.py` | live inspection, navigation map, classification, availability file |
| `tools/browser_capture/capture.py` | journey runner with evidence, screenshots, resume, failure isolation |
| `tools/browser_capture/handoff.py` | Hybrid handoff record + exact `scripts/boiler_academy.py` command (+ optional start) |
| `tools/browser_capture/cli.py` | owner commands |
| `scripts/boiler_academy_capture.py` | thin owner entrypoint |
| `config/boiler-academy-learning-hub-capture.yaml` | tracked reusable defaults — `base_url: null` by design |
| `config/boiler-academy-learning-hub-journeys.yaml` | PROPOSED 14-journey library (data, not code) |
| `config/boiler-academy-learning-hub-channels.yaml` | PLANNED 5-channel library + content areas + walkthrough template (correction pass) |
| `tools/browser_capture/channels.py` | channel dimension: parsing, states, explicit-evidence assignment, run-time channel journeys (correction pass) |
| `config/boiler-academy-learning-hub-capture.local.yaml.example` | template for the gitignored local override (URL, paths) |
| `requirements-capture.txt` | optional extra: `playwright>=1.45` |
| `tests/contracts/test_learning_hub_capture.py` | 67 automated contract tests (loopback fixture hub; no live login) |
| `docs/BOILER_ACADEMY_LEARNING_HUB_CAPTURE.md` | owner documentation (10 required topics) |
| `engineering/boiler-academy-learning-hub-demo-capture/SETUP_REPORT.md` | this report |

Modified: `.gitignore` (+10 lines: local yaml, `config/*.local.yaml`,
`browser-profiles/`, `captures/`, `session-state.json`).

Not touched: `scripts/boiler_academy.py`, pipelines, Lesson Production,
Hybrid logic, existing tests, accepted branches.

## 4. Dependency changes (reported BEFORE any commit)

* **Python:** `playwright` (new; transitive `greenlet`, `pyee`). Declared in
  the new optional `requirements-capture.txt` — *not* added to core
  `requirements.txt`/`setup.py`, so the accepted install is unchanged for
  anyone not using the capture layer. Installed into the repo `.venv`:
  `playwright 1.62.0`, `greenlet 3.5.5`, `pyee 13.0.1`.
* **Browser runtime:** Playwright Chromium 151.0.7922.34 downloaded to
  `%LOCALAPPDATA%\ms-playwright` (Playwright default; overridable via
  `paths.browsers_path`). Not in Git.
* No Node/Selenium/paid service. ffmpeg 9.0 (already present) does the
  transcode.

## 5. Playwright / browser setup status

`python scripts/boiler_academy_capture.py doctor` → playwright OK (1.62.0),
chromium OK, ffmpeg/ffprobe OK, profile_dir & capture_root outside repo,
D:\ present, .gitignore coverage OK, local config not tracked, journey
library 14/14 pass the read-only policy. Only `learning hub base_url` and
`saved session` are MISSING — by design, until the owner acts.

## 6. Local auth-profile path

`D:\OpenMontageData\browser-profiles\boiler-academy-demo` (not created yet —
created on first `login`). Refused if ever inside the repo. Contains the
Chromium profile + `.gitignore` (`*`) + `session-state.json` (timestamps,
host, landing path only). OpenMontage never reads, writes, extends or logs
cookies/tokens/storage: Chromium keeps exactly the authentication state the
Learning Hub grants; session-only cookies or expiry → `SESSION EXPIRED`,
manual login again (see CORRECTION_PASS_2026-08-22.md — an earlier cookie
re-registration behaviour was removed in the sealing pass).

## 7. Capture-output path

`D:\OpenMontageData\captures\boiler-academy-learning-hub\`
`journey-availability.json`, `inspections/<ts>.json|.md`,
`runs/<run-id>/{manifest.json, videos/, screenshots/, evidence/, handoff/}`.
Refused if inside the repo.

## 8. Owner commands

```
python scripts/boiler_academy_capture.py doctor
python scripts/boiler_academy_capture.py login
python scripts/boiler_academy_capture.py session [--probe|--clear]
python scripts/boiler_academy_capture.py inspect [journeys…]
python scripts/boiler_academy_capture.py list [--runs]
python scripts/boiler_academy_capture.py capture courses
python scripts/boiler_academy_capture.py capture resources
python scripts/boiler_academy_capture.py capture all [--resume <run-id>]
python scripts/boiler_academy_capture.py handoff --journeys courses,inside-a-course [--title …] [--start]
python scripts/boiler_academy_capture.py handoff --full-walkthrough [--start]
python scripts/boiler_academy_capture.py verify [run-id]
python scripts/boiler_academy_capture.py policy
```
Journeys select by id / number / slug (`06-courses`, `6`, `courses`).

## 9. Journey manifest structure

Library (`config/boiler-academy-learning-hub-journeys.yaml`): `id`
(`NN-kebab`), `number`, `name`, `production_label`, `description`,
`area.{nav_names, candidate_paths}`, `privacy.{expected, masking_hints}`,
`state_change` (`none|required|approved`), optional `owner_approval`,
`include_in_full_walkthrough`, `steps[]` with actions
`open_area|goto|settle|wait|scroll|hover|focus|click|key|back|screenshot|note`
and targets `{selector|selector_any|role+name|text, within, nth}`, `optional`.

Proposed 01–14 exactly as requested; 09 declared `state_change: required`
(view-only steps; marking complete never automated), 09 and 14 excluded from
the default full walkthrough. All entry points are candidates until `inspect`
observes them.

Run manifest (`manifest.json`) per journey: journey id/name/number,
production_label, status (`CAPTURED|FAILED|SKIPPED|BLOCKED`), entry_path /
source_page, started/finished/captured_at, video {path (absolute), sha256,
probe{duration, width, height, fps, codec, has_audio, size}, encode, trim},
duration/width/height/fps/sha256 (flat), classification, privacy findings
(masked), masking_required, masking_regions, state_change_occurred (False),
state_change_policy, navigation_steps (full step log), blocked/failed steps,
non_get_requests_observed, screenshots, evidence_path, ui_fingerprint.

## 10. Privacy protections

* Library-level `privacy.expected` + `masking_hints` for Discussions,
  Members, Leaderboard, Notifications, Profile & Settings, Affiliate Offers.
* Runtime read-only scan after every navigation: e-mails (masked
  `m***@e***.org`, counts), avatars, member blocks, sensitive markers
  (referral/billing/commission/private message…). Never raw PII on disk
  (tested).
* Classification `AVAILABLE_WITH_PRIVACY_RISK` + `masking_required` +
  `masking_regions` in manifest and handoff → Hybrid production is told what
  to mask. Live site never modified.
* Prior lesson of record still applies downstream: static blur regions are
  unsafe on scrolling UI — verify per frame / use band blur at G3.

## 11. Read-only / state-change protections

* Static: journey actions must be in the allowed vocabulary; `fill/type/
  submit/select/check/upload/drag/evaluate…` only with `state_change:
  approved` + `owner_approval{approved_by, approved_at, reason}` AND CLI
  `--allow-state-change`; keys limited to navigation keys (no Enter).
* Runtime `ClickGuard` reads target facts first (DOM read, no mutation) and
  refuses: submit controls, buttons in non-GET forms, inputs/textarea/select,
  checkbox/radio/switch, 49 blocked keywords (buy, pay, subscribe, upgrade,
  enrol, post, reply, comment, message, delete, save, update, mark complete,
  follow, join, log out, password, share, like…), disabled elements,
  `mailto:/tel:/javascript:` and any link leaving the Learning Hub origin
  (same-origin rule also on `goto`). Unexpected tabs closed, JS dialogs
  dismissed, downloads refused. Non-GET requests are counted as evidence.
* `REQUIRES_STATE_CHANGE` journeys are BLOCKED at capture; executors for
  state-changing actions are intentionally NOT implemented in this build —
  approved journeys are only gated, never executed, until the owner asks.
* Tests prove the fixture hub saw zero POSTs / logouts across all runs.

## 12. OpenMontage handoff design

Captured MP4 = owner source footage, read-only, never copied. `handoff`
writes `runs/<id>/handoff/<id>.json` (sources: absolute path + SHA-256 +
duration/WxH/fps + captured_at + privacy class + masking regions +
state_change flag + staleness) and prints the **existing** command
`python scripts/boiler_academy.py new --mode hybrid --title … --type
platform-update --source <abs.mp4> …`. `--start` runs that command in-process
(accepted entrypoint) and copies the record to
`projects/<id>/artifacts/learning-hub-capture-handoff.json`. Hash is
re-verified before handoff (tamper → refused). Staleness
(`CURRENT|POSSIBLY_STALE|UNKNOWN`: age > 30 d, UI fingerprint changed, file
missing) is reported, never silently current. Full walkthrough =
`--full-walkthrough` (captured journeys flagged `include_in_full_walkthrough`);
short walkthroughs = single journeys; nothing re-captured unnecessarily.
Hybrid/Lesson pipelines untouched.

## 13. Automated test totals

New suite `tests/contracts/test_learning_hub_capture.py`: **67 passed, 0
failed** after the correction pass (≈129 s; 12 browser-backed tests run headless
Chromium against a loopback fixture hub with cookie auth; skip cleanly if
Playwright/ffmpeg are absent). Covers: session path handling, secrets excluded
from Git, journey parsing, read-only policy, state-change blocking, recording
metadata, SHA, manifests, privacy flags, invalid URLs, failed navigation,
expired/missing auth (clean manual-login requirement, no bypass, cookie APIs
never called, values never logged), resume/failure, handoff records, the
channel dimension, CLI end-to-end incl. `handoff --start` creating a real
`ba-*` hybrid intake in a temp projects dir.

Full repository regression (`pytest tests/`): **1805 passed, 11 skipped, 0
failed** (1816 collected including the 67 new tests; 611 s).

Defects found and corrected during the campaign: (a) new-page event handler
would have closed the driver's own page; (b) lead-blank trim measured after
the settle pause; (c) raw WebM finalisation — now `video.save_as` (waits for
full write); (d) session cookies lost on Chromium restart → in-profile
re-registration; (e) staleness `UNKNOWN` when no `captured_at`; (f) one test
expectation (section-level ignore message). No defects left open.

## 14. git diff / status

```
 M .gitignore                                   (+10 lines)
?? config/boiler-academy-learning-hub-capture.local.yaml.example
?? config/boiler-academy-learning-hub-capture.yaml
?? config/boiler-academy-learning-hub-journeys.yaml
?? docs/BOILER_ACADEMY_LEARNING_HUB_CAPTURE.md
?? engineering/boiler-academy-learning-hub-demo-capture/
?? requirements-capture.txt
?? scripts/boiler_academy_capture.py
?? tests/contracts/test_learning_hub_capture.py
?? tools/browser_capture/
```
Pre-existing untracked files from earlier sessions
(`engineering/post-validation-2026-08-19/…`, three `remotion-composer/public/
demo-props/*.json`) were present before this build and were not touched.
**Nothing committed yet** — the dependency addition is reported here first,
as instructed; one `git add`/commit on this branch is the next engineering
step once the owner is happy with §4.

## 15. Credentials in Git

None. Tracked config `base_url: null`; journey library contains no absolute
URL; example local file holds a `REPLACE-…` placeholder; the local override,
`browser-profiles/`, `captures/` and `session-state.json` are gitignored
(`git check-ignore` tested); `git ls-files` shows no local yaml. Secret scan
of all new files: clean. The code has no field for a password/OTP/token and
never calls `fill`/`type`.

## 16. Real Learning Hub login

**Did NOT occur.** No browser was pointed at any non-loopback host; the test
session network guard blocks non-loopback sockets, and `login` was never run.
`D:\OpenMontageData` still contains only `cache, chatterbox, kokoro, projects`.

## 17. READY FOR OWNER LOGIN

**YES** — local system implemented, tested, documented, validated.

## 18. Exact next owner action

1. `copy config\boiler-academy-learning-hub-capture.local.yaml.example config\boiler-academy-learning-hub-capture.local.yaml`
   and set `learning_hub.base_url` (and `login_path` if the login page is not
   the home page).
2. `python scripts/boiler_academy_capture.py doctor`
3. `python scripts/boiler_academy_capture.py login` — enter the DEMO MEMBER
   credentials + OTP yourself in the visible window, then press ENTER.
4. `python scripts/boiler_academy_capture.py inspect` → read the
   classification table → `list` → `capture <journey>` / `capture all`.

## 19. SAFE TO STOP

**YES.** Nothing is running, nothing is published, no session exists, the
accepted branch is untouched, and all work is on disk in the new branch's
working tree.
