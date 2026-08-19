"""Contract tests for the Boiler Academy social clip pipeline (Workflow 2).

Workflow 2 consumes an APPROVED Workflow 1 lesson as immutable input. The rules
that keep it honest are testable without any real technical footage:

* the parent lesson is identified by hash and never modified;
* the approved transcript is authoritative — the pipeline never re-transcribes;
* hooks are verbatim instructor wording or clearly-labelled editorial titles,
  never fabricated quotes;
* an intelligent reframe is claimed only when the tracking capability is
  genuinely available, and a centre crop is never dressed up as tracking;
* protected-segment interactions follow the stated table;
* platforms whose media profiles agree share one master render.

Media is generated programmatically with ffmpeg; no binary fixtures.
"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from lib import checkpoint as cp  # noqa: E402
from lib.pipeline_loader import load_pipeline  # noqa: E402
from lib.media_profiles import get_profile  # noqa: E402

MANIFEST = load_pipeline("boiler-social")
SKILLS = REPO_ROOT / "skills"
STAGE_NAMES = [s["name"] for s in MANIFEST["stages"]]
GATES = {"intake": "G1", "selection": "G2", "framing": "G3", "publish": "G4"}


# ---------------------------------------------------------------------------
# Pipeline shape and governance
# ---------------------------------------------------------------------------

def test_stage_order_is_the_designed_sequence():
    assert STAGE_NAMES == [
        "idea", "intake", "candidates", "selection", "framing",
        "assets", "edit", "compose", "qa", "publish",
    ]


def test_exactly_four_human_gates():
    gated = [s["name"] for s in MANIFEST["stages"] if s.get("human_approval_default")]
    assert gated == ["intake", "selection", "framing", "publish"], gated


@pytest.mark.parametrize("stage", sorted(GATES))
def test_gate_is_resolvable_by_checkpoint(stage):
    assert cp._stage_requires_approval("boiler-social", stage) is True


def test_idea_stage_is_not_gated():
    """The brief is cheap to revise; the first human decision is which lesson."""
    assert cp._stage_requires_approval("boiler-social", "idea") is False


def test_every_referenced_skill_exists():
    refs = set(MANIFEST.get("required_skills", []))
    refs |= {s["skill"] for s in MANIFEST["stages"] if s.get("skill")}
    refs.add(MANIFEST["orchestration"]["skill"])
    missing = [r for r in sorted(refs) if not (SKILLS / f"{r}.md").is_file()]
    assert not missing, f"missing skill files: {missing}"


def test_publish_reuses_clip_factory_director():
    """Do not duplicate publish behaviour — clip-factory's already fits."""
    publish = next(s for s in MANIFEST["stages"] if s["name"] == "publish")
    assert publish["skill"] == "pipelines/clip-factory/publish-director"


# ---------------------------------------------------------------------------
# No re-transcription — the approved transcript is authoritative
# ---------------------------------------------------------------------------

def test_transcriber_appears_nowhere_in_the_manifest():
    """Re-transcribing an approved lesson would drift from the text it was
    approved against, and every hook provenance would point at a transcript
    nobody approved."""
    tools = set()
    for stage in MANIFEST["stages"]:
        for key in ("tools_available", "required_tools", "optional_tools"):
            tools |= set(stage.get(key, []))
    assert "transcriber" not in tools, "boiler-social must never re-transcribe"


def test_intake_director_states_the_authoritative_transcript_rule():
    body = (SKILLS / "pipelines/boiler-social/intake-director.md").read_text(encoding="utf-8")
    assert "Never re-transcribe" in body
    assert "authoritative" in body.lower()


# ---------------------------------------------------------------------------
# Immutable parent contract
# ---------------------------------------------------------------------------

