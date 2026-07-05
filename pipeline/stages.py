from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests
from bs4 import BeautifulSoup

from pipeline.config import Settings
from pipeline.errors import PipelineError
from pipeline.io_utils import (
    ensure_project_dirs,
    read_json,
    read_manifest,
    should_skip,
    slugify,
    update_stage,
    utc_now,
    write_csv,
    write_json,
    write_manifest,
    write_text,
)
from providers.images import get_image_provider
from providers.llm import get_llm_provider
from providers.tts import get_tts_provider
from schemas import (
    ChapterNotes,
    ClipItem,
    ClipManifest,
    ExtractionReport,
    ImageItem,
    ImageManifest,
    PageExtract,
    Scene,
    VoiceoverItem,
    VoiceoverManifest,
    YouTubeScript,
)


def ingest_source(input_value: str, chapter: int, title: str, settings: Settings, slug: str | None = None) -> Path:
    project_slug = slugify(slug or title)
    project = settings.output_dir / project_slug / f"chapter_{chapter:03d}"
    ensure_project_dirs(project)

    input_value = input_value.strip()
    parsed = urlparse(input_value)
    is_url = parsed.scheme in {"http", "https"}
    source_info: dict[str, Any]

    if is_url:
        write_text(project / "source" / "source_url.txt", input_value)
        html_path = project / "source" / "source.html"
        text_path = project / "source" / "source_text.txt"
        if not should_skip(html_path, settings.force_regenerate):
            response = requests.get(input_value, timeout=settings.request_timeout_sec, headers={"User-Agent": "Mozilla/5.0"})
            if response.status_code >= 400:
                raise PipelineError(f"URL download failed: {response.status_code} {response.reason}")
            html_path.write_text(response.text, encoding="utf-8", errors="ignore")
            soup = BeautifulSoup(response.text, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
            text_path.write_text(text, encoding="utf-8")
        source_info = {"source_type": "url", "input": input_value, "url": input_value, "local_path": str(html_path)}
    else:
        source_path = _local_source_path(input_value)
        if not source_path.exists():
            raise PipelineError(f"Input file does not exist: {source_path}")
        suffix = source_path.suffix.lower()
        if suffix == ".pdf":
            dest = project / "source" / "source.pdf"
            source_type = "pdf"
        elif suffix in {".txt", ".md"}:
            dest = project / "source" / "source.txt"
            source_type = "text"
        else:
            raise PipelineError("Only PDF, TXT, MD, and HTTP/HTTPS URL inputs are supported.")
        if not should_skip(dest, settings.force_regenerate):
            shutil.copy2(source_path, dest)
        source_info = {"source_type": source_type, "input": str(source_path), "local_path": str(dest)}

    manifest = {
        "project_slug": project_slug,
        "chapter_number": chapter,
        "chapter_title": title,
        "project_path": str(project),
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "source": source_info,
        "stages": {"ingest": "complete"},
    }
    write_json(project / "manifest.json", manifest)
    return project


def _local_source_path(input_value: str) -> Path:
    parsed = urlparse(input_value)
    if parsed.scheme.lower() != "file":
        return Path(input_value)

    path_text = unquote(parsed.path)
    if parsed.netloc:
        path_text = f"//{parsed.netloc}{path_text}"
    elif len(path_text) >= 3 and path_text[0] == "/" and path_text[2] == ":":
        path_text = path_text[1:]
    return Path(path_text)


def extract_source(project: Path, settings: Settings) -> Path:
    ensure_project_dirs(project)
    pages_path = project / "extracted" / "pages.json"
    if should_skip(pages_path, settings.force_regenerate):
        update_stage(project, "extract")
        return project

    manifest = read_manifest(project)
    source = manifest["source"]
    source_type = source["source_type"]
    pages: list[PageExtract]
    warnings: list[str] = []

    if source_type == "pdf":
        pages = _extract_pdf(Path(source["local_path"]), project, settings, warnings)
    elif source_type == "url":
        text = Path(project / "source" / "source_text.txt").read_text(encoding="utf-8", errors="ignore")
        pages = [PageExtract(page_number=1, text=text, text_length=len(text), extraction_method="html_text")]
    elif source_type == "text":
        text = Path(source["local_path"]).read_text(encoding="utf-8", errors="ignore")
        pages = [PageExtract(page_number=1, text=text, text_length=len(text), extraction_method="plain_text")]
    else:
        raise PipelineError(f"Unsupported source type: {source_type}")

    full_text = "\n\n".join(f"[Page {page.page_number}]\n{page.text}" for page in pages)
    report = ExtractionReport(
        source_type=source_type,
        page_count=len(pages),
        total_text_length=sum(page.text_length for page in pages),
        pages_with_text=sum(1 for page in pages if page.text.strip()),
        pages_without_text=sum(1 for page in pages if not page.text.strip()),
        ocr_enabled=settings.use_ocr,
        warnings=warnings + [warning for page in pages for warning in page.warnings],
    )

    write_json(pages_path, pages)
    write_csv(project / "extracted" / "pages.csv", pages, ["page_number", "text_length", "extraction_method", "ocr_attempted", "image_path", "warnings", "text"])
    write_text(project / "extracted" / "full_text.txt", full_text)
    write_json(project / "extracted" / "extraction_report.json", report)
    update_stage(project, "extract")
    return project


def make_notes(project: Path, settings: Settings) -> Path:
    out_path = project / "analysis" / "chapter_notes.json"
    if should_skip(out_path, settings.force_regenerate):
        update_stage(project, "chapter_notes")
        return project
    manifest = read_manifest(project)
    pages = [PageExtract.model_validate(item) for item in read_json(project / "extracted" / "pages.json")]
    provider = get_llm_provider(settings)
    notes = provider.chapter_notes(pages, manifest)
    write_json(out_path, notes)
    write_csv(project / "analysis" / "chapter_notes.csv", _notes_rows(notes), ["section", "key", "value"])
    update_stage(project, "chapter_notes")
    return project


def generate_script(project: Path, settings: Settings) -> Path:
    out_path = project / "script" / "youtube_script.json"
    if should_skip(out_path, settings.force_regenerate):
        update_stage(project, "script")
        return project
    notes = ChapterNotes.model_validate(read_json(project / "analysis" / "chapter_notes.json"))
    provider = get_llm_provider(settings)
    script = provider.script(notes)
    write_json(out_path, script)
    write_csv(project / "script" / "youtube_script.csv", script.sections)
    write_text(project / "script" / "narration.txt", script.narration_text)
    update_stage(project, "script")
    return project


def generate_scenes(project: Path, settings: Settings) -> Path:
    out_path = project / "scenes" / "scenes.json"
    if should_skip(out_path, settings.force_regenerate):
        update_stage(project, "scenes")
        return project
    script = YouTubeScript.model_validate(read_json(project / "script" / "youtube_script.json"))
    provider = get_llm_provider(settings)
    scenes = provider.scenes(script, settings.aspect_ratio)
    write_json(out_path, scenes)
    columns = [
        "scene_id",
        "script_section_id",
        "narration_text",
        "estimated_duration_sec",
        "visual_description",
        "image_prompt",
        "negative_prompt",
        "motion_effect",
        "camera_movement",
        "transition",
        "mood",
        "characters_visible",
        "location",
        "aspect_ratio",
        "output_image_path",
        "output_audio_path",
        "output_video_path",
        "review_status",
    ]
    write_csv(project / "scenes" / "scenes.csv", scenes, columns)
    write_csv(project / "scenes" / "image_prompts.csv", scenes, ["scene_id", "image_prompt", "negative_prompt", "review_status"])
    write_json(project / "scenes" / "edit_timeline.json", [{"scene_id": s.scene_id, "duration_sec": s.estimated_duration_sec, "transition": s.transition} for s in scenes])
    update_stage(project, "scenes")
    return project


def generate_narration(project: Path, settings: Settings) -> Path:
    scenes = [Scene.model_validate(item) for item in read_json(project / "scenes" / "scenes.json")]
    provider = get_tts_provider(settings)
    items: list[VoiceoverItem] = []
    for scene in scenes:
        if scene.review_status == "rejected":
            continue
        audio_rel = f"audio/{scene.scene_id}{provider.extension}"
        audio_path = project / audio_rel
        if not should_skip(audio_path, settings.force_regenerate):
            duration = provider.synthesize(scene.narration_text, audio_path, scene.estimated_duration_sec)
        else:
            duration = float(scene.estimated_duration_sec)
        scene.output_audio_path = audio_rel
        items.append(
            VoiceoverItem(
                scene_id=scene.scene_id,
                text=scene.narration_text,
                audio_path=audio_rel,
                provider=provider.name,
                duration_sec=duration,
                review_status=scene.review_status,
            )
        )
    write_json(project / "audio" / "voiceover_manifest.json", VoiceoverManifest(provider=provider.name, item_count=len(items), items=items))
    write_json(project / "audio" / "narration_timing.json", [{"scene_id": item.scene_id, "duration_sec": item.duration_sec} for item in items])
    write_json(project / "scenes" / "scenes.json", scenes)
    write_csv(project / "scenes" / "scenes.csv", scenes)
    update_stage(project, "narration")
    return project


def generate_images(project: Path, settings: Settings) -> Path:
    scenes = [Scene.model_validate(item) for item in read_json(project / "scenes" / "scenes.json")]
    provider = get_image_provider(settings)
    items: list[ImageItem] = []
    for scene in scenes:
        if scene.review_status == "rejected":
            continue
        image_rel = scene.output_image_path or f"images/{scene.scene_id}.png"
        image_path = project / image_rel
        if not should_skip(image_path, settings.force_regenerate):
            provider.generate(scene.image_prompt, image_path, scene.scene_id)
        scene.output_image_path = image_rel
        items.append(
            ImageItem(
                scene_id=scene.scene_id,
                image_path=image_rel,
                provider=provider.name,
                prompt=scene.image_prompt,
                review_status=scene.review_status,
            )
        )
    write_json(project / "images" / "image_manifest.json", ImageManifest(provider=provider.name, item_count=len(items), items=items))
    write_json(project / "scenes" / "scenes.json", scenes)
    write_csv(project / "scenes" / "scenes.csv", scenes)
    update_stage(project, "images")
    return project


def make_motion_clips(project: Path, settings: Settings) -> Path:
    _require_ffmpeg(settings.ffmpeg_path)
    scenes = [Scene.model_validate(item) for item in read_json(project / "scenes" / "scenes.json")]
    items: list[ClipItem] = []
    for scene in scenes:
        if scene.review_status == "rejected":
            continue
        image_path = project / scene.output_image_path
        audio_path = project / scene.output_audio_path
        clip_rel = scene.output_video_path or f"clips/{scene.scene_id}.mp4"
        clip_path = project / clip_rel
        if not image_path.exists():
            raise PipelineError(f"Missing image for {scene.scene_id}: {image_path}")
        if not audio_path.exists():
            raise PipelineError(f"Missing audio for {scene.scene_id}: {audio_path}")
        if not should_skip(clip_path, settings.force_regenerate):
            _make_clip(settings.ffmpeg_path, image_path, audio_path, clip_path, scene)
        items.append(
            ClipItem(
                scene_id=scene.scene_id,
                clip_path=clip_rel,
                image_path=scene.output_image_path,
                audio_path=scene.output_audio_path,
                duration_sec=scene.estimated_duration_sec,
                motion_effect=scene.motion_effect,
            )
        )
    write_json(project / "clips" / "clip_manifest.json", ClipManifest(item_count=len(items), items=items))
    update_stage(project, "motion")
    return project


def assemble_video(project: Path, settings: Settings) -> Path:
    _require_ffmpeg(settings.ffmpeg_path)
    manifest = ClipManifest.model_validate(read_json(project / "clips" / "clip_manifest.json"))
    if not manifest.items:
        raise PipelineError("No clips found to assemble.")
    concat_path = project / "final" / "concat_list.txt"
    lines = [f"file '{(project / item.clip_path).as_posix()}'" for item in manifest.items]
    write_text(concat_path, "\n".join(lines))
    output = project / "final" / "final_video.mp4"
    if not should_skip(output, settings.force_regenerate):
        cmd = [
            settings.ffmpeg_path,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_path),
            "-c",
            "copy",
            str(output),
        ]
        _run(cmd)
    _write_srt(project)
    write_json(project / "final" / "final_timeline.json", [item.model_dump(mode="json") for item in manifest.items])
    update_stage(project, "assemble")
    return project


