"""Source media review helper.

Standardizes inspection of user-supplied media files so pipelines stop
reinventing partial checks. Uses existing analysis tools (audio_probe,
frame_sampler, scene_detect, transcriber) to produce a normalized
source_media_review artifact.

The contract: if user-supplied media exists, source_media_review is
REQUIRED before the first planning stage that depends on creative
assumptions. Never claim a file was reviewed unless a real probe ran.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


# Media type detection by extension
_VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".avi", ".mkv", ".m4v"})
_AUDIO_EXTENSIONS = frozenset({".mp3", ".wav", ".aac", ".flac", ".ogg", ".m4a", ".opus"})
_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".svg"})


def detect_media_type(path: Path) -> Optional[str]:
    """Classify a file as video, audio, or image by extension."""
    ext = path.suffix.lower()
    if ext in _VIDEO_EXTENSIONS:
        return "video"
    if ext in _AUDIO_EXTENSIONS:
        return "audio"
    if ext in _IMAGE_EXTENSIONS:
        return "image"
    return None


def _source_review_id(path: Path) -> str:
    """Deterministic, collision-safe identifier for a reviewed source file.

    `<stem>_<sha1(absolute path)[:10]>` keeps the association human-readable via
    the stem while the path hash separates identically-named files from
    different directories inside a shared workspace.
    """
    digest = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:10]
    return f"{path.stem}_{digest}"


def _ffprobe_json(path: Path) -> Optional[dict[str, Any]]:
    """Run ffprobe once and return the parsed format/streams payload.

    Returns None when ffprobe is unavailable or the probe fails. Shared by the
    video and audio probes so this module keeps a single ffprobe parser.
    """
    try:
        import subprocess
        cmd = [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            logger.warning("ffprobe returned %s for %s", proc.returncode, path)
            return None
        return json.loads(proc.stdout)
    except Exception as e:
        logger.warning("ffprobe failed for %s: %s", path, e)
        return None


def _safe_number(value: Any, cast, default):
    """Cast a probe field, falling back to `default` on missing/garbage input."""
    try:
        return cast(value)
    except (TypeError, ValueError):
        return default


def _probe_video(
    path: Path, tool_registry: Any, frames_root: Optional[Path] = None
) -> dict[str, Any]:
    """Probe a video file.

    ffprobe is AUTHORITATIVE for video: it is the only probe here that reports
    the video stream (width, height, fps, codec) and whether an audio stream is
    present at all. `audio_probe` is audio-centric — it returns no resolution
    and no frame rate — so it is used only to *complement* the ffprobe result
    and may never overwrite a field ffprobe established.

    Source media is READ-ONLY input: this function must not create, modify or
    delete anything beneath the source file's parent directory. Representative
    frames are written under `frames_root` (the caller's project workspace);
    when no workspace is available, frame extraction is skipped with an
    explicit warning rather than writing beside the source.
    """
    result: dict[str, Any] = {"technical_probe": {}, "representative_frames": [], "quality_risks": []}

    probe_data = _ffprobe_json(path)
    if probe_data is not None:
        fmt = probe_data.get("format", {})
        streams = probe_data.get("streams", [])
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        width = _safe_number(video_stream.get("width"), int, 0)
        height = _safe_number(video_stream.get("height"), int, 0)
        has_audio = audio_stream is not None
        audio_stream = audio_stream or {}

        technical_probe: dict[str, Any] = {
            "duration_seconds": _safe_number(fmt.get("duration"), float, 0.0),
            "width": width,
            "height": height,
            "resolution": f"{width}x{height}" if width and height else "unknown",
            # Prefer avg_frame_rate: on variable-frame-rate phone captures
            # r_frame_rate reports the container tick (e.g. 120/1) while
            # avg_frame_rate reflects the real cadence (~30). F-3.
            "fps": _parse_fps(video_stream.get("avg_frame_rate")
                              or video_stream.get("r_frame_rate", "0/1")),
            "codec": video_stream.get("codec_name", "unknown"),
            "has_audio": has_audio,
            "audio_codec": audio_stream.get("codec_name", "") if has_audio else "",
            "sample_rate": _safe_number(audio_stream.get("sample_rate"), int, 0),
            "channels": _safe_number(audio_stream.get("channels"), int, 0),
            "file_size_bytes": _safe_number(fmt.get("size"), int, 0),
            "bitrate_kbps": round(_safe_number(fmt.get("bit_rate"), int, 0) / 1000, 1),
        }
        if not video_stream:
            result["quality_risks"].append(
                "No video stream found — file may be audio-only or corrupt"
            )
        result["technical_probe"] = technical_probe

        # Complementary audio detail. setdefault means it can only ADD keys;
        # it can never overwrite a field ffprobe already established.
        try:
            audio_probe = tool_registry.get("audio_probe") if tool_registry else None
            if audio_probe and has_audio:
                probe_result = audio_probe.execute({"input_path": str(path)})
                if probe_result.success and isinstance(probe_result.data, dict):
                    for key, value in probe_result.data.items():
                        technical_probe.setdefault(key, value)
        except Exception as e:
            logger.warning("audio_probe (complementary) failed for %s: %s", path, e)
    else:
        # ffprobe unavailable — fall back to audio_probe so a duration is still
        # recorded, but say plainly that video metadata could not be determined
        # rather than presenting audio-shaped data as a video probe.
        result["quality_risks"].append(
            "Could not probe video metadata (ffprobe unavailable or failed) — "
            "resolution, frame rate and codec are unknown"
        )
        try:
            audio_probe = tool_registry.get("audio_probe") if tool_registry else None
            if audio_probe:
                probe_result = audio_probe.execute({"input_path": str(path)})
                if probe_result.success and isinstance(probe_result.data, dict):
                    result["technical_probe"] = dict(probe_result.data)
        except Exception as e:
            logger.warning("audio_probe fallback failed for %s: %s", path, e)

    # Sample frames. `strategy` is REQUIRED by frame_sampler's input schema;
    # omitting it raised KeyError('strategy'), which was swallowed and left
    # representative_frames silently empty. "timestamps" is the strategy this
    # call has always supplied data for.
    #
    # Frames go to the project workspace, NEVER beside the source: raw source
    # media directories (often synced archives) are read-only input.
    try:
        frame_sampler = tool_registry.get("frame_sampler") if tool_registry else None
        if frame_sampler:
            if frames_root is None:
                result["quality_risks"].append(
                    "Frame sampling skipped: no project workspace provided "
                    "(context['project_dir']) — refusing to write beside the source media"
                )
            else:
                frames_dir = Path(frames_root) / _source_review_id(path)
                try:
                    frames_dir.mkdir(parents=True, exist_ok=True)
                except OSError as e:
                    frames_dir = None
                    result["quality_risks"].append(
                        f"Frame sampling skipped: workspace not writable ({e}) — "
                        "refusing to fall back to the source directory"
                    )
                if frames_dir is not None:
                    duration = result["technical_probe"].get("duration_seconds", 0)
                    timestamps = _sample_timestamps(duration, count=4)
                    sample_result = frame_sampler.execute({
                        "input_path": str(path),
                        "strategy": "timestamps",
                        "timestamps": timestamps,
                        "output_dir": str(frames_dir),
                    })
                    if sample_result.success:
                        # frame_sampler returns data["frames"] = [{path, timestamp_seconds, index}].
                        # The artifact schema wants a list of path strings.
                        frames = (sample_result.data or {}).get("frames", [])
                        result["representative_frames"] = [
                            f["path"] for f in frames if isinstance(f, dict) and f.get("path")
                        ]
                        if not result["representative_frames"]:
                            result["quality_risks"].append(
                                "Frame sampling returned no frames — no representative frames available"
                            )
                    else:
                        result["quality_risks"].append(
                            f"Frame sampling failed: {sample_result.error}"
                        )
    except Exception as e:
        logger.warning("frame_sampler failed for %s: %s", path, e)
        result["quality_risks"].append(f"Frame sampling failed: {e}")

    # Quality risk assessment — now based on the real video dimensions.
    probe = result["technical_probe"]
    if probe:
        w = probe.get("width", 0)
        h = probe.get("height", 0)
        if w and h and (w < 720 or h < 480):
            result["quality_risks"].append(
                f"Low resolution ({w}x{h}) — may appear pixelated in final output"
            )
        if probe.get("channels", 0) == 1:
            result["quality_risks"].append("Mono audio — consider if stereo output is expected")
        if 0 < probe.get("duration_seconds", 0) < 3:
            result["quality_risks"].append("Very short clip (<3s) — limited usability")

    return result


def _probe_audio(path: Path, tool_registry: Any) -> dict[str, Any]:
    """Probe an audio file using audio_probe."""
    result: dict[str, Any] = {"technical_probe": {}, "quality_risks": []}

    try:
        audio_probe = tool_registry.get("audio_probe")
        if audio_probe:
            probe_result = audio_probe.execute({"input_path": str(path)})
            if probe_result.success:
                result["technical_probe"] = probe_result.data
    except Exception as e:
        logger.warning("audio_probe failed for %s: %s", path, e)

    # Fallback ffprobe
    if not result["technical_probe"]:
        probe_data = _ffprobe_json(path)
        if probe_data is None:
            result["quality_risks"].append("Could not probe audio")
        else:
            fmt = probe_data.get("format", {})
            stream = next(
                (st for st in probe_data.get("streams", []) if st.get("codec_type") == "audio"),
                {},
            )
            result["technical_probe"] = {
                "duration_seconds": _safe_number(fmt.get("duration"), float, 0.0),
                "audio_codec": stream.get("codec_name", "unknown"),
                "sample_rate": _safe_number(stream.get("sample_rate"), int, 0),
                "channels": _safe_number(stream.get("channels"), int, 0),
                "file_size_bytes": _safe_number(fmt.get("size"), int, 0),
                "bitrate_kbps": round(_safe_number(fmt.get("bit_rate"), int, 0) / 1000, 1),
            }

    return result


def _probe_image(path: Path) -> dict[str, Any]:
    """Probe an image file for basic metadata."""
    result: dict[str, Any] = {"technical_probe": {}, "quality_risks": []}

    try:
        from PIL import Image
        img = Image.open(path)
        w, h = img.size
        result["technical_probe"] = {
            "resolution": f"{w}x{h}",
            "file_size_bytes": path.stat().st_size,
            "codec": img.format or "unknown",
        }
        if w < 640 or h < 480:
            result["quality_risks"].append(f"Low resolution ({w}x{h}) — may need upscaling")
    except ImportError:
        # PIL not available — use file size as minimal probe
        result["technical_probe"] = {
            "file_size_bytes": path.stat().st_size,
        }
    except Exception as e:
        result["quality_risks"].append(f"Could not probe image: {e}")

    return result


def _transcribe_if_available(
    path: Path, media_type: str, tool_registry: Any,
    workspace_dir: Optional[Path] = None,
) -> Optional[str]:
    """Attempt transcription for video/audio files.

    Never writes beneath the source media's parent directory: the transcript
    side-file goes to the project workspace or a temp dir.
    """
    if media_type not in ("video", "audio"):
        return None

    try:
        transcriber = tool_registry.get("transcriber")
        if transcriber and transcriber.get_status().value == "available":
            # The transcriber writes a `<stem>_transcript.json` side-file to its
            # output_dir, which DEFAULTS to the input file's parent — mutating
            # the source media directory. Route it to the workspace when one is
            # available, otherwise to a throwaway temp dir; the summary below is
            # built from the returned data either way.
            if workspace_dir is not None:
                side_dir = Path(workspace_dir) / "source_review_transcripts" / _source_review_id(path)
            else:
                side_dir = Path(tempfile.mkdtemp(prefix="openmontage_smr_"))
            result = transcriber.execute({
                "input_path": str(path),
                "output_dir": str(side_dir),
            })
            if result.success:
                text = result.data.get("text", "")
                if text:
                    # Return summary, not full transcript
                    words = text.split()
                    if len(words) > 100:
                        return f"{' '.join(words[:100])}... ({len(words)} words total)"
                    return text
    except Exception as e:
        logger.warning("Transcription failed for %s: %s", path, e)

    return None


def review_source_media(
    files: list[Path],
    context: dict[str, Any],
    tool_registry: Any = None,
) -> dict[str, Any]:
    """Review user-supplied media files and produce a source_media_review artifact.

    Args:
        files: Paths to user-supplied media files.
        context: Dict with optional keys like 'pipeline_type', 'project_dir'.
            'project_dir' is the project workspace root; generated evidence
            (representative frames, transcript side-files) is written beneath
            `<project_dir>/artifacts/`. Without it, frame extraction is
            SKIPPED with an explicit quality-risk warning — the source media
            directory is never written to.
        tool_registry: The tool registry instance (for accessing analysis tools).

    Returns:
        Schema-valid source_media_review artifact dict.

    Must never claim a file was reviewed unless a real probe/sampling/transcription ran.
    """
    if tool_registry is None:
        try:
            from tools.tool_registry import registry
            registry.ensure_discovered()
            tool_registry = registry
        except Exception:
            pass

    # Generated analysis evidence (frames, transcript side-files) is written
    # under the project workspace — `context["project_dir"]`, the documented
    # optional key. Source media directories are READ-ONLY input: nothing is
    # ever created, modified or deleted beneath a source file's parent as a
    # side effect of review.
    project_dir = context.get("project_dir") if isinstance(context, dict) else None
    workspace_dir: Optional[Path] = None
    frames_root: Optional[Path] = None
    if project_dir:
        workspace_dir = Path(project_dir) / "artifacts"
        frames_root = workspace_dir / "source_review_frames"

    reviewed_files: list[dict[str, Any]] = []
    all_implications: list[str] = []
    summaries: list[str] = []

    for file_path in files:
        media_type = detect_media_type(file_path)
        if media_type is None:
            logger.warning("Skipping unrecognized file type: %s", file_path)
            continue

        if not file_path.exists():
            logger.warning("File does not exist: %s", file_path)
            continue

        entry: dict[str, Any] = {
            "path": str(file_path),
            "media_type": media_type,
            "reviewed": True,
        }

        # Probe based on media type
        if media_type == "video":
            probe_data = _probe_video(file_path, tool_registry, frames_root=frames_root)
        elif media_type == "audio":
            probe_data = _probe_audio(file_path, tool_registry)
        else:
            probe_data = _probe_image(file_path)

        entry["technical_probe"] = probe_data.get("technical_probe", {})
        entry["quality_risks"] = probe_data.get("quality_risks", [])
        entry["representative_frames"] = probe_data.get("representative_frames", [])

        # Attempt transcription for audio/video
        transcript = _transcribe_if_available(
            file_path, media_type, tool_registry, workspace_dir=workspace_dir
        )
        if transcript:
            entry["transcript_summary"] = transcript

        # Build content summary
        probe = entry["technical_probe"]
        if media_type == "video":
            dur = probe.get("duration_seconds", 0)
            res = probe.get("resolution", "unknown")
            has_audio = bool(probe.get("audio_codec"))
            entry["content_summary"] = (
                f"Video file: {dur:.1f}s at {res}, "
                f"{'with' if has_audio else 'without'} audio"
            )
            entry["usable_for"] = _infer_video_usability(probe, transcript)
        elif media_type == "audio":
            dur = probe.get("duration_seconds", 0)
            entry["content_summary"] = f"Audio file: {dur:.1f}s, {probe.get('audio_codec', 'unknown')}"
            entry["usable_for"] = _infer_audio_usability(probe, transcript)
        else:
            res = probe.get("resolution", "unknown")
            entry["content_summary"] = f"Image file: {res}"
            entry["usable_for"] = ["visual asset", "reference image"]

        summaries.append(f"{file_path.name}: {entry['content_summary']}")
        reviewed_files.append(entry)

        # Derive planning implications from quality risks
        for risk in entry.get("quality_risks", []):
            all_implications.append(f"Quality risk in {file_path.name}: {risk}")

    # Build overall summary
    if not reviewed_files:
        summary = "No user-supplied media files could be reviewed."
        all_implications.append("No source media available — production is fully generated.")
    else:
        summary = "; ".join(summaries)

    # Add media-type implications
    has_video = any(f["media_type"] == "video" for f in reviewed_files)
    has_audio = any(f["media_type"] == "audio" for f in reviewed_files)
    has_images = any(f["media_type"] == "image" for f in reviewed_files)

    if has_video:
        all_implications.append("Source video available — consider source-led or hybrid production approach")
    if has_audio and not has_video:
        all_implications.append("Audio-only source — production needs visual assets to accompany audio")
    if has_images and not has_video:
        all_implications.append("Image-only source — motion must come from animation or video generation")

    if not all_implications:
        all_implications.append("No specific constraints identified from source media.")

    return {
        "version": "1.0",
        "files": reviewed_files,
        "summary": summary,
        "planning_implications": all_implications,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_fps(fps_str: str) -> float:
    """Parse ffprobe fps string like '30/1' or '24000/1001'."""
    try:
        if "/" in fps_str:
            num, den = fps_str.split("/")
            return round(int(num) / max(int(den), 1), 2)
        return float(fps_str)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _sample_timestamps(duration: float, count: int = 4) -> list[float]:
    """Generate evenly-spaced sample timestamps for a given duration."""
    if duration <= 0:
        return [0.0]
    if count <= 1:
        return [duration / 2]
    step = duration / (count + 1)
    return [round(step * (i + 1), 2) for i in range(count)]


def _infer_video_usability(probe: dict, transcript: Optional[str]) -> list[str]:
    """Infer what a video file can be used for."""
    uses = []
    dur = probe.get("duration_seconds", 0)
    if dur > 10:
        uses.append("hero footage")
    if dur > 3:
        uses.append("b-roll")
    if transcript:
        uses.append("source dialogue")
    if probe.get("audio_codec"):
        uses.append("source audio")
    return uses or ["short clip"]


def _infer_audio_usability(probe: dict, transcript: Optional[str]) -> list[str]:
    """Infer what an audio file can be used for."""
    uses = []
    dur = probe.get("duration_seconds", 0)
    if transcript:
        uses.append("narration source")
    if dur > 30:
        uses.append("background music candidate")
    if dur > 5:
        uses.append("sound effect or ambient")
    return uses or ["audio clip"]


def has_user_media(project_dir: Path) -> bool:
    """Check if a project directory contains user-supplied media files."""
    if not project_dir.exists():
        return False
    for ext_set in (_VIDEO_EXTENSIONS, _AUDIO_EXTENSIONS, _IMAGE_EXTENSIONS):
        for ext in ext_set:
            if list(project_dir.glob(f"*{ext}")):
                return True
    return False
