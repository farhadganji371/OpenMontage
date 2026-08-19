# B10 correction — canonical subtitle position vs force_style alignment semantics

**Date:** 2026-08-19
**Branch:** `boiler-academy-workflow1` @ `f576df3` (= `main`). Nothing committed,
nothing pushed, upstream PR untouched.

## Root cause

`video_compose.SUBTITLE_POSITION_ALIGNMENT` mapped the canonical positions to
**ASS numpad** alignment values (`bottom-center: 2, center: 5, top-center: 8`),
but the ffmpeg subtitles/libass `force_style` path parses `Alignment` with
**SSA legacy** semantics — even though the SRT→ASS header ffmpeg generates is
`[V4+ Styles]` / `ScriptType: v4.00+` (verified by converting the real SRT and
reading the header). The two notations agree only on the bottom row, so the
original Rev 2A validation — a bottom-center production — rendered correctly and
the string-only assertions for the other two positions never caught it. The
defect surfaced on the first real `top-center` render (Boiler Academy Dry Run 0),
where the caption box landed middle-left.

## Proven alignment semantics (this ffmpeg/libass path)

Established empirically, not assumed: one cue burned per Alignment value 1–11
through the real tool path (`operation="burn_subtitles"` → subtitles filter →
force_style), ink bounding box measured with Pillow on a 1920×1080 white frame:

| Alignment | Renders | | Alignment | Renders |
|---|---|---|---|---|
| 1 | bottom-left | | 7 | top-right |
| 2 | **bottom-center** | | 8 | middle-left *(numpad said top-center)* |
| 3 | bottom-right | | 9 | middle-left |
| 4 | top-left | | 10 | **middle-center** *(numpad said 5)* |
| 5 | top-left *(numpad said middle-center)* | | 11 | middle-right |

Pure SSA: 1/2/3 = bottom L/C/R, +4 = top, +8 = middle; a 0 horizontal component
clamps left. Horizontal centres measured at cx≈958 (frame centre 960); vertical
bands top cy≈170 / middle cy≈539 / bottom cy≈908.

## Final canonical mapping

```python
SUBTITLE_POSITION_ALIGNMENT = {
    "bottom-center": 2,   # unchanged — same value in both notations
    "center": 10,         # was 5 (rendered top-left)
    "top-center": 6,      # was 8 (rendered middle-left)
}
```

The canonical abstraction is unchanged for users: `position: top-center |
center | bottom-center`, no ASS numbers needed. Native `alignment` overrides
remain the highest-precedence layer and are passed through verbatim — callers
supplying their own value supply an SSA value, now documented.

## Exact source correction

One tracked file changed for the fix itself: `tools/video/video_compose.py` —
the three-line mapping plus an evidence comment; version `0.2.0 → 0.2.1`.
Documentation updated per repository policy: `docs/COMPOSITION_CONTRACTS.md`
(mapping row now "Alignment 6 / 10 / 2 (SSA legacy)", new "Alignment semantics"
section) and `CHANGELOG.md` (new Unreleased entry with the compatibility note).

## Tests

`tests/contracts/test_subtitle_style_contract.py`: the position-map string
assertions updated to the SSA values, and a new pixel-verified placement suite
added (46 → **51** tests):

| Test | Proves |
|---|---|
| `test_canonical_position_renders_in_the_right_region[top-center]` | ink centred (cx within 960±60) in the **upper third** |
| `…[center]` | centred in the **middle third** |
| `…[bottom-center]` | centred in the **lower third** |
| `test_positions_are_mutually_distinguishable` | top < middle < bottom with >200 px separation between bands |
| `test_native_alignment_override_beats_canonical_position_in_pixels` | explicit `alignment: 1` + canonical `top-center` renders **bottom-left** — the override wins in pixels, not just in the string |

All render through the real burn path on programmatic ffmpeg fixtures; no
binary fixtures added. The pre-existing bottom-center placement tests
(`test_burn_places_canonical_bottom_captions_in_the_lower_band`,
`test_burn_does_not_overlap_the_centre_band`) still pass unchanged — legacy
bottom behaviour is visually identical.

## Compatibility

Repo-wide sweep for canonical subtitle positions: the only matches for
`position: center`/`top-center` are **cut transform positions** in two skill
docs (a different field, unaffected). Every `subtitles.position` user in the
repository (`million-billion-trillion` artifacts + checkpoints) declares
`bottom-center`, which is byte-identical in behaviour. **No caller relied on
the wrong placement.** The correction is user-visible only for anyone who had
adopted `top-center`/`center` and accepted the mis-render — none exists here.

## Dry Run 0 regression render (no native workaround)

`renders/dryrun0_final_b10.mp4` re-rendered from the same excerpt, same SRT,
same levelled audio, **canonical `position: "top-center"` only — the
`subtitle_style={"alignment": 6}` override removed**:

- navy caption box measured on the t=20 s frame: x 588–1332 (**cx=960**),
  y 34–88 (**cy=61**) — horizontally centred, top band ✓ matches the accepted
  corrected Dry Run 0 placement
- clear of the source's burned-in bottom captions ✓
- instructor's real voice preserved (same levelled track) ✓
- decode clean ✓ `final_review: pass` ✓
- routing counters: `_render_via_ffmpeg = 1, _remotion_render = 0` ✓
- source sha256 unchanged; source folder gained nothing ✓

## Validation

| Check | Result |
|---|---|
| Subtitle style contract | 51 passed |
| Subtitle style + margin + slideshow + video_compose QA | **110 passed** |
| Full repository suite | **1582 passed, 12 skipped, 0 failed** (+5 over 1577 — exactly the new pixel tests) |
| `git diff --check` | clean |

## State

Tracked modified: `tools/video/video_compose.py`, `docs/COMPOSITION_CONTRACTS.md`,
`CHANGELOG.md`, `tests/contracts/test_subtitle_style_contract.py`, plus the
earlier `lib/source_media_review.py` (D1/D2/B6). Untracked Workflow 1 files all
preserved. B3/B4/B5/B7/B8/B9, the 96 kHz AAC note, callout_render.py, new
directors, and Workflow 2 all untouched.

**B10: CLOSED.**
