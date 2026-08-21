# Boiler Academy — Complete Production System: Setup Implementation Report

**Branch:** `boiler-academy-complete-production-system`
**Base:** `boiler-academy-owner-use-corrections` @ `15a27258415a0c60e33491fe14679f9910085582`
**Authorisation:** owner message "SCOPE CONFIRMED — WITH EXPANSION TO THE FULL
BOILER ACADEMY PRODUCTION SYSTEM" (2026-08-21), S1–S20.
**Owner acceptance:** NOT performed — deferred by design to the single
comprehensive acceptance campaign.

## Architecture

The setup adds four thin, tested layers on top of the accepted stack; no
existing pipeline, gate, schema or validation was modified.

```
owner ── scripts/boiler_academy.py (new: 4 creation modes, S6/S7)
              │  intake.json (+creation_mode, content_class, narration_policy…)
              ▼
   existing pipelines (boiler-lesson / boiler-social / animation)
              │
   lib/narration.py (S9)  ── voice policy: technical ⇒ owner recorded voice,
              │              explicit override only; NO engine fallback
              ▼
   tools/audio/chatterbox_tts.py (S1) ── subprocess boundary to the ISOLATED
              │                          runtime; offline; watermark kept;
              │                          honest capability failures
   lib/pronunciation.py (S2) ── canonical vs hidden-synthesis text; approved
              │                 aliases only; substitutions logged; leak checks
              ▼
   lib/scene_captions.py + lib/master_contract.py (S4)
        per-scene canonical captions (no cross-scene bleed, no orphans);
        MEASURED final-AAC contract with conservative correction loop
```

## Decisions

* **Chatterbox stays out of the accepted `.venv`** (S1): the adapter shells
  out to `D:/OpenMontageData/chatterbox/venv` with `HF_HUB_OFFLINE=1`; a
  missing runtime is a visible capability failure, never a fallback.
* **One authoritative pronunciation source** (S2):
  `config/boiler-academy-pronunciation.json` (Vaillant→Vaylant,
  Viessmann→Veesmuhn, Baxi→Backsee approved; Main / Worcester Bosch pending →
  stay canonical). The loader refuses maps that rewrite canonical spellings.
* **Modes are intake shapes, not new pipelines** (S6): recorded/hybrid →
  `boiler-lesson`; generated/audio-visual → `animation` with the
  `boiler-academy` playbook. Backward compatibility: `new --title --source
  --type` without `--mode` behaves exactly as before (proven by the untouched
  43-test operations suite).
* **Boundary-riding measurements do not pass** (S4): `verify_contract`
  applies a 0.05 dB true-peak guard, encoding the −1.5-exactly lesson from
  the Kokoro master.
* **Honest engine registry** (S3): Piper/Kokoro recorded as
  installed-and-REJECTED; Chatterbox as preferred EXPERIMENTAL, not
  production-approved; `synthesize()` for rejected engines raises
  `EngineNotWiredError` instead of quietly proceeding.

## Files

```
MOD  config/boiler-academy.yaml           creation modes, content classes, narration
                                          governance, chatterbox runtime, storage
                                          contract, generated defaults, copy_media
NEW  config/boiler-academy-pronunciation.json
NEW  lib/pronunciation.py                 S2 map layer (substitute/log/leak-check)
NEW  lib/narration.py                     S9 engine abstraction + S8 voice guard
NEW  lib/scene_captions.py                S4 per-scene captions, orphan merge,
                                          boundary contract, alias rejection
NEW  lib/master_contract.py               S4 measured final-AAC contract + loop
NEW  tools/audio/chatterbox_tts.py        S1 isolated-runtime adapter (check/synthesize)
MOD  scripts/boiler_academy.py            S6/S7 four modes; status shows mode; all
                                          hard guarantees kept (AST-tested)
NEW  tests/contracts/test_complete_production_system.py   33 tests (S19 matrix)
NEW  tests/contracts/test_complete_system_smoke.py        S5 end-to-end fixture smoke
NEW  docs/BOILER_ACADEMY_COMPLETE_PRODUCTION_SYSTEM.md    S17 owner guide
NEW  engineering/boiler-academy-complete-production-system/SETUP_IMPLEMENTATION_REPORT.md
```

## Backward compatibility

* Recorded mode: identical pipeline, playbook, intake core and printed
  handoff; new metadata fields are additive.
* `status`/`social` unchanged except `status` now labels creation modes.
* No schema, pipeline manifest, gate count or validation flag changed.
* No new dependencies in the accepted `.venv`.

## Test evidence (see final report for the run outputs)

* New: 33 contract tests + 1 deterministic end-to-end smoke — all pass.
* Existing Boiler Academy: operations 43 + owner-use corrections 14 — pass.
* Full repository suite + `git diff --check` — recorded in the final report.

## Remaining for the acceptance campaign

A. recorded technical lesson · B. generated non-technical video ·
C. audio + generated visuals · D. hybrid · E. Technical Social Distribution
from the approved technical parent — findings into one
`ACCEPTANCE_FINDINGS.md`, then ONE governed correction branch, then one
final verification. Technical validation flags stay PENDING until then;
Chatterbox stays experimental until then.
