"""Boiler Academy Production Operations — operator entrypoint.

Three commands around the two existing production systems:

    python scripts/boiler_academy.py new      [--title … --source … --type …]
    python scripts/boiler_academy.py status   [<project-id>]
    python scripts/boiler_academy.py social   <lesson-project-id>

What this script does: STARTS projects, DISCOVERS state, TRACKS delivery,
PREPARES handoffs. What it does NOT do: run production. Stage logic lives in the
pipeline director skills and is executed by the production agent — reimplementing
it here would duplicate the pipelines.

Hard guarantees, enforced by tests:

* It never writes ``human_approved`` — approval stays on the governed agent path
  through ``lib.checkpoint.write_checkpoint``.
* It never modifies, copies or writes beside source footage. Sources are
  referenced by absolute path with a recorded hash.
* It never publishes anything externally and holds no credentials.
* It keeps no state of its own. Everything is derived from ``projects/<id>/`` —
  the same disk state Backlot reads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import yaml  # noqa: E402

from lib.checkpoint import init_project, read_checkpoint  # noqa: E402
from lib.paths import PROJECTS_DIR  # noqa: E402
from lib.pipeline_loader import load_pipeline  # noqa: E402

CONFIG_PATH = REPO_ROOT / "config" / "boiler-academy.yaml"
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".webm"}


# ---------------------------------------------------------------------------
# Config and small helpers
# ---------------------------------------------------------------------------

def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def slugify(title: str) -> str:
    """Kebab-case id, matching AGENT_GUIDE's project naming convention."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.strip().lower()).strip("-")
    return slug or "lesson"


def derive_project_id(title: str, cfg: dict, projects_dir: Path) -> tuple[str, str]:
    """Return (lesson_id, project_id), suffixing on collision."""
    lesson_id = slugify(title)
    prefix = cfg["project"]["prefix"]
    candidate = f"{prefix}{lesson_id}"
    n = 2
    while (projects_dir / candidate).exists():
        candidate = f"{prefix}{lesson_id}-{n}"
        n += 1
    return lesson_id, candidate


def probe_media(path: Path) -> dict[str, Any]:
    """Light ffprobe read for intake display only.

    Deliberately NOT a re-implementation of source_media_review — the ingest
    stage still does the authoritative probe. Read-only.
    """
    out: dict[str, Any] = {}
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode != 0:
            return out
        data = json.loads(proc.stdout)
        fmt = data.get("format", {})
        streams = data.get("streams", [])
        v = next((s for s in streams if s.get("codec_type") == "video"), {})
        a = next((s for s in streams if s.get("codec_type") == "audio"), None)
        out = {
            "duration_seconds": round(float(fmt.get("duration", 0) or 0), 2),
            "width": int(v.get("width") or 0),
            "height": int(v.get("height") or 0),
            "codec": v.get("codec_name", "unknown"),
            "has_audio": a is not None,
        }
    except Exception:
        pass
    return out


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds or 0)
    return f"{seconds // 60}m{seconds % 60:02d}s"


# ---------------------------------------------------------------------------
# Delivery pointer contract (OPS-4: pointers, never copies)
# ---------------------------------------------------------------------------

def build_delivery_record(
    *,
    deliverable_type: str,
    project_id: str,
    lesson_id: str,
    target: Path,
    project_dir: Path,
    approval_status: str,
    parent: Optional[dict] = None,
) -> dict[str, Any]:
    """A verifiable pointer to an existing file. The media is never copied."""
    try:
        rel = target.resolve().relative_to(project_dir.resolve())
        path_value, path_kind = str(rel).replace("\\", "/"), "project_relative"
    except ValueError:
        path_value, path_kind = str(target.resolve()), "absolute_external"

    spec = probe_media(target)
    return {
        "version": "1.0",
        "deliverable_type": deliverable_type,
        "project_id": project_id,
        "lesson_id": lesson_id,
        "canonical_path": path_value,
        "path_kind": path_kind,
        "sha256": sha256_file(target),
        "size_bytes": target.stat().st_size,
        "media_specification": spec,
        "approval_status": approval_status,
        "recorded_at": _now(),
        "parent": parent,
        "note": "Pointer record. The canonical media stays where production wrote it; "
                "this file is never a copy of it.",
    }


