# Boiler Academy — Learning Hub Demo Capture

Owner guide. The capture system opens the **real Learning Hub** with your
**dedicated demo MEMBER account**, walks through each platform area exactly
as a normal member sees it, and records each walkthrough as a clean, silent
1920×1080 / 30 fps MP4. Those MP4s are **owner source footage** for the
existing OpenMontage Hybrid production path (narration, captions, support
graphics and delivery happen there — this layer only makes the footage).

> **Status: SETUP COMPLETE — NO LIVE LOGIN HAS HAPPENED YET.** The first
> real login is your action (step 1 below). Nothing is published by this
> system, ever.

All commands run from the repository root with the repo `.venv`:

```bash
python scripts/boiler_academy_capture.py <command>
```

## 0. One-time environment check

```bash
python scripts/boiler_academy_capture.py doctor
```

Confirms Playwright + Chromium (it launches and closes a headless Chromium
once), ffmpeg/ffprobe, that the profile and capture folders are outside Git,
that the local config is gitignored, and that the journey and channel
libraries load. Two lines stay "MISSING" until you do steps 1–2: the Learning
Hub URL and the saved session. The URL check is strict: the template
placeholder, `example.com`-style and `.test`/`.invalid` hosts, empty values
and non-http(s) values are all reported `[MISSING]`, and doctor will not
suggest `login` until a real URL is set. Doctor never contacts the URL.

If Playwright is not installed in the `.venv`:

```bash
.venv\Scripts\python -m pip install -r requirements-capture.txt
.venv\Scripts\python -m playwright install chromium
```

## 1. Tell the system where the Learning Hub is (local only)

The real URL is **not** in any tracked file. Copy the example and fill it in:

```
copy config\boiler-academy-learning-hub-capture.local.yaml.example config\boiler-academy-learning-hub-capture.local.yaml
```

then set `learning_hub.base_url` (and `login_path` if the login page is not
the home page). That file is gitignored. Alternatively set the environment
variable `BA_LEARNING_HUB_BASE_URL`. Put **nothing else** there — no
password, token or OTP; the capture layer has no field for them and never asks.

## 2. First-time login (you type, the system watches nothing)

```bash
python scripts/boiler_academy_capture.py login
```

A visible Chromium window opens on the Learning Hub login page.

1. Enter the **demo member** credentials yourself.
2. Complete OTP / MFA yourself if asked.
3. When you see the member dashboard, return to the terminal and press ENTER
   (`q` + ENTER aborts and saves nothing).

Only the Chromium profile keeps the session, at
`D:\OpenMontageData\browser-profiles\boiler-academy-demo` (outside Git,
never copied, never read by OpenMontage). A small `session-state.json`
marker next to it records the time, host and landing path — no secrets.

The capture layer never touches cookies or tokens: it does not read them,
extend them, convert session cookies to persistent ones or change any expiry.
Chromium keeps exactly the authentication state the Learning Hub itself
grants. If the platform issues a persistent login, it is reused on the next
launch; if it uses session-only cookies or the session expires, the next
command reports `SESSION EXPIRED` and you simply log in again manually
(OTP/MFA included). There is no automatic bypass of any kind.

### Re-login after the session expires

Every browser command probes the session first. If the platform sends the
saved profile back to the login screen you will see `SESSION EXPIRED` (exit
code 3) and nothing is captured. Run `login` again — same steps.

```bash
python scripts/boiler_academy_capture.py session           # offline status
python scripts/boiler_academy_capture.py session --probe   # live check
```

## 3. Inspect the Learning Hub (read-only, no recording)

```bash
python scripts/boiler_academy_capture.py inspect
```

Maps every same-origin link in the member navigation, visits each journey's
area and classifies it from what was actually observed:

| Classification | Meaning |
|---|---|
| `AVAILABLE` | reachable, normal content |
| `AVAILABLE_WITH_PRIVACY_RISK` | reachable but shows real names / avatars / e-mails / referral or billing data |
| `UNAVAILABLE_TO_DEMO_ACCOUNT` | locked, forbidden or sent to login for this account |
| `EMPTY` | reachable but nothing in it |
| `REQUIRES_STATE_CHANGE` | a real walkthrough would need an action that changes platform state |
| `NOT_PRESENT` | no navigation link and no candidate path |