def _make_clip(path: Path, seconds=2, size="1280x720") -> Path:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", f"color=c=navy:s={size}:d={seconds}:r=30",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, check=True,
    )
    return path


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_parent_hash_detects_a_substituted_lesson(tmp_path):
    """The parent hash is the anchor for every clip's provenance. If the
    approved lesson is replaced mid-batch, every downstream approval is void
    and the change must be detectable."""
    parent = _make_clip(tmp_path / "lesson.mp4")
    approved = _sha256(parent)

    # A different render of the "same" lesson — longer, so genuinely different bytes.
    _make_clip(tmp_path / "lesson.mp4", seconds=3)
    assert _sha256(parent) != approved, "substitution must change the hash"


def test_reading_a_parent_does_not_modify_it(tmp_path):
    parent = _make_clip(tmp_path / "lesson.mp4")
    before = (_sha256(parent), parent.stat().st_size, parent.stat().st_mtime_ns)
    parent.read_bytes()          # what intake does: hash and probe
    subprocess.run(["ffprobe", "-v", "error", "-show_format", str(parent)],
                   capture_output=True, check=True)
    after = (_sha256(parent), parent.stat().st_size, parent.stat().st_mtime_ns)
    assert before == after


def test_intake_records_handoff_field_states():
    """Missing Workflow 1 data must be labelled absent, never invented."""
    body = (SKILLS / "pipelines/boiler-social/intake-director.md").read_text(encoding="utf-8")
    for state in ("from_workflow1_artifact", "computed_at_intake", "absent"):
        assert state in body
    assert "protected_segment_screening" in body


# ---------------------------------------------------------------------------
# Hook policy
# ---------------------------------------------------------------------------

TRANSCRIPT = (
    "Many engineers learn fault-finding the hard way. They go to the jobs, feel "
    "under pressure, guess a part, hope it works. The goal is to teach you how to think. "
    "A blocked condensate can cause a lockout."
)


def _is_extractive(text: str, transcript: str = TRANSCRIPT) -> bool:
    """An extractive hook must be a verbatim substring of the transcript."""
    return text.strip().strip('"') in transcript


@pytest.mark.parametrize("hook", [
    "Many engineers learn fault-finding the hard way.",
    "The goal is to teach you how to think.",
    "A blocked condensate can cause a lockout.",
])
def test_genuine_extractive_hooks_verify(hook):
    assert _is_extractive(hook)


@pytest.mark.parametrize(("bad", "why"), [
    ("Boiler Academy guarantees a first-time fix.", "invented claim"),
    ("Many engineers learn fault-finding the hard way and it costs them money.", "merged fragments"),
    ("The goal is to teach you to think properly.", "cleaned-up wording"),
    ("A blocked condensate causes a lockout.", "certainty strengthened from 'can cause'"),
    ("Engineers often learn fault-finding the hard way.", "paraphrase"),
])
def test_fabricated_quotes_are_rejected(bad, why):
    assert not _is_extractive(bad), f"should have been rejected: {why}"


def test_certainty_inflation_is_caught_specifically():
    """'can cause' -> 'causes' is the subtle one: every word is real, the claim
    is not."""
    hedged = "A blocked condensate can cause a lockout."
    inflated = "A blocked condensate causes a lockout."
    assert _is_extractive(hedged)
    assert not _is_extractive(inflated)


def test_hook_types_are_declared_in_the_candidate_director():
    body = (SKILLS / "pipelines/boiler-social/candidate-director.md").read_text(encoding="utf-8")
    assert "extractive" in body and "editorial" in body
    assert "PROHIBITED" in body
    assert "never in quotation marks" in body.lower()


# ---------------------------------------------------------------------------
# Self-containment
# ---------------------------------------------------------------------------
# A clip must stand alone. These are the five checks from the candidate
# director, expressed as the code would apply them. The real dry run exercised
# them for effect: three of five initial windows failed on sentence-boundary and
# completion checks before the windowing was corrected to snap on word
# timestamps.

_PRONOUN_START = re.compile(r"^(this|that|it|they|these|those|he|she)\b", re.I)