def generate_metadata(project: Path, settings: Settings) -> Path:
    out_path = project / "metadata" / "title_options.json"
    if should_skip(out_path, settings.force_regenerate):
        update_stage(project, "metadata")
        return project
    notes = ChapterNotes.model_validate(read_json(project / "analysis" / "chapter_notes.json"))
    script = YouTubeScript.model_validate(read_json(project / "script" / "youtube_script.json"))
    provider = get_llm_provider(settings)
    metadata = provider.metadata(notes, script)
    write_json(out_path, metadata.title_options)
    write_text(project / "metadata" / "description.txt", metadata.description)
    write_text(project / "metadata" / "hashtags.txt", " ".join(metadata.hashtags))
    write_json(project / "metadata" / "thumbnail_prompts.json", metadata.thumbnail_prompts)
    write_json(project / "metadata" / "metadata_bundle.json", metadata)
    update_stage(project, "metadata")
    return project


def _extract_pdf(path: Path, project: Path, settings: Settings, warnings: list[str]) -> list[PageExtract]:
    try:
        import fitz
    except Exception as exc:
        raise PipelineError("PDF extraction requires PyMuPDF. Run: python -m pip install PyMuPDF") from exc

    if not path.exists():
        raise PipelineError(f"Missing PDF: {path}")

    # Always render page images — needed for GPT-4o Vision on image-only manhwa PDFs
    pages_img_dir = project / "extracted" / "pages"
    pages_img_dir.mkdir(parents=True, exist_ok=True)

    pages: list[PageExtract] = []
    doc = fitz.open(path)
    for index, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()
        page_warnings: list[str] = []
        method = "pymupdf_text"
        ocr_attempted = False

        # Render page image regardless of whether text was found
        render_path = pages_img_dir / f"page_{index:03d}.png"
        if not render_path.exists():
            # 144 DPI (matrix 2x) — good balance of quality vs file size for vision API
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            pix.save(str(render_path))
        image_path: str | None = str(render_path.relative_to(project))

        if not text:
            page_warnings.append("No embedded text found on page.")
            if settings.use_ocr:
                ocr_attempted = True
                text, _ = _ocr_page(page, project, index, settings)
                method = "ocr"
            else:
                method = "image_only"  # Signals vision API should be used

        pages.append(
            PageExtract(
                page_number=index,
                text=text,
                text_length=len(text),
                extraction_method=method,
                ocr_attempted=ocr_attempted,
                image_path=image_path,
                warnings=page_warnings,
            )
        )
    return pages


