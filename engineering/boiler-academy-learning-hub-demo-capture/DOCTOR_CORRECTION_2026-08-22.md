# Pre-live-login DOCTOR correction — 2026-08-22

Branch `boiler-academy-learning-hub-demo-capture` · previous HEAD
`27f5556e5f162bf3f09292146769da6cb59ca41e`. The owner ran the real Windows
`doctor` (Chromium install OK) and observed two defects. No real login, no
credentials, no live footage during this correction.

## Defect 1 — placeholder base URL falsely passed doctor

**Root cause.** `validate_base_url` only checked *syntax* (scheme, host,
no credentials, no whitespace). The shipped template value
`https://REPLACE-WITH-THE-REAL-LEARNING-HUB-HOST` is a syntactically valid
https URL, so `require_base_url()` succeeded and doctor printed
`[OK] learning hub base_url` and `Next: … login`.

**Fix** (`tools/browser_capture/config.py`, `cli.py`):

* `placeholder_reason(host)` rejects, in order: the shipped template
  placeholder (explicit constant **and** whatever host the tracked
  `.local.yaml.example` currently ships, read at run time), generic
  placeholder shapes (`replace-with`, `your-…`, `placeholder`, `changeme`,
  `<…>`, `todo`, `learning-hub-host`, …), and RFC 2606 reserved
  example/test domains (`example.com/.net/.org` and subdomains, `.example`,
  `.invalid`, `.test`). Loopback stays valid for local fixtures.
* `validate_base_url` still requires an absolute `http://`/`https://` URL
  with a host, no embedded credentials, no whitespace; rejects empty/null/
  whitespace-only; every message ends with *"Set the real Learning Hub URL
  in: config\boiler-academy-learning-hub-capture.local.yaml"*. It never
  contacts the URL.
* `load_config` no longer raises on an unusable URL: it records
  `base_url_error` so doctor can explain it; `base_host` is `None`,
  `base_url_valid` is `False`, and every browser command's
  `require_base_url()` refuses to start.
* `doctor` prints `[MISSING] learning hub base_url <reason>` + the set-it
  line, never recommends `login` while the URL is unusable (`Next: set the
  real Learning Hub URL in …, then run doctor again`), exits **1** for an
  unusable URL, and notes `https:// is recommended` for non-loopback
  `http://` URLs. A missing saved session remains the expected pre-login
  state (exit 0, `Next: … login`).

## Defect 2 — Playwright cleanup noise after doctor

**Root cause** (from Playwright 1.62 `sync_api/_context_manager.py` and
`_impl/_connection.py`): `sync_playwright().start()` returns as soon as the
`Playwright` object arrives, while the connection's internal `init()` task is
still awaiting the driver's reply to `initialize`. Doctor then read only
`chromium.executable_path` (a local property — no driver round-trip) and
called `stop()` immediately. `Connection.cleanup()` cancelled the pending
`init()` task and set `TargetClosedError` on its un-awaited future, and
`__exit__` closed the event loop before the cancellation was processed —
hence *"Task was destroyed but it is pending!"*, *"Future exception was never
retrieved"*, *TargetClosedError*. Verified empirically: `start → executable_path
→ stop` and the `with` form both emit the noise; `start → launch Chromium →
close → stop` and the driver's persistent-context shape are clean.

**Fix** (`tools/browser_capture/driver.py::detect_chromium`, used by doctor
and by the test-suite availability probe): start Playwright → launch headless
Chromium → read version + executable → close the browser → stop Playwright,
in that order, inside `try/finally`. Launching is a full round-trip, so the
init task has completed before `stop()`; nothing is suppressed. Doctor now
reports `[OK] chromium <version> launches OK — <exe>` and exits with clean
stderr (0 bytes); chrome-like process count before/after doctor unchanged
(no browser left running). The driver's own `stop()` order (page → context →
playwright) was already correct and is now proven clean in a subprocess test.

## Tests added (suite 67 → 89)

* placeholder/reserved URLs rejected (11 new parametrized cases incl. the
  shipped placeholder, `example.com`/`.org`, `.invalid`, `.test`,
  `your-…`, `<…>`, whitespace-only);
* shipped `.example` value rejected explicitly with the set-it hint;
  `placeholder_reason` accepts loopback and private hosts;
* null/empty rejected with the hint; valid https accepted; http loopback
  tolerated;
* `load_config` keeps an invalid URL reportable but unusable
  (`base_url_valid False`, `require_base_url` / `resolve_path` raise,
  env override wins);
* doctor with placeholder → `[MISSING] learning hub base_url`, set-it line,
  no `login` recommendation, exit 1; same for empty/null local values;
* doctor with a valid URL → `[OK] base_url`, `[MISSING] saved session`,
  `Next: … login`, exit 0; http → https note;
* `detect_chromium()` ok + version; doctor **in a fresh interpreter**
  (valid URL and placeholder cases): stderr empty, none of the three noise
  markers, `[OK] chromium … launches OK`, exit 0 / 1 respectively;
* `session --probe` in a fresh interpreter against the fixture hub: clean
  stderr, exit 0 (driver lifecycle).

Existing tests that used `*.example.com` as a "valid" host were moved to a
private fixture host (`*.demo-fixture.internal`) because example domains are
now correctly rejected.

## Validation

* Capture-system suite: **89 passed, 0 failed** (≈139 s).
* Full OpenMontage regression (`pytest tests/`): **1827 passed, 11 skipped, 0 failed** (708 s; 1838 collected including the 89 capture-system tests).
* Secret/credential scan of changed files: clean; local config still
  untracked + gitignored; `D:\OpenMontageData` has no `browser-profiles/` or
  `captures/`; no real Learning Hub login; no live footage.