def _self_containment(excerpt: str, *, warning_split: bool = False,
                      misleading: bool = False) -> dict:
    checks = {
        "starts_after_required_context": not excerpt[:1].isupper(),
        "ends_before_completion": not excerpt.rstrip().endswith((".", "?", "!")),
        "warning_separated_from_instruction": warning_split,
        "unresolved_reference": bool(_PRONOUN_START.match(excerpt.strip())),
        "misleading_in_isolation": misleading,
    }
    return {"checks": checks, "passed": not any(checks.values())}


def test_complete_unit_passes_self_containment():
    ok = _self_containment("The goal is to teach you how to think. "
                           "This method gives you structure to follow on site.")
    assert ok["passed"], ok["checks"]


def test_window_starting_mid_sentence_is_rejected():
    """The exact failure the dry run hit: whisper segment boundaries are not
    sentence boundaries."""
    r = _self_containment("engineers learn fault-finding the hard way. They guess a part.")
    assert not r["passed"]
    assert r["checks"]["starts_after_required_context"]


def test_window_ending_mid_thought_is_rejected():
    r = _self_containment("The goal is to teach you how to think. And the method")
    assert not r["passed"]
    assert r["checks"]["ends_before_completion"]


def test_unresolved_opening_reference_is_rejected():
    r = _self_containment("That stands for Fault Identification and Logical Analysis.")
    assert not r["passed"]
    assert r["checks"]["unresolved_reference"]


def test_warning_separated_from_its_instruction_is_rejected():
    """Never separable, whatever the duration pressure."""
    r = _self_containment("Then you open the valve and take the reading.",
                          warning_split=True)
    assert not r["passed"]
    assert r["checks"]["warning_separated_from_instruction"]


def test_misleading_in_isolation_is_rejected():
    r = _self_containment("So the pressure reads twenty-one millibar.", misleading=True)
    assert not r["passed"]
    assert r["checks"]["misleading_in_isolation"]


def test_all_five_checks_are_documented_in_the_director():
    body = (SKILLS / "pipelines/boiler-social/candidate-director.md").read_text(encoding="utf-8")
    for check in ("starts_after_required_context", "ends_before_completion",
                  "warning_separated_from_instruction", "unresolved_reference",
                  "misleading_in_isolation"):
        assert check in body, check


# ---------------------------------------------------------------------------
# Reframing capability honesty
# ---------------------------------------------------------------------------

TRACKING_LABELS = ("face_tracked", "intelligent", "smart_reframe", "automatic tracking")


def _select_tier(tier1_available: bool, safe_crop_demonstrated: bool) -> tuple[int, str]:
    """The hierarchy from the framing director, expressed as the code would."""
    if tier1_available:
        return 1, "face_tracked"
    if safe_crop_demonstrated:
        return 2, "static_crop"
    return 3, "padded"


def test_tier1_requires_genuine_capability():
    assert _select_tier(True, True) == (1, "face_tracked")


def test_without_tracking_a_centre_crop_is_never_called_tracking():
    tier, mode = _select_tier(False, True)
    assert tier == 2 and mode == "static_crop"
    assert mode not in TRACKING_LABELS[:1] and "track" not in mode


def test_without_a_safe_crop_the_fallback_is_padding():
    assert _select_tier(False, False) == (3, "padded")


def test_framing_director_gates_tier1_on_capability():
    body = (SKILLS / "pipelines/boiler-social/framing-director.md").read_text(encoding="utf-8")
    assert "face_tracker" in body
    assert "unavailable" in body
    needle = "never label a centre crop"
    assert needle in body.lower()


def test_manifest_framing_stage_requires_frame_evidence():
    framing = next(s for s in MANIFEST["stages"] if s["name"] == "framing")
    assert "frame_sampler" in framing.get("required_tools", [])


# ---------------------------------------------------------------------------
# Protected-segment interaction table
# ---------------------------------------------------------------------------