def _ocr_page(page: Any, project: Path, page_number: int, settings: Settings) -> tuple[str, str | None]:
    try:
        import fitz
        import pytesseract
        from PIL import Image
    except Exception as exc:
        raise PipelineError("OCR requires pytesseract and Pillow. Install requirements and Tesseract.") from exc
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
    image_path = project / "extracted" / f"page_{page_number:03d}.png"
    pix.save(str(image_path))
    image = Image.open(image_path)
    text = pytesseract.image_to_string(image).strip()
    return text, str(image_path.relative_to(project))


def _notes_rows(notes: ChapterNotes) -> list[dict[str, Any]]:
    rows = [
        {"section": "summary", "key": "short_summary", "value": notes.short_summary},
        {"section": "summary", "key": "long_summary", "value": notes.long_summary},
    ]
    for event in notes.major_events:
        rows.append({"section": "major_events", "key": event.event_id, "value": event.summary})
    for character in notes.characters:
        rows.append({"section": "characters", "key": character.name, "value": character.notes})
    for item in notes.unresolved_questions:
        rows.append({"section": "unresolved_questions", "key": "question", "value": item})
    return rows


def _require_ffmpeg(ffmpeg_path: str) -> None:
    try:
        subprocess.run([ffmpeg_path, "-version"], capture_output=True, text=True, check=True)
    except Exception as exc:
        raise PipelineError("FFmpeg is required for motion/assemble stages and was not found on PATH.") from exc


