# Boiler Academy — Complete Production System

Owner guide. One page: what the system makes, how you start it, where
everything lives, and which rules protect you.

> **Status: final owner acceptance is PENDING.** The system is built and
> automatically validated, but the one comprehensive acceptance campaign
> (recorded technical lesson, generated video, audio+visuals, hybrid, and
> Technical Social Distribution) has not run yet. Nothing here claims it has.

## What the system can produce

Finished, captioned, loudness-verified MP4 masters — lessons, promos and
social clips — through governed pipelines that stop at every human gate and
never publish anything externally.

## The four creation modes

Start every production the same way:

```bash
python scripts/boiler_academy.py new
```

You'll be asked one question first:

```
Creation method:

  1. Recorded footage
  2. Generated video
  3. Audio + generated visuals
  4. Hybrid (footage + designed support layers)
```

then only what that mode needs. Non-interactive forms:

```bash
# 1. Recorded footage (the accepted Lesson Production path; unchanged)
python scripts/boiler_academy.py new --title "Baxi service walkthrough" \
    --type technical --source "D:\...\MyRecording.mp4"

# 2. Generated video (no footage; $0 baseline — Remotion + FFmpeg, no paid video)
python scripts/boiler_academy.py new --mode generated --title "Series promo" \
    --class non-technical-promo --idea "announce the new training series"

# 3. Audio + generated visuals (your audio is read-only and never regenerated)
python scripts/boiler_academy.py new --mode audio-visual --title "Intro over my voiceover" \
    --class non-technical-promo --audio "D:\...\my_voiceover.wav"

# 4. Hybrid (your footage as the spine + bounded designed graphics)
python scripts/boiler_academy.py new --mode hybrid --title "Vaillant strip-down" \
    --type mixed --source "D:\...\Recording.mp4"
```

Every project records: `creation_mode`, `pipeline_type`, `content_class`,
`technical_or_nontechnical`, `source_policy`, `narration_policy`.

## Where things live

| What | Where |
|---|---|
| Software | `C:\Users\farha\OpenMontage` |
| Projects (logical) | `C:\Users\farha\OpenMontage\projects` |
| Projects (physical) | `D:\OpenMontageData\projects` (junction) |
| Your source library | `D:\OneDrive\Farhad Business Hub\02 Boiler Academy\Source Videos` |
| Model caches (physical) | `D:\OpenMontageData\cache\huggingface` |
| Chatterbox (runtime + models + your voice reference) | `D:\OpenMontageData\chatterbox` |
| Final master | `projects\<id>\renders\` — always |
| Delivery records | `projects\<id>\delivery\` — **pointers, never copies** (`copy_media: false`) |

Your source files are referenced by absolute path with a recorded hash. They
are never copied, modified, or written beside.

## Voice and narration rules

* **Technical teaching = your real recorded voice.** A synthetic voice on
  technical content requires your explicit override, recorded verbatim in the
  project (`--technical-synthetic-override "reason"`). Without it, synthesis
  is refused — loudly, not silently.
* **Non-technical promos** may use approved local synthetic narration.
* Engine record (honest, from real evaluations): Piper — rejected for the
  promo (prosody). Kokoro — rejected (overall impression). **Chatterbox** —
  your cloned voice, current preferred *experimental* engine; local, offline,
  keeps the AI-audio watermark; **not production-approved until the
  acceptance campaign passes**. Engines never fall back to one another.

## Pronunciation map

`config/boiler-academy-pronunciation.json` — your approved decisions:

| Visible everywhere | Spoken (hidden TTS input only) |
|---|---|
| Vaillant | Vaylant |
| Viessmann | Veesmuhn |
| Baxi | Backsee |

Scripts, captions, storyboards and delivery records always show the proper
spellings; only the synthesis engine sees the aliases, and every substitution
is logged. Pending names (Main, Worcester Bosch) stay canonical everywhere.

## Technical-content safety

The system never invents manufacturer facts, internal components, wiring,
measurements, safety procedures, test readings, fault states or repair
sequences. Technical factual material must come from you or a recorded
provenance source. Generated mode does **not** relax this.

## Watching and deciding

```bash
python scripts/boiler_academy.py status            # everything, at a glance
python scripts/boiler_academy.py status <project>  # one project in detail
python -m backlot open <project>                   # read-only board (port 4750)
```

Backlot is read-only: it can never approve, change or publish anything.
Approvals happen only through the production agent at the human gates; the
CLI cannot record an approval either.

## Social clips

```bash
python scripts/boiler_academy.py social <approved-lesson-project>
```

Only an **approved, final** lesson can hand off to Social Distribution — an
unapproved parent is refused with the reason.

## Audio you can trust

Every final master must measure, on the encoded file itself: **48 kHz AAC,
≈ −16 LUFS integrated, true peak ≤ −1.5 dBTP**. A failing encode is corrected
conservatively and re-measured; compliance is never assumed from the filter
chain.

## After a restart

Nothing is lost: all state is on disk under `projects\<id>\`. Run
`status` — it reads the real checkpoints, shows exactly which stage each
project is at, and flags `ACTION REQUIRED` where a decision awaits you. The
agent resumes from the same disk state and cannot skip or fake a completed
stage (checkpoint writes are validated and read back).

## What never goes into Git

Project data, renders, model weights, caches, your source recordings, and
the Chatterbox/Kokoro/Piper environments. Git holds code, configuration,
schemas, docs and tests only.

## Still pending

* The **one comprehensive acceptance campaign** (five productions, findings
  collected in a single `ACCEPTANCE_FINDINGS.md`, then one governed
  correction pass).
* Technical Lesson Validation and Technical Social Validation — flags stay
  `PENDING` until the campaign proves them on real technical footage.
* Chatterbox promotion from "experimental" — only after acceptance passes.