def _interaction(clip: tuple[float, float], seg: tuple[float, float]) -> str:
    cs, ce = clip
    ss, se = seg
    if ce <= ss or cs >= se:
        return "none"
    if cs <= ss and ce >= se:
        return "fully_contained"
    if cs >= ss and ce <= se:
        return "inside"
    return "partial_overlap"


def _admissible(interaction: str, human_decision: str | None = None) -> bool:
    if interaction in ("none", "fully_contained"):
        return True
    if interaction == "inside":
        return True          # allowed but always flagged
    return human_decision in ("extend", "exclude")


@pytest.mark.parametrize(("clip", "seg", "expected"), [
    ((0, 10), (20, 30), "none"),
    ((0, 40), (10, 30), "fully_contained"),
    ((15, 25), (10, 30), "inside"),
    ((0, 20), (10, 30), "partial_overlap"),
    ((20, 40), (10, 30), "partial_overlap"),
])
def test_protected_segment_interaction_classification(clip, seg, expected):
    assert _interaction(clip, seg) == expected


def test_partial_overlap_is_rejected_without_a_human_decision():
    """A half-shown measurement is the misleading case the policy exists for."""
    assert _admissible("partial_overlap") is False
    assert _admissible("partial_overlap", "extend") is True
    assert _admissible("partial_overlap", "exclude") is True


def test_fully_contained_is_admissible_and_must_stay_unaltered():
    assert _admissible("fully_contained") is True
    body = (SKILLS / "pipelines/boiler-social/candidate-director.md").read_text(encoding="utf-8")
    assert "full length, unaltered" in body
    assert "Speed change inside a protected segment" in body


# ---------------------------------------------------------------------------
# One master render for platforms whose profiles agree
# ---------------------------------------------------------------------------

def test_shorts_reels_tiktok_share_one_geometry():
    profiles = [get_profile(n) for n in ("youtube_shorts", "instagram_reels", "tiktok")]
    geoms = {(p.width, p.height) for p in profiles}
    assert geoms == {(1080, 1920)}, geoms


def test_single_master_policy_is_documented():
    body = (SKILLS / "pipelines/boiler-social/compose-director.md").read_text(encoding="utf-8")
    assert "byte-identical" in body


# ---------------------------------------------------------------------------
# Playbook: brand tokens real, unresolved items still unresolved
# ---------------------------------------------------------------------------

def test_social_playbook_keeps_the_real_brand_tokens():
    pb = yaml.safe_load((REPO_ROOT / "styles/boiler-academy-social.yaml").read_text(encoding="utf-8"))
    palette = pb["visual_language"]["color_palette"]
    assert "#002147" in palette["primary"]
    assert "#FF4500" in palette["accent"]


def test_social_playbook_does_not_resolve_the_open_brand_items():
    pb = yaml.safe_load((REPO_ROOT / "styles/boiler-academy-social.yaml").read_text(encoding="utf-8"))
    unresolved = [r for r in pb["quality_rules"] if r.startswith("UNRESOLVED")]
    assert len(unresolved) == 5, unresolved


def test_no_music_or_synthetic_voice_anywhere():
    pb = yaml.safe_load((REPO_ROOT / "styles/boiler-academy-social.yaml").read_text(encoding="utf-8"))
    assert pb["audio"]["music_volume"] == 0.0
    assert "never synthesised" in pb["audio"]["voice_style"] or "instructor's own" in pb["audio"]["voice_style"]


# ---------------------------------------------------------------------------
# Policy documents
# ---------------------------------------------------------------------------

def test_social_skill_keeps_meaning_training_first():
    body = (REPO_ROOT / "skills/creative/social-distribution.md").read_text(encoding="utf-8")
    assert "technical-training.md" in body
    assert re.search(r"pacing is distribution-first", body, re.I)
    assert "Change technical meaning" in body


def test_cta_policy_is_constrained():
    body = (REPO_ROOT / "skills/creative/social-distribution.md").read_text(encoding="utf-8")
    assert "never interrupt an explanation" in body.lower()
    assert "protected segment" in body.lower()