def _make_clip(ffmpeg_path: str, image_path: Path, audio_path: Path, clip_path: Path, scene: Scene) -> None:
    clip_path.parent.mkdir(parents=True, exist_ok=True)
    duration = str(max(1, scene.estimated_duration_sec))
    vf = _motion_filter(scene.motion_effect)
    cmd = [
        ffmpeg_path,
        "-y",
        "-loop",
        "1",
        "-i",
        str(image_path),
        "-i",
        str(audio_path),
        "-t",
        duration,
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(clip_path),
    ]
    _run(cmd)


def _motion_filter(effect: str) -> str:
    base = "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"
    if effect == "hold":
        return base
    if effect == "slow_zoom_out":
        return f"{base},zoompan=z='if(lte(zoom,1.0),1.08,max(1.0,zoom-0.0008))':d=1:s=1280x720:fps=30"
    if effect == "pan_left":
        return f"{base},zoompan=z=1.08:x='iw/2-(iw/zoom/2)-on*0.6':y='ih/2-(ih/zoom/2)':d=1:s=1280x720:fps=30"
    if effect == "pan_right":
        return f"{base},zoompan=z=1.08:x='iw/2-(iw/zoom/2)+on*0.6':y='ih/2-(ih/zoom/2)':d=1:s=1280x720:fps=30"
    return f"{base},zoompan=z='min(zoom+0.0008,1.08)':d=1:s=1280x720:fps=30"


def _run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise PipelineError(f"Command failed: {' '.join(cmd)}\n{result.stderr[-1000:]}")


def _write_srt(project: Path) -> None:
    scenes = [Scene.model_validate(item) for item in read_json(project / "scenes" / "scenes.json")]
    cursor = 0.0
    blocks: list[str] = []
    for idx, scene in enumerate(scenes, start=1):
        start = cursor
        end = cursor + scene.estimated_duration_sec
        blocks.append(f"{idx}\n{_srt_time(start)} --> {_srt_time(end)}\n{scene.narration_text}\n")
        cursor = end
    write_text(project / "final" / "final_subtitles.srt", "\n".join(blocks))


def _srt_time(seconds: float) -> str:
    ms = int((seconds - int(seconds)) * 1000)
    total = int(seconds)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
