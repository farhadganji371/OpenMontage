"""Contract tests for Boiler Academy Production Operations.

The operations layer starts, discovers, tracks and hands off. It must never
execute production, never approve a gate, and never touch source footage. These
tests hold it to that.

Media is generated programmatically with ffmpeg; no binary fixtures.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import boiler_academy as ops  # noqa: E402
from lib.checkpoint import write_checkpoint  # noqa: E402
from lib.pipeline_loader import load_pipeline  # noqa: E402

CFG = ops.load_config()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_video(path: Path, seconds=2, size="1280x720", colour="navy") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", f"color=c={colour}:s={size}:d={seconds}:r=30",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, check=True,
    )
    return path


@pytest.fixture
def workspace(tmp_path):
    return {"projects": tmp_path / "projects", "src": tmp_path / "src"}


def _new(workspace, title="Test Lesson", type_="general-training", sources=None):
    src = sources or [_make_video(workspace["src"] / "raw.mp4")]
    argv = ["--projects-dir", str(workspace["projects"]), "new",
            "--title", title, "--type", type_]
    for s in src:
        argv += ["--source", str(s)]
    return ops.main(argv), src


def _approve_all_stages(projects_dir: Path, project_id: str) -> Path:
    """FIXTURE: the agent's post-approval writes, through the governed path.

    Not a real owner approval — temp-directory scaffolding that lets the social
    handoff be exercised.
    """
    manifest = load_pipeline("boiler-lesson")
    canon = {
        "idea": ("brief", {"version": "1.0", "title": "Fixture", "hook": "h.",
                           "key_points": ["a"], "tone": "clear", "style": "boiler-academy",
                           "target_platform": "youtube", "target_duration_seconds": 60}),
        "compose": ("render_report", {"version": "1.0", "outputs": [
            {"path": "renders/final.mp4", "format": "mp4",
             "resolution": "1280x720", "duration_seconds": 2.0}]}),
        "publish": ("publish_log", {"version": "1.0", "entries": [
            {"platform": "local", "status": "exported",
             "timestamp": "2026-08-20T00:00:00+00:00"}]}),
    }
    gated = {s["name"] for s in manifest["stages"] if s.get("human_approval_default")}
    pdir = projects_dir / project_id
    master = _make_video(pdir / "renders" / "final.mp4")
    tdir = pdir / "artifacts" / "transcripts"
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "raw_transcript.json").write_text(json.dumps(
        {"segments": [{"start": 0.0, "end": 1.0, "text": "Fixture."}],
         "word_timestamps": [{"word": "Fixture.", "start": 0.0, "end": 1.0}]}), encoding="utf-8")
    for stage in manifest["stages"]:
        name = stage["name"]
        arts = {}
        if name in canon:
            key, payload = canon[name]
            arts[key] = payload
        write_checkpoint(pipeline_dir=projects_dir, project_id=project_id, stage=name,
                         status="completed", artifacts=arts, pipeline_type="boiler-lesson",
                         style_playbook="boiler-academy",
                         human_approval_required=name in gated, human_approved=name in gated)
    return master


# ---------------------------------------------------------------------------
# Lesson id / project id
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("title", "expected"), [
    ("Condensate Blockage Diagnosis", "condensate-blockage-diagnosis"),
    ("F.L.A.M.E. Method", "f-l-a-m-e-method"),
    ("  Spaces   &  Symbols!  ", "spaces-symbols"),
])
def test_lesson_id_is_kebab_case(title, expected):
    assert ops.slugify(title) == expected


def test_project_id_takes_the_configured_prefix(tmp_path):
    lesson_id, project_id = ops.derive_project_id("Test Lesson", CFG, tmp_path)
    assert lesson_id == "test-lesson"
    assert project_id == CFG["project"]["prefix"] + "test-lesson"


def test_project_id_suffixes_on_collision(tmp_path):
    (tmp_path / (CFG["project"]["prefix"] + "test-lesson")).mkdir(parents=True)
    _, project_id = ops.derive_project_id("Test Lesson", CFG, tmp_path)
    assert project_id.endswith("-2")


# ---------------------------------------------------------------------------
# new
# ---------------------------------------------------------------------------

def test_new_creates_a_boiler_lesson_project(workspace):
    rc, _ = _new(workspace)
    assert rc == 0
    pdir = workspace["projects"] / "ba-test-lesson"
    marker = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
    assert marker["pipeline_type"] == "boiler-lesson"
    assert (pdir / "approvals").is_dir()
    assert (pdir / "delivery").is_dir()
    assert (pdir / "artifacts" / "intake.json").is_file()


@pytest.mark.parametrize("label", ["technical", "general-training", "talking-head",
                                   "platform-update", "mixed"])
def test_every_lesson_type_routes_to_one_pipeline(workspace, label):
    """Five operator labels, one pipeline. Never five pipelines."""
    rc, _ = _new(workspace, title=f"Lesson {label}", type_=label)
    assert rc == 0
    pdir = workspace["projects"] / f"ba-lesson-{label}"
    marker = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
    assert marker["pipeline_type"] == "boiler-lesson"
    intake = json.loads((pdir / "artifacts" / "intake.json").read_text(encoding="utf-8"))
    assert intake["lesson_type_key"] == label


def test_unknown_lesson_type_is_refused(workspace):
    rc, _ = _new(workspace, type_="not-a-type")
    assert rc == 2


def test_missing_source_is_refused(workspace, tmp_path):
    rc = ops.main(["--projects-dir", str(workspace["projects"]), "new",
                   "--title", "X", "--type", "mixed",
                   "--source", str(tmp_path / "nope.mp4")])
    assert rc == 2


def test_source_is_referenced_not_copied(workspace):
    """Source footage is read-only input. It is never copied into the project."""
    rc, src = _new(workspace)
    assert rc == 0
    pdir = workspace["projects"] / "ba-test-lesson"
    assert not list(pdir.rglob("*.mp4")), "no source media may be copied into the project"
    intake = json.loads((pdir / "artifacts" / "intake.json").read_text(encoding="utf-8"))
    assert intake["sources"][0]["path"] == str(src[0].resolve())
    assert intake["sources"][0]["sha256"]


def test_source_file_is_unmodified_and_nothing_written_beside_it(workspace):
    src = _make_video(workspace["src"] / "raw.mp4")
    before = (ops.sha256_file(src), src.stat().st_size, src.stat().st_mtime_ns)
    listing_before = sorted(p.name for p in src.parent.iterdir())
    _new(workspace, sources=[src])
    after = (ops.sha256_file(src), src.stat().st_size, src.stat().st_mtime_ns)
    assert after == before
    assert sorted(p.name for p in src.parent.iterdir()) == listing_before


def test_new_does_not_write_any_checkpoint(workspace):
    """The CLI starts projects; the agent runs them."""
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    assert not list(pdir.glob("checkpoint_*.json"))


def test_intake_is_not_a_governed_artifact(workspace):
    """It must not fabricate creative fields the agent decides at `idea`."""
    _new(workspace)
    intake = json.loads(
        (workspace["projects"] / "ba-test-lesson" / "artifacts" / "intake.json")
        .read_text(encoding="utf-8"))
    assert intake["record_type"] == "operator_intake"
    for creative in ("hook", "key_points", "tone"):
        assert creative not in intake


# ---------------------------------------------------------------------------
# Approval safety
# ---------------------------------------------------------------------------

def test_cli_never_writes_human_approved(workspace):
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    for f in pdir.rglob("*.json"):
        assert "human_approved" not in f.read_text(encoding="utf-8"), f


def test_cli_source_never_writes_approval_state():
    """Reading `human_approved` is required (social must refuse an unapproved
    parent). WRITING it must be impossible.

    Uses the AST rather than pattern matching, so an f-string that merely
    *displays* the value is not mistaken for an assignment.
    """
    import ast

    src = (REPO_ROOT / "scripts" / "boiler_academy.py").read_text(encoding="utf-8")
    tree = ast.parse(src)

    offences = []
    for node in ast.walk(tree):
        # human_approved=... passed to any call
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "human_approved":
                    offences.append(f"keyword arg at line {node.lineno}")
        # human_approved = ...
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "human_approved":
                    offences.append(f"assignment at line {node.lineno}")
        # {"human_approved": <anything but a read of the same key}
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "human_approved":
                    reads = [n for n in ast.walk(v)
                             if isinstance(n, ast.Constant) and n.value == "human_approved"]
                    if not reads:
                        offences.append(f"literal dict write at line {node.lineno}")
    assert not offences, f"CLI must never write approval state: {offences}"

    # write_checkpoint must never be imported or called. (The docstring names it
    # when explaining where approval DOES live, so a substring check would fire
    # on documentation.)
    imported = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                for a in n.names if a.name == "write_checkpoint"]
    called = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
              and getattr(n.func, "id", getattr(n.func, "attr", None)) == "write_checkpoint"]
    assert not imported, "CLI must not import write_checkpoint"
    assert not called, "CLI must not call write_checkpoint"


def test_cli_source_has_no_external_posting_path():
    src = (REPO_ROOT / "scripts" / "boiler_academy.py").read_text(encoding="utf-8")
    for forbidden in ("requests.", "urllib.request", "http://", "https://",
                      "api_key", "oauth", "upload"):
        assert forbidden not in src, f"CLI must hold no external path: {forbidden}"


def test_status_is_read_only(workspace):
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    before = {p: p.stat().st_mtime_ns for p in sorted(pdir.rglob("*")) if p.is_file()}
    ops.main(["--projects-dir", str(workspace["projects"]), "status"])
    after = {p: p.stat().st_mtime_ns for p in sorted(pdir.rglob("*")) if p.is_file()}
    assert after == before, "status must not mutate project state"


# ---------------------------------------------------------------------------
# status / discovery
# ---------------------------------------------------------------------------

def test_status_discovers_boiler_projects(workspace, capsys):
    _new(workspace, title="Alpha Lesson")
    rc = ops.main(["--projects-dir", str(workspace["projects"]), "status"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "ba-alpha-lesson" in out


def test_status_surfaces_awaiting_human(workspace, capsys):
    _new(workspace, title="Gate Lesson")
    write_checkpoint(pipeline_dir=workspace["projects"], project_id="ba-gate-lesson",
                     stage="idea", status="awaiting_human",
                     artifacts={"brief": {"version": "1.0", "title": "t", "hook": "h.",
                                          "key_points": ["a"], "tone": "clear",
                                          "style": "boiler-academy", "target_platform": "youtube",
                                          "target_duration_seconds": 60}},
                     pipeline_type="boiler-lesson", style_playbook="boiler-academy",
                     human_approval_required=True)
    ops.main(["--projects-dir", str(workspace["projects"]), "status"])
    out = capsys.readouterr().out
    assert "ACTION REQUIRED" in out
    assert "awaiting your decision" in out


def test_status_shows_validation_flags(workspace, capsys):
    _new(workspace)
    ops.main(["--projects-dir", str(workspace["projects"]), "status"])
    out = capsys.readouterr().out
    assert "Technical Lesson Validation: PENDING" in out
    assert "Technical Social Validation: PENDING" in out


def test_status_survives_a_fresh_process(workspace):
    """No CLI-side state: everything is re-derived from disk."""
    _new(workspace, title="Resume Lesson")
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "boiler_academy.py"),
         "--projects-dir", str(workspace["projects"]), "status"],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=180)
    assert proc.returncode == 0, proc.stderr
    assert "ba-resume-lesson" in proc.stdout


# ---------------------------------------------------------------------------
# Delivery pointer contract
# ---------------------------------------------------------------------------

def test_delivery_record_points_and_does_not_copy(workspace):
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    master = _make_video(pdir / "renders" / "final.mp4")
    rec = ops.build_delivery_record(deliverable_type="lesson_master", project_id="ba-test-lesson",
                                    lesson_id="test-lesson", target=master, project_dir=pdir,
                                    approval_status="final")
    ops.write_delivery(pdir, rec, CFG)
    assert rec["canonical_path"] == "renders/final.mp4"
    assert rec["path_kind"] == "project_relative"
    assert rec["sha256"] and rec["size_bytes"] > 0
    assert not (pdir / "delivery" / "final.mp4").exists(), "delivery must not copy media"


def test_delivery_record_verifies_valid(workspace):
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    master = _make_video(pdir / "renders" / "final.mp4")
    rec = ops.build_delivery_record(deliverable_type="lesson_master", project_id="p",
                                    lesson_id="l", target=master, project_dir=pdir,
                                    approval_status="final")
    assert ops.verify_delivery_record(rec, pdir)["state"] == "valid"


def test_delivery_record_goes_stale_when_the_target_changes(workspace):
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    master = _make_video(pdir / "renders" / "final.mp4")
    rec = ops.build_delivery_record(deliverable_type="lesson_master", project_id="p",
                                    lesson_id="l", target=master, project_dir=pdir,
                                    approval_status="final")
    _make_video(master, seconds=3, colour="red")     # different bytes
    check = ops.verify_delivery_record(rec, pdir)
    assert check["state"] == "stale"
    assert check["recorded"] != check["actual"]


def test_delivery_record_reports_missing_target(workspace):
    _new(workspace)
    pdir = workspace["projects"] / "ba-test-lesson"
    master = _make_video(pdir / "renders" / "final.mp4")
    rec = ops.build_delivery_record(deliverable_type="lesson_master", project_id="p",
                                    lesson_id="l", target=master, project_dir=pdir,
                                    approval_status="final")
    master.unlink()
    assert ops.verify_delivery_record(rec, pdir)["state"] == "missing"


# ---------------------------------------------------------------------------
# social handoff
# ---------------------------------------------------------------------------

def test_social_refuses_an_unapproved_parent(workspace, capsys):
    _new(workspace, title="Unapproved Lesson")
    rc = ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-unapproved-lesson"])
    out = capsys.readouterr().out
    assert rc == 3
    assert "not approved and final" in out
    assert not (workspace["projects"] / "ba-unapproved-lesson-social").exists()


def test_social_refuses_a_non_lesson_project(workspace, capsys):
    _new(workspace, title="Some Lesson")
    ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-some-lesson"])
    capsys.readouterr()
    rc = ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-nope"])
    assert rc == 1


def test_social_creates_the_project_from_an_approved_parent(workspace, capsys):
    _new(workspace, title="Approved Lesson")
    _approve_all_stages(workspace["projects"], "ba-approved-lesson")
    rc = ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-approved-lesson"])
    capsys.readouterr()
    assert rc == 0
    sdir = workspace["projects"] / "ba-approved-lesson-social"
    marker = json.loads((sdir / "project.json").read_text(encoding="utf-8"))
    assert marker["pipeline_type"] == "boiler-social"
    handoff = json.loads((sdir / "artifacts" / "workflow2_input.json").read_text(encoding="utf-8"))
    assert handoff["parent"]["project_id"] == "ba-approved-lesson"
    assert len(handoff["parent"]["master_sha256"]) == 64
    assert handoff["parent"]["final_approved"] is True


def test_social_reuses_the_authoritative_transcript(workspace, capsys):
    _new(workspace, title="Transcript Lesson")
    _approve_all_stages(workspace["projects"], "ba-transcript-lesson")
    ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-transcript-lesson"])
    capsys.readouterr()
    handoff = json.loads(
        (workspace["projects"] / "ba-transcript-lesson-social" / "artifacts" /
         "workflow2_input.json").read_text(encoding="utf-8"))
    assert handoff["fields"]["transcript"]["state"] == "from_lesson_artifact"
    assert handoff["retranscription"].startswith("forbidden")


def test_social_marks_absent_fields_explicitly(workspace, capsys):
    _new(workspace, title="Absent Lesson")
    _approve_all_stages(workspace["projects"], "ba-absent-lesson")
    ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-absent-lesson"])
    capsys.readouterr()
    handoff = json.loads(
        (workspace["projects"] / "ba-absent-lesson-social" / "artifacts" /
         "workflow2_input.json").read_text(encoding="utf-8"))
    assert "protected_segments" in handoff["absent_fields"]
    assert handoff["protected_segment_screening"] == "manual"
    for key in handoff["absent_fields"]:
        assert handoff["fields"][key]["consequence"], f"{key} must state its consequence"


def test_social_leaves_the_parent_untouched(workspace, capsys):
    _new(workspace, title="Immutable Lesson")
    master = _approve_all_stages(workspace["projects"], "ba-immutable-lesson")
    before = (ops.sha256_file(master), master.stat().st_size)
    ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-immutable-lesson"])
    capsys.readouterr()
    assert (ops.sha256_file(master), master.stat().st_size) == before


def test_social_stops_when_the_parent_master_changed(workspace, capsys):
    _new(workspace, title="Changed Lesson")
    master = _approve_all_stages(workspace["projects"], "ba-changed-lesson")
    ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-changed-lesson"])
    capsys.readouterr()
    import shutil
    shutil.rmtree(workspace["projects"] / "ba-changed-lesson-social")
    _make_video(master, seconds=3, colour="red")      # the approved master is replaced
    rc = ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-changed-lesson"])
    out = capsys.readouterr().out
    assert rc == 3
    assert "STALE" in out or "does not match" in out
    assert not (workspace["projects"] / "ba-changed-lesson-social").exists()


# ---------------------------------------------------------------------------
# Validation flags stay manual
# ---------------------------------------------------------------------------

def test_validation_flags_are_pending_and_owner_controlled():
    cfg = yaml.safe_load((REPO_ROOT / "config" / "boiler-academy.yaml").read_text(encoding="utf-8"))
    assert cfg["validation"]["technical_lesson_validation"] == "PENDING"
    assert cfg["validation"]["technical_social_validation"] == "PENDING"


def test_cli_never_writes_validated(workspace):
    """A successful production is not evidence of technical validation."""
    src = (REPO_ROOT / "scripts" / "boiler_academy.py").read_text(encoding="utf-8")
    assert "VALIDATED" not in src
    _new(workspace, type_="technical")
    cfg_after = yaml.safe_load(
        (REPO_ROOT / "config" / "boiler-academy.yaml").read_text(encoding="utf-8"))
    assert cfg_after["validation"]["technical_lesson_validation"] == "PENDING"


def test_technical_lesson_shows_the_pending_banner(workspace, capsys):
    _new(workspace, title="Tech Lesson", type_="technical")
    out = capsys.readouterr().out
    assert CFG["validation"]["banner"] in out


def test_non_technical_lesson_shows_no_banner(workspace, capsys):
    _new(workspace, title="Welcome Update", type_="platform-update")
    out = capsys.readouterr().out
    assert CFG["validation"]["banner"] not in out


# ---------------------------------------------------------------------------
# Backlot compatibility (no browser automation needed)
# ---------------------------------------------------------------------------

def test_backlot_discovers_a_new_lesson_project(workspace):
    from backlot.state import list_projects
    _new(workspace, title="Board Lesson")
    found = [p for p in list_projects(workspace["projects"])
             if p["project_id"] == "ba-board-lesson"]
    assert found, "Backlot must discover the project with no code change"
    assert found[0]["pipeline_type"] == "boiler-lesson"


def test_backlot_renders_both_pipeline_rails(workspace, capsys):
    from backlot.state import load_board_state
    _new(workspace, title="Rail Lesson")
    _approve_all_stages(workspace["projects"], "ba-rail-lesson")
    ops.main(["--projects-dir", str(workspace["projects"]), "social", "ba-rail-lesson"])
    capsys.readouterr()

    lesson = load_board_state(workspace["projects"] / "ba-rail-lesson")
    social = load_board_state(workspace["projects"] / "ba-rail-lesson-social")
    assert lesson["pipeline"]["pipeline_type"] == "boiler-lesson"
    assert social["pipeline"]["pipeline_type"] == "boiler-social"
    assert len(load_pipeline("boiler-lesson")["stages"]) == len(
        [s for s in lesson["stages"] if not s.get("undeclared")])
    assert len(load_pipeline("boiler-social")["stages"]) == len(
        [s for s in social["stages"] if not s.get("undeclared")])


def test_backlot_has_no_mutation_endpoint():
    """OPS-1: Backlot stays read-only. No approval endpoint."""
    server = (REPO_ROOT / "backlot" / "server.py").read_text(encoding="utf-8")
    assert "do_POST" not in server
    assert "human_approved" not in server