def verify_delivery_record(record: dict, project_dir: Path) -> dict[str, Any]:
    """Re-verify a pointer. A deliverable whose target moved or changed is
    reported stale/missing — never silently accepted."""
    raw = record.get("canonical_path", "")
    target = (project_dir / raw) if record.get("path_kind") == "project_relative" else Path(raw)
    if not target.exists():
        return {"state": "missing", "detail": f"target not found: {raw}", "path": str(target)}
    actual = sha256_file(target)
    if actual != record.get("sha256"):
        return {"state": "stale", "detail": "SHA-256 differs from the recorded deliverable",
                "path": str(target), "recorded": record.get("sha256"), "actual": actual}
    return {"state": "valid", "detail": "hash matches", "path": str(target)}


def write_delivery(project_dir: Path, record: dict, cfg: dict, *, social: bool = False) -> Path:
    key = "social_record" if social else "lesson_record"
    out = project_dir / cfg["delivery"][key]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2), encoding="utf-8")
    _write_manifest(project_dir, cfg)
    return out


def _write_manifest(project_dir: Path, cfg: dict) -> Path:
    """Plain-English index of what is deliverable and whether it verifies."""
    lines = ["# Delivery manifest", "",
             "Pointer records only — the canonical media stays where production wrote it.",
             f"Generated {_now()}", ""]
    found = False
    for key, label in (("lesson_record", "Lesson master"), ("social_record", "Social master")):
        rec_path = project_dir / cfg["delivery"][key]
        if not rec_path.exists():
            continue
        found = True
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        check = verify_delivery_record(rec, project_dir)
        spec = rec.get("media_specification") or {}
        lines += [
            f"## {label}", "",
            f"- **Status:** {check['state'].upper()} — {check['detail']}",
            f"- **Approval:** {rec.get('approval_status')}",
            f"- **Path ({rec.get('path_kind')}):** `{rec.get('canonical_path')}`",
            f"- **SHA-256:** `{rec.get('sha256')}`",
            f"- **Size:** {rec.get('size_bytes'):,} bytes",
            f"- **Spec:** {spec.get('width')}x{spec.get('height')} "
            f"{spec.get('codec')} {_fmt_duration(spec.get('duration_seconds', 0))}"
            f"{' with audio' if spec.get('has_audio') else ' (no audio)'}",
            f"- **Recorded:** {rec.get('recorded_at')}", "",
        ]
        if rec.get("parent"):
            p = rec["parent"]
            lines += [f"- **Parent lesson:** `{p.get('project_id')}` "
                      f"(sha256 `{str(p.get('master_sha256'))[:16]}…`)", ""]
    if not found:
        lines.append("_No deliverables recorded yet._")
    out = project_dir / cfg["delivery"]["manifest"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


# ---------------------------------------------------------------------------
# Project inspection (read-only; Backlot is the authority on presentation)
# ---------------------------------------------------------------------------

def _boiler_pipelines(cfg: dict) -> set[str]:
    return {cfg["project"]["lesson_pipeline"], cfg["project"]["social_pipeline"]}


def discover_projects(cfg: dict, projects_dir: Path) -> list[dict[str, Any]]:
    """Reuse Backlot's own project discovery. No database, no registry."""
    from backlot.state import list_projects
    wanted = _boiler_pipelines(cfg)
    prefix = cfg["project"]["prefix"]
    out = []
    for summary in list_projects(projects_dir):
        if summary.get("pipeline_type") in wanted or summary["project_id"].startswith(prefix):
            out.append(summary)
    return out


def gate_state(project_dir: Path, project_id: str, pipeline_type: str) -> dict[str, Any]:
    """Which gates are declared, and where the project stands against them."""
    try:
        manifest = load_pipeline(pipeline_type)
    except Exception:
        return {"gates": [], "final_approved": False}
    gates = [s["name"] for s in manifest["stages"] if s.get("human_approval_default")]
    states = {}
    for stage in gates:
        cp = read_checkpoint(project_dir.parent, project_id, stage)
        states[stage] = {
            "status": (cp or {}).get("status"),
            "human_approved": bool((cp or {}).get("human_approved")),
        }
    final = gates[-1] if gates else None
    final_ok = bool(final and states.get(final, {}).get("status") == "completed"
                    and states[final]["human_approved"])
    return {"gates": gates, "states": states, "final_gate": final, "final_approved": final_ok}


def delivery_status(project_dir: Path, cfg: dict) -> dict[str, Any]:
    for key in ("lesson_record", "social_record"):
        rec_path = project_dir / cfg["delivery"][key]
        if rec_path.exists():
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            check = verify_delivery_record(rec, project_dir)
            return {"present": True, "kind": key, "state": check["state"],
                    "detail": check["detail"], "record": rec}
    return {"present": False, "state": "none", "detail": "no deliverable recorded"}


def _validation_line(cfg: dict) -> str:
    v = cfg["validation"]
    return (f"Technical Lesson Validation: {v['technical_lesson_validation']}  ·  "
            f"Technical Social Validation: {v['technical_social_validation']}")


def _is_technical(intake: dict, cfg: dict) -> bool:
    key = (intake or {}).get("lesson_type_key")
    return bool(cfg["lesson_types"].get(key, {}).get("technical"))


def _read_intake(project_dir: Path) -> dict:
    p = project_dir / "artifacts" / "intake.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


# ---------------------------------------------------------------------------
# new
# ---------------------------------------------------------------------------

def _ask(prompt: str, *, required: bool = True, default: str = "") -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        try:
            value = input(f"{prompt}{suffix}: ").strip()
        except EOFError:
            value = ""
        if not value and default:
            return default
        if value or not required:
            return value
        print("  (required)")


def cmd_new(args, cfg: dict, projects_dir: Path) -> int:
    title = args.title or _ask("Lesson title")

    type_keys = list(cfg["lesson_types"])
    lesson_type_key = args.type
    if not lesson_type_key:
        print("\nLesson type:")
        for i, k in enumerate(type_keys, 1):
            print(f"  {i}. {k:<17} {cfg['lesson_types'][k]['label']}")
        raw = _ask("Choose 1-%d or name" % len(type_keys), default="general-training")
        lesson_type_key = type_keys[int(raw) - 1] if raw.isdigit() else raw
    if lesson_type_key not in cfg["lesson_types"]:
        print(f"ERROR: unknown lesson type {lesson_type_key!r}. "
              f"Choose from: {', '.join(type_keys)}")
        return 2

    sources = list(args.source or [])
    if not sources:
        print("\nSource footage (one path per line, blank line to finish):")
        while True:
            line = _ask("  source", required=False)
            if not line:
                break
            sources.append(line)
    if not sources:
        print("ERROR: at least one source footage path is required.")
        return 2

    # Validate sources. Never copied, never modified, never written beside.
    resolved: list[dict[str, Any]] = []
    for raw in sources:
        p = Path(raw).expanduser()
        if not p.exists():
            print(f"ERROR: source not found: {p}")
            return 2
        if p.suffix.lower() not in VIDEO_SUFFIXES:
            print(f"WARNING: {p.name} does not look like a video file — recording it anyway.")
        st = p.stat()
        resolved.append({
            "path": str(p.resolve()), "name": p.name,
            "sha256": sha256_file(p), "size_bytes": st.st_size, "mtime_ns": st.st_mtime_ns,
            "probe": probe_media(p),
        })
    if args.source_order == "mtime":
        resolved.sort(key=lambda r: r["mtime_ns"])

    lesson_id, project_id = derive_project_id(title, cfg, projects_dir)
    tcfg = cfg["lesson_types"][lesson_type_key]

    project_dir = init_project(
        project_id,
        title=title,
        pipeline_type=cfg["project"]["lesson_pipeline"],
        pipeline_dir=projects_dir,
        style_playbook=cfg["project"]["lesson_playbook"],
    )
    (project_dir / "approvals").mkdir(exist_ok=True)
    (project_dir / "delivery").mkdir(exist_ok=True)

    intake = {
        "version": "1.0",
        "record_type": "operator_intake",
        "note": "Operator intake for the production agent. NOT a governed artifact — "
                "the agent produces the schema-valid brief at the idea stage. Creative "
                "fields (hook, tone, key points) are deliberately absent here.",
        "created_at": _now(),
        "lesson_id": lesson_id,
        "project_id": project_id,
        "title": title,
        "lesson_type_key": lesson_type_key,
        "lesson_type": tcfg["lesson_type"],
        "structure_hint": tcfg["structure"],
        "technical": bool(tcfg["technical"]),
        "instructor": args.instructor or cfg["defaults"]["instructor"],
        "audience": cfg["defaults"]["audience"],
        "output_profile": cfg["defaults"]["lesson_output_profile"],
        "pipeline": cfg["project"]["lesson_pipeline"],
        "playbook": cfg["project"]["lesson_playbook"],
        "sources": resolved,
        "source_order": args.source_order,
        "manufacturer_topic": args.topic or None,
        "flame_context": args.flame or None,
        "instructor_notes": args.notes or None,
        "operator_notes": args.note or None,
        "validation": dict(cfg["validation"]),
        "source_policy": "read-only; referenced by absolute path, never copied or modified",
    }
    (project_dir / "artifacts").mkdir(exist_ok=True)
    (project_dir / "artifacts" / "intake.json").write_text(
        json.dumps(intake, indent=2), encoding="utf-8")
    _write_manifest(project_dir, cfg)

    total = sum((s["probe"].get("duration_seconds") or 0) for s in resolved)
    print("\n" + "=" * 68)
    print(f"  Lesson      {title}")
    print(f"  Project ID  {project_id}")
    print(f"  Directory   {project_dir}")
    print(f"  Sources     {len(resolved)} file(s), {_fmt_duration(total)} total")
    for s in resolved:
        pr = s["probe"]
        print(f"                - {s['name']}  {pr.get('width')}x{pr.get('height')} "
              f"{_fmt_duration(pr.get('duration_seconds', 0))}"
              f"{'' if pr.get('has_audio') else '  [NO AUDIO]'}")
    print(f"  Type        {lesson_type_key} ({tcfg['label']})")
    print(f"  Pipeline    {intake['pipeline']}")
    print(f"  {_validation_line(cfg)}")
    if _is_technical(intake, cfg):
        print(f"\n  !! {cfg['validation']['banner']}")
        print(f"     {' '.join(cfg['validation']['detail_lesson'].split())}")
    print("=" * 68)
    print("\nWatch progress:\n  python -m backlot open " + project_id)
    print("\nGive the production agent this one instruction:\n")
    print(f"  Run Boiler Academy Lesson Production for project {project_id}.\n")
    return 0


# ---------------------------------------------------------------------------
# status  (read-only)
# ---------------------------------------------------------------------------

def cmd_status(args, cfg: dict, projects_dir: Path) -> int:
    projects = discover_projects(cfg, projects_dir)
    if args.project_id:
        match = [p for p in projects if p["project_id"] == args.project_id]
        if not match:
            print(f"No Boiler Academy project found: {args.project_id}")
            return 1
        return _status_detail(match[0], cfg, projects_dir)

    if not projects:
        print("No Boiler Academy projects found under " + str(projects_dir))
        print(_validation_line(cfg))
        return 0

    lesson_pipe = cfg["project"]["lesson_pipeline"]
    rows = []
    for p in projects:
        pdir = projects_dir / p["project_id"]
        gates = gate_state(pdir, p["project_id"], p.get("pipeline_type") or "")
        dev = delivery_status(pdir, cfg)
        kind = "lesson" if p.get("pipeline_type") == lesson_pipe else "social"
        rows.append({
            "id": p["project_id"],
            "title": (p.get("title") or "")[:26],
            "kind": kind,
            "stage": p.get("active_stage") or ("complete" if gates["final_approved"] else "-"),
            "action": "ACTION REQUIRED" if p.get("awaiting_human") else "",
            "updated": datetime.fromtimestamp(p.get("last_activity") or 0).strftime("%Y-%m-%d %H:%M")
            if p.get("last_activity") else "-",
            "final": "final" if gates["final_approved"] else "in progress",
            "delivery": dev["state"],
        })

    w = {"id": max(10, *(len(r["id"]) for r in rows)),
         "title": max(5, *(len(r["title"]) for r in rows)),
         "stage": max(9, *(len(r["stage"]) for r in rows))}
    print(f"{'PROJECT':<{w['id']}}  {'TITLE':<{w['title']}}  {'TYPE':<6}  "
          f"{'STAGE':<{w['stage']}}  {'LESSON':<11}  {'DELIVERY':<8}  UPDATED             ACTION")
    print("-" * (w["id"] + w["title"] + w["stage"] + 58))
    for r in rows:
        print(f"{r['id']:<{w['id']}}  {r['title']:<{w['title']}}  {r['kind']:<6}  "
              f"{r['stage']:<{w['stage']}}  {r['final']:<11}  {r['delivery']:<8}  "
              f"{r['updated']:<19} {r['action']}")

    waiting = [r for r in rows if r["action"]]
    print()
    if waiting:
        print(f"{len(waiting)} project(s) awaiting your decision:")
        for r in waiting:
            print(f"  - {r['id']}  ({r['stage']})    python -m backlot open {r['id']}")
    else:
        print("Nothing is waiting on you.")
    print("\n" + _validation_line(cfg))
    return 0


def _status_detail(summary: dict, cfg: dict, projects_dir: Path) -> int:
    pid = summary["project_id"]
    pdir = projects_dir / pid
    pipeline_type = summary.get("pipeline_type") or ""
    gates = gate_state(pdir, pid, pipeline_type)
    dev = delivery_status(pdir, cfg)
    intake = _read_intake(pdir)

    print("=" * 68)
    print(f"  {summary.get('title')}   [{pid}]")
    print(f"  Pipeline    {pipeline_type}")
    print(f"  Directory   {pdir}")
    print("=" * 68)

    print("\nStages")
    for s in summary.get("stage_states", []):
        mark = {"completed": "x", "in_progress": ">", "awaiting_human": "!"}.get(s["status"], " ")
        gate = "  (GATE)" if s["name"] in gates["gates"] else ""
        print(f"  [{mark}] {s['name']:<18} {s['status'] or 'pending':<15}{gate}")

    print("\nGates")
    for g in gates["gates"]:
        st = gates["states"][g]
        state = st["status"] or "not reached"
        approved = " approved" if st["human_approved"] else ""
        print(f"  {g:<18} {state}{approved}")
    if summary.get("awaiting_human"):
        print(f"\n  ACTION REQUIRED — {summary.get('active_stage')} is awaiting your decision.")
        print("  Approve through the production agent; this CLI cannot record approvals.")

    print("\nDelivery")
    if dev["present"]:
        rec = dev["record"]
        print(f"  {dev['state'].upper()}: {dev['detail']}")
        print(f"  path    {rec.get('canonical_path')}  ({rec.get('path_kind')})")
        print(f"  sha256  {rec.get('sha256')}")
        if rec.get("parent"):
            print(f"  parent  {rec['parent'].get('project_id')}")
    else:
        print("  no deliverable recorded yet")

    sibling = f"{pid}{cfg['project']['social_suffix']}"
    if (projects_dir / sibling).exists():
        print(f"\nSocial project: {sibling}")
    elif pipeline_type == cfg["project"]["lesson_pipeline"]:
        print(f"\nSocial project: none yet"
              f"\n  python scripts/boiler_academy.py social {pid}")

    print("\nRenders: %d" % summary.get("render_count", 0))
    if intake and _is_technical(intake, cfg):
        print(f"\n!! {cfg['validation']['banner']}")
    print("\n" + _validation_line(cfg))
    print(f"\nBoard: python -m backlot open {pid}")
    return 0


# ---------------------------------------------------------------------------
# social
# ---------------------------------------------------------------------------

def _find_master(project_dir: Path) -> Optional[Path]:
    """Authoritative final master: the delivery pointer if present, else the
    newest render."""
    renders = sorted((project_dir / "renders").glob("*.mp4"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    return renders[0] if renders else None


def _collect_handoff(lesson_dir: Path) -> dict[str, Any]:
    """Build the parent contract from Workflow 1's real artifacts.

    Workflow 1 is frozen and writes no handoff file, so absent blocks are
    labelled absent rather than invented.
    """
    art = lesson_dir / "artifacts"
    fields: dict[str, Any] = {}

    transcripts = sorted(art.glob("transcripts/*_transcript.json"))
    fields["transcript"] = (
        {"state": "from_lesson_artifact", "path": str(transcripts[0].relative_to(lesson_dir)).replace("\\", "/"),
         "word_timestamps": True}
        if transcripts else
        {"state": "absent", "consequence": "no authoritative transcript — social extraction cannot proceed"}
    )

    srts = sorted(art.glob("captions/*.srt")) + sorted(art.glob("*.srt"))
    fields["subtitles"] = (
        {"state": "from_lesson_artifact", "path": str(srts[0].relative_to(lesson_dir)).replace("\\", "/")}
        if srts else {"state": "absent", "consequence": "captions will be regenerated from the transcript slice"}
    )

    scene_plan = art / "scene_plan.json"
    ba: dict[str, Any] = {}
    if scene_plan.exists():
        try:
            ba = (json.loads(scene_plan.read_text(encoding="utf-8"))
                  .get("metadata", {}).get("boiler_academy", {})) or {}
        except Exception:
            ba = {}
    for key, consequence in (
        ("chapters", "candidate windows fall back to transcript sentence boundaries + scene_detect"),
        ("key_moments", "no pre-identified measurement or safety windows"),
        ("candidate_hooks", "hooks must be found in the transcript under the extractive-only rule"),
        ("protected_segments", "protected_segment_screening = manual at social G2"),
    ):
        value = ba.get(key)
        fields[key] = ({"state": "from_lesson_artifact", "count": len(value)}
                       if value else {"state": "absent", "consequence": consequence})

    smr = art / "source_media_review.json"
    fields["source_provenance"] = (
        {"state": "from_lesson_artifact", "path": "artifacts/source_media_review.json"}
        if smr.exists() else {"state": "absent", "consequence": "source provenance not recorded upstream"}
    )
    return fields


def cmd_social(args, cfg: dict, projects_dir: Path) -> int:
    parent_id = args.project_id
    lesson_dir = projects_dir / parent_id
    if not lesson_dir.is_dir():
        print(f"ERROR: no such project: {parent_id}")
        return 1

    marker = lesson_dir / "project.json"
    pipeline_type = ""
    if marker.exists():
        pipeline_type = json.loads(marker.read_text(encoding="utf-8")).get("pipeline_type", "")
    if pipeline_type != cfg["project"]["lesson_pipeline"]:
        print(f"ERROR: {parent_id} is not a Lesson Production project "
              f"(pipeline_type={pipeline_type!r}).")
        return 1

    gates = gate_state(lesson_dir, parent_id, pipeline_type)
    if not gates["final_approved"]:
        final = gates["final_gate"]
        st = gates["states"].get(final, {})
        print(f"STOP: lesson {parent_id} is not approved and final.")
        print(f"  Final gate '{final}': status={st.get('status') or 'not reached'}, "
              f"human_approved={st.get('human_approved')}")
        print("  Social Distribution consumes an APPROVED lesson only. "
              "Complete the lesson's final gate first.")
        return 3

    master = _find_master(lesson_dir)
    if master is None:
        print(f"STOP: no master render found under {lesson_dir / 'renders'}.")
        return 3

    master_sha = sha256_file(master)

    # Immutability: if a delivery pointer exists, the master must still match it.
    dev = delivery_status(lesson_dir, cfg)
    if dev["present"]:
        rec = dev["record"]
        if dev["state"] != "valid":
            print(f"STOP: the recorded lesson deliverable is {dev['state'].upper()} — {dev['detail']}")
            print("  The approved master changed or moved. Re-verify the lesson before "
                  "creating social clips.")
            return 3
        if rec.get("sha256") != master_sha:
            print("STOP: master SHA-256 does not match the recorded deliverable.")
            print(f"  recorded {rec.get('sha256')}\n  actual   {master_sha}")
            return 3

    # Record the parent's delivery pointer now that finality is proven and the
    # master is hashed. Pointer only — the media is never copied.
    if not dev["present"]:
        rec = build_delivery_record(
            deliverable_type="lesson_master",
            project_id=parent_id,
            lesson_id=_read_intake(lesson_dir).get("lesson_id", parent_id),
            target=master, project_dir=lesson_dir,
            approval_status=f"final ({gates['final_gate']} approved)",
        )
        write_delivery(lesson_dir, rec, cfg)
        print(f"Recorded lesson deliverable pointer: {cfg['delivery']['lesson_record']}")

    handoff_fields = _collect_handoff(lesson_dir)
    if handoff_fields["transcript"]["state"] == "absent":
        print("STOP: no authoritative transcript found in the lesson project.")
        print("  Social Distribution never re-transcribes an approved lesson.")
        return 3

    intake = _read_intake(lesson_dir)
    social_id = f"{parent_id}{cfg['project']['social_suffix']}"
    social_dir = init_project(
        social_id,
        title=f"{json.loads(marker.read_text(encoding='utf-8')).get('title', parent_id)} — social clips",
        pipeline_type=cfg["project"]["social_pipeline"],
        pipeline_dir=projects_dir,
        style_playbook=cfg["project"]["social_playbook"],
    )
    (social_dir / "approvals").mkdir(exist_ok=True)
    (social_dir / "delivery").mkdir(exist_ok=True)
    (social_dir / "artifacts").mkdir(exist_ok=True)

    handoff = {
        "version": "1.0",
        "constructed_by": "boiler_academy.py social — built from lesson artifacts; "
                          "Lesson Production was not modified",
        "created_at": _now(),
        "parent": {
            "project_id": parent_id,
            "lesson_id": intake.get("lesson_id", parent_id),
            "title": json.loads(marker.read_text(encoding="utf-8")).get("title"),
            "master_path": str(master.resolve()),
            "master_sha256": master_sha,
            "master_size_bytes": master.stat().st_size,
            "media_specification": probe_media(master),
            "state": "computed_at_intake",
            "final_gate": gates["final_gate"],
            "final_approved": True,
        },
        "fields": handoff_fields,
        "absent_fields": [k for k, v in handoff_fields.items() if v.get("state") == "absent"],
        "protected_segment_screening":
            "automatic" if handoff_fields["protected_segments"]["state"] != "absent" else "manual",
        "retranscription": "forbidden — the lesson transcript is authoritative",
        "platforms": cfg["defaults"]["social_platforms"],
        "output_profile": cfg["defaults"]["social_output_profile"],
        "validation": dict(cfg["validation"]),
    }
    (social_dir / "artifacts" / "workflow2_input.json").write_text(
        json.dumps(handoff, indent=2), encoding="utf-8")
    _write_manifest(social_dir, cfg)

    print("\n" + "=" * 68)
    print(f"  Social project   {social_id}")
    print(f"  Directory        {social_dir}")
    print(f"  Parent lesson    {parent_id}  (final gate '{gates['final_gate']}' approved)")
    print(f"  Parent master    {master.name}")
    print(f"  Parent SHA-256   {master_sha}")
    print(f"  Transcript       {handoff_fields['transcript'].get('path')}  (authoritative, never re-transcribed)")
    print(f"  Screening        {handoff['protected_segment_screening']}")
    if handoff["absent_fields"]:
        print(f"  Absent fields    {', '.join(handoff['absent_fields'])}")
        for k in handoff["absent_fields"]:
            print(f"                     - {k}: {handoff_fields[k]['consequence']}")
    print(f"  {_validation_line(cfg)}")
    if _is_technical(intake, cfg):
        print(f"\n  !! {cfg['validation']['banner']}")
        print(f"     {' '.join(cfg['validation']['detail_social'].split())}")
    print("=" * 68)
    print("\nWatch progress:\n  python -m backlot open " + social_id)
    print("\nGive the production agent this one instruction:\n")
    print(f"  Run Boiler Academy Social Distribution for project {social_id}.\n")
    return 0


# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="boiler_academy",
        description="Boiler Academy Production Operations — start, track and hand off "
                    "productions. Does not run production; the agent does that.")
    p.add_argument("--projects-dir", default=None, help="override the projects root")
    sub = p.add_subparsers(dest="command", required=True)

    n = sub.add_parser("new", help="create a Lesson Production project")
    n.add_argument("--title")
    n.add_argument("--source", action="append", help="source footage path (repeatable)")
    n.add_argument("--type", dest="type", help="technical | general-training | talking-head | "
                                               "platform-update | mixed")
    n.add_argument("--instructor")
    n.add_argument("--topic", help="manufacturer or topic")
    n.add_argument("--flame", help="F.L.A.M.E. context, if applicable")
    n.add_argument("--notes", help="known technical facts / callout notes (provenance source)")
    n.add_argument("--note", help="general operator note")
    n.add_argument("--source-order", choices=["given", "mtime"], default="given")

    s = sub.add_parser("status", help="show Boiler Academy projects (read-only)")
    s.add_argument("project_id", nargs="?")

    so = sub.add_parser("social", help="create a Social Distribution project from an approved lesson")
    so.add_argument("project_id")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config()
    projects_dir = Path(args.projects_dir).resolve() if args.projects_dir else PROJECTS_DIR
    projects_dir.mkdir(parents=True, exist_ok=True)
    if args.command == "new":
        return cmd_new(args, cfg, projects_dir)
    if args.command == "status":
        return cmd_status(args, cfg, projects_dir)
    if args.command == "social":
        return cmd_social(args, cfg, projects_dir)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