Reports land in `D:\OpenMontageData\captures\boiler-academy-learning-hub\inspections\`
(`.json` + `.md`) and the summary in `journey-availability.json`. **`capture all`
only records journeys the last inspection observed as available.**

If the platform uses different menu names or paths, edit the journey library
`config/boiler-academy-learning-hub-journeys.yaml` (`area.nav_names`,
`area.candidate_paths`, item selectors) and re-run `inspect`. It is data, not
code; the read-only policy still applies to whatever you put there.

## 3b. Training channels (content families)

Besides platform *features* (Courses, Resources …) the system tracks Boiler
Academy **training channels** — the planned content families:

1. Heating & Gas · 2. F-Gas / Heat Pump · 3. Electrical & Renewables ·
4. HomeCare Club · 5. Mentors & Trainers

(`config/boiler-academy-learning-hub-channels.yaml`). They are *planned*, not
assumed live: every channel is `NOT_INSPECTED` until `inspect` observes it
from the demo member account and classifies it `AVAILABLE`,
`AVAILABLE_WITH_PRIVACY_RISK`, `EMPTY`, `UNAVAILABLE_TO_DEMO_ACCOUNT` or
`NOT_PRESENT`. `inspect` also builds a **content inventory** of Courses,
Resources, Discussions and Events and assigns each item to a channel only on
explicit evidence (it is listed on the channel's own page, or its label names
the channel); everything else stays `UNCLASSIFIED` — never guessed.

```bash
python scripts/boiler_academy_capture.py list --channels          # status per channel + inventory
python scripts/boiler_academy_capture.py capture channel:heating-gas   # channel overview walkthrough
python scripts/boiler_academy_capture.py capture channel:all
```

A channel walkthrough is generated from one template at run time and is
captured **only** when the latest inspection observed that channel available;
otherwise it is recorded as `BLOCKED` with the reason. There are no static
per-channel capture definitions, so nothing can "appear" available. Channel
captures carry `channel` metadata in the manifest and handoff.

## 4. List journeys

```bash
python scripts/boiler_academy_capture.py list          # library + inspection + last capture + staleness
python scripts/boiler_academy_capture.py list --runs   # capture runs
```

Proposed library (01–14): Welcome / Dashboard · Profile & Settings ·
Notifications · Main Navigation · Discussions · Courses · Inside a Course ·
Lesson Player · Progress / Mark Complete (view-only; marking complete needs
approval) · F.L.A.M.E. Training · Resources · Members · Online Members /
Leaderboard · Affiliate Offers.

## 5. Capture one journey

```bash
python scripts/boiler_academy_capture.py capture courses
python scripts/boiler_academy_capture.py capture 07            # by number
python scripts/boiler_academy_capture.py capture courses resources
```

A visible Chromium window runs the journey (you can watch; don't touch it).
Each journey becomes its own MP4.

## 6. Capture all approved journeys

```bash
python scripts/boiler_academy_capture.py capture all
python scripts/boiler_academy_capture.py capture all --resume <run-id>   # continue a stopped run
```

Journeys the inspection classified unavailable/empty/not-present are skipped
and say so in the manifest; state-change journeys are blocked; a failed
journey is recorded as `FAILED` and the run continues. The manifest is saved
after every journey so nothing is lost on a crash.

## 7. Where captures are stored

```
D:\OpenMontageData\captures\boiler-academy-learning-hub\
  journey-availability.json
  inspections\<timestamp>.json|.md
  runs\<run-id>\
    manifest.json              journey id/name, page, timestamp, duration, WxH/fps,
                               SHA-256, privacy classification, masking regions,
                               state-change flag, navigation steps, status
    videos\<journey-id>.mp4    1920x1080, 30 fps CFR, H.264, silent
    screenshots\<journey-id>\  key frames
    evidence\<journey-id>.json step log, privacy findings (masked), non-GET request
                               counts, popups closed, console errors
    handoff\<id>.json          OpenMontage handoff records
```

Nothing under that root is ever committed.

```bash
python scripts/boiler_academy_capture.py verify [run-id]   # re-hash + staleness
```

### Staleness

Every capture carries `captured_at` and a UI fingerprint. `list`, `verify`
and `handoff` report `POSSIBLY_STALE` when a capture is older than
`staleness.max_age_days` (30), the fingerprint changed since the last
inspection, or the file is missing. Old captures are never silently treated
as current; re-capture only when the UI actually changed.

## 8. Create a Hybrid production from captures

```bash
# one short walkthrough
python scripts/boiler_academy_capture.py handoff --journeys courses --title "Courses walkthrough"

# the complete walkthrough from every captured journey flagged for it
python scripts/boiler_academy_capture.py handoff --full-walkthrough

# also create the project immediately
python scripts/boiler_academy_capture.py handoff --journeys courses,inside-a-course --start
```

The handoff writes a record (absolute MP4 paths + SHA-256, privacy/masking
regions, staleness) and prints the **existing** owner command, e.g.

```
python scripts/boiler_academy.py new --mode hybrid --title "Courses walkthrough" --type platform-update --source "D:\...\06-courses.mp4"
```

`--start` runs that command for you and drops the record into
`projects\<id>\artifacts\learning-hub-capture-handoff.json` so the production
agent sees the masking guidance. From there it is the normal Hybrid path:
sources stay read-only, referenced by path + hash, never copied.

## 9. Privacy rules

* Prefer demo-safe screens; avoid sensitive ones.
* After every navigation the page is scanned (read-only) for e-mail
  addresses, avatars, member lists and sensitive words (referral, billing,
  commission, private message…). Findings are stored **masked**
  (`m***@e***.org`, counts) — never raw.
* Journeys expected to show real people (Discussions, Members, Leaderboard,
  Notifications, Profile & Settings, Affiliate Offers) are classified
  `AVAILABLE_WITH_PRIVACY_RISK`; their manifest rows carry `masking_required`
  and `masking_regions` for the Hybrid production.
* The live website is never modified to hide anything.

## 10. What automation never does by default

```bash
python scripts/boiler_academy_capture.py policy
```

* buy / pay / checkout / subscribe / upgrade / enrol / activate
* change account details, passwords or preferences; submit any form
* post, comment, reply, like, react, follow, message, invite, share
* mark lessons complete; delete anything; download files; log out
* leave the Learning Hub origin (off-site links are refused)
* use admin controls or an admin account
* store or type credentials, cookies, tokens or OTP codes

Enforced twice: the journey library is validated against the allowed action
vocabulary, and every click inspects the target first (submit controls,
blocked keywords, toggles, off-origin/mailto links are refused and logged).
A journey that needs a state change must carry `state_change: approved`
with an `owner_approval` block **and** be run with `--allow-state-change`.
