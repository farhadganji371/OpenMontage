# Framing Director — Boiler Social Pipeline

Serves the **`framing`** stage (gate **G3**). Decides, per approved clip, how the
source geometry becomes the output geometry.

## Why this is not `clip-factory/scene-director`

It states "OpenMontage does not yet have first-class auto-reframe" — **stale**;
`auto_reframe` exists and is available. And it has no must-stay-visible rule, so
nothing there stops a crop from hiding the component being demonstrated.

---

## Target

Primary: **1080×1920, 9:16**. `YOUTUBE_SHORTS`, `INSTAGRAM_REELS` and `TIKTOK` are
all 1080×1920 in `lib/media_profiles.py` — one master serves all three.

The architecture supports 1:1 (`INSTAGRAM_FEED`), 4:5 (`auto_reframe`'s
`vertical_4_5`, or `compose_target`) and 16:9 passthrough. **Do not generate
variants nobody asked for.**

**Never stretch.** Aspect changes by cropping or padding only.

## Tier hierarchy — most-preserving first

| Tier | Method | Use when | Tooling |
|---|---|---|---|
| **1 — Intelligent subject tracking** | Face/subject-tracked crop that follows the speaker | Subject moves within the frame **and the tracking capability is genuinely available** | `auto_reframe` + `face_tracker` |
| **2 — Static safe crop** | Fixed crop window, verified against sampled frames | Subject stays put; everything essential sits inside the window | `auto_reframe` centre-crop, or `compose_target` `fit: "cover"` |
| **3 — Padded / blurred background** | Whole landscape frame inside the vertical canvas | Wide shots, screen recordings, multi-element demonstrations, or any clip where Tier 2 cannot be demonstrated safe | `compose_target` `fit: "pad"` |
| **4 — Preserve landscape** | Publish 16:9, or do not publish this clip | Nothing vertical is honest | — |

### Capability honesty is mandatory

**Check `face_tracker` availability before claiming Tier 1.**

```python
tracker = registry.get("face_tracker")
tier1_available = tracker is not None and tracker.get_status().value == "available"
```

`face_tracker` requires `mediapipe` + `opencv-python`. When they are absent it
reports `unavailable`, and `auto_reframe` **falls back to centre-crop silently** —
its own install text says so. That fallback is a Tier 2 static crop.

Therefore:

- If the tracker is unavailable, record **Tier 1 as unavailable with the reason**,
  and select Tier 2 or 3 on the evidence.
- **Never label a centre crop "intelligent reframe", "automatic tracking" or
  "smart reframe".** `reframe.mode` must say what actually happened.
- The setup is valid without tracking. Do not install a tracking dependency to
  make a nicer label possible; whether tracking is worth adding is a separate
  owner decision informed by real footage.

## Source already vertical

If the source is already portrait, **do not convert it**. Record
`mode: "native_portrait"` and pad only if the exact target geometry differs. A
landscape→vertical conversion applied to portrait source is a pointless quality
loss.

## Must never be cropped out

- faces necessary to the presentation
- measurement displays and gauges
- hands and tools required to understand the action
- the component being demonstrated
- essential on-screen labels
- source captions that still matter
- any safety information on screen

If a safe crop cannot be **demonstrated**, use Tier 3 padding. Padding is never a
failure — it is the honest answer when cropping would hide the teaching.

## Evidence for G3

Sample frames **from the clip's own window** — start, middle and end at minimum —
using `frame_sampler` with `strategy="timestamps"`. Judging from the first frame of
the lesson, or from the clip's opening frame alone, is not sufficient: the hands
and the component move.

Present, per clip: the sampled frames, the proposed crop bounds (or the padding
treatment), the tier chosen, and the explicit list of what the framing guarantees
stays visible.

## Record per clip

```jsonc
// scene_plan.metadata.boiler_social.framing[]
{
  "clip_id": "c01",
  "source_resolution": "1920x1080", "output_resolution": "1080x1920",
  "aspect_ratio": "9:16",
  "tier": 3,
  "mode": "padded" | "static_crop" | "face_tracked" | "native_portrait" | "landscape_kept",
  "reason": "face_tracker unavailable (mediapipe/opencv absent) — Tier 1 not reachable; wide studio shot with wall-mounted appliances, so a crop would remove context. Padded treatment chosen.",
  "tier1_available": false,
  "guaranteed_visible": ["instructor", "wall-mounted appliances", "source burned-in captions"],
  "evidence_frames": ["…", "…", "…"],
  "fit": "pad" | "cover"
}
```

## Gate G3

`human_approval_default: true`. The reviewer approves the tier, the crop or padding
treatment, and the guaranteed-visible list — against the sampled frames, not
against a description. A framing decision that cannot be shown cannot be approved.
