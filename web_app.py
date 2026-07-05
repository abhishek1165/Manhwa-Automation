from __future__ import annotations

import argparse
from email.parser import BytesParser
import json
import mimetypes
import shutil
import threading
import time
import traceback
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from pipeline.config import load_settings
from pipeline.errors import PipelineError, write_error
from pipeline.stages import (
    assemble_video,
    extract_source,
    generate_images,
    generate_metadata,
    generate_narration,
    generate_scenes,
    generate_script,
    ingest_source,
    make_motion_clips,
    make_notes,
)


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
INPUT_DIR = ROOT / "inputs"
JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()


StageFunc = Callable[[Path, Any], Path]
STAGES: dict[str, StageFunc] = {
    "extract": extract_source,
    "notes": make_notes,
    "script": generate_script,
    "scenes": generate_scenes,
    "narration": generate_narration,
    "images": generate_images,
    "motion": make_motion_clips,
    "assemble": assemble_video,
    "metadata": generate_metadata,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the local Manwha Automation web dashboard.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()

    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Dashboard running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Shutting down.")
    finally:
        server.server_close()
    return 0


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "ManwhaDashboard/1.0"

    def do_GET(self) -> None:
        try:
            self._dispatch_get()
        except PipelineError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "traceback": traceback.format_exc()},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def do_POST(self) -> None:
        try:
            self._dispatch_post()
        except PipelineError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "traceback": traceback.format_exc()},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def do_DELETE(self) -> None:
        try:
            self._dispatch_delete()
        except PipelineError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "traceback": traceback.format_exc()},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _dispatch_get(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/":
            self._send_static(WEB_DIR / "index.html")
            return
        if path in {"/app.js", "/styles.css"}:
            self._send_static(WEB_DIR / path.lstrip("/"))
            return
        if path == "/api/health":
            self._send_json(
                {
                    "ok": True,
                    "workspace": str(ROOT),
                    "ffmpeg_available": bool(shutil.which(load_settings().ffmpeg_path)),
                    "providers": {
                        "llm": load_settings().llm_provider,
                        "tts": load_settings().tts_provider,
                        "image": load_settings().image_provider,
                    },
                }
            )
            return
        if path == "/api/projects":
            self._send_json({"projects": list_projects()})
            return
        if path == "/api/project":
            project_value = _first(query, "path")
            self._send_json(project_overview(project_value))
            return
        if path == "/api/file":
            file_value = _first(query, "path")
            self._send_file(file_value)
            return
        if path.startswith("/api/jobs/"):
            job_id = path.rsplit("/", 1)[-1]
            self._send_json(get_job(job_id))
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def _dispatch_post(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/upload":
            self._handle_upload()
            return
        if parsed.path == "/api/jobs":
            payload = self._read_json_body()
            job_id = create_job(payload)
            self._send_json({"job_id": job_id}, status=HTTPStatus.ACCEPTED)
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def _dispatch_delete(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/api/project":
            project_path = _first(query, "path")
            deleted = delete_project(project_path)
            self._send_json({"deleted": deleted})
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[web] {self.address_string()} - {format % args}")

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise PipelineError(f"Invalid JSON request body: {exc}") from exc

    def _handle_upload(self) -> None:
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            self.send_error(HTTPStatus.BAD_REQUEST, "Expected multipart form upload.")
            return

        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""

        # Parse multipart without the deprecated cgi module
        msg_bytes = f"Content-Type: {content_type}\r\n\r\n".encode() + body
        msg = BytesParser().parsebytes(msg_bytes)

        file_part = None
        for part in msg.walk():
            if part.get_param("name", header="content-disposition") == "file":
                file_part = part
                break

        if file_part is None:
            self.send_error(HTTPStatus.BAD_REQUEST, "Missing file field.")
            return

        raw_filename = file_part.get_filename() or "chapter.pdf"
        filename = safe_filename(raw_filename)
        saved_name = f"{int(time.time())}_{filename}"
        output_path = INPUT_DIR / saved_name
        payload = file_part.get_payload(decode=True) or b""
        output_path.write_bytes(payload)
        self._send_json({"path": str(output_path), "filename": filename})

    def _send_static(self, path: Path) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "Static file not found")
            return
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, raw_path: str) -> None:
        try:
            path = safe_workspace_path(raw_path)
        except PipelineError as exc:
            self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        raw = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def create_job(payload: dict[str, Any]) -> str:
    job_id = uuid.uuid4().hex[:12]
    job = {
        "id": job_id,
        "status": "queued",
        "kind": payload.get("kind", "all"),
        "logs": [],
        "project_path": payload.get("project"),
        "created_at": time.time(),
        "started_at": None,
        "ended_at": None,
        "error": None,
    }
    with JOBS_LOCK:
        JOBS[job_id] = job
    thread = threading.Thread(target=run_job, args=(job_id, payload), daemon=True)
    thread.start()
    return job_id


def get_job(job_id: str) -> dict[str, Any]:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise PipelineError(f"Unknown job: {job_id}")
        return dict(job)


def update_job(job_id: str, **changes: Any) -> None:
    with JOBS_LOCK:
        JOBS[job_id].update(changes)


def add_log(job_id: str, message: str) -> None:
    with JOBS_LOCK:
        JOBS[job_id].setdefault("logs", []).append(message)


def run_job(job_id: str, payload: dict[str, Any]) -> None:
    update_job(job_id, status="running", started_at=time.time())
    settings = load_settings()
    settings.force_regenerate = bool(payload.get("force", False))
    try:
        kind = payload.get("kind", "all")
        if kind == "stage":
            project = safe_workspace_path(str(payload.get("project", "")))
            stage = str(payload.get("stage", ""))
            if stage not in STAGES:
                raise PipelineError(f"Unknown stage: {stage}")
            add_log(job_id, f"Running {stage}...")
            STAGES[stage](project, settings)
            add_log(job_id, f"Finished {stage}.")
            update_job(job_id, project_path=str(project))
        else:
            source_input = str(payload.get("input", "")).strip()
            title = str(payload.get("title", "")).strip()
            chapter = int(payload.get("chapter", 1))
            slug = str(payload.get("slug", "")).strip() or None
            if not source_input:
                raise PipelineError("Input PDF/TXT path or URL is required.")
            if not title:
                raise PipelineError("Chapter title is required.")

            add_log(job_id, "Ingesting source...")
            project = ingest_source(source_input, chapter, title, settings, slug)
            update_job(job_id, project_path=str(project))
            for label, func in [
                ("extract", extract_source),
                ("notes", make_notes),
                ("script", generate_script),
                ("scenes", generate_scenes),
                ("narration", generate_narration),
                ("images", generate_images),
                ("metadata", generate_metadata),
            ]:
                add_log(job_id, f"Running {label}...")
                func(project, settings)
            if payload.get("include_video"):
                for label, func in [("motion", make_motion_clips), ("assemble", assemble_video)]:
                    add_log(job_id, f"Running {label}...")
                    func(project, settings)
            add_log(job_id, "Pipeline complete.")
        update_job(job_id, status="complete", ended_at=time.time())
    except Exception as exc:
        project = None
        try:
            project_raw = get_job(job_id).get("project_path")
            project = Path(project_raw) if project_raw else None
            write_error(project, exc)
        except Exception:
            pass
        add_log(job_id, f"ERROR: {exc}")
        update_job(
            job_id,
            status="error",
            ended_at=time.time(),
            error=str(exc),
            traceback=traceback.format_exc(),
        )


def list_projects() -> list[dict[str, Any]]:
    settings = load_settings()
    output_root = (ROOT / settings.output_dir).resolve()
    projects: list[dict[str, Any]] = []
    if not output_root.exists():
        return projects

    for manifest_path in sorted(output_root.glob("*/chapter_*/manifest.json"), reverse=True):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        project = manifest_path.parent
        projects.append(
            {
                "path": str(project),
                "title": manifest.get("chapter_title", project.name),
                "chapter_number": manifest.get("chapter_number"),
                "slug": manifest.get("project_slug"),
                "updated_at": manifest.get("updated_at"),
                "stages": manifest.get("stages", {}),
                "has_final_video": (project / "final" / "final_video.mp4").exists(),
            }
        )
    return projects


def project_overview(raw_path: str) -> dict[str, Any]:
    project = safe_workspace_path(raw_path)
    manifest_path = project / "manifest.json"
    if not manifest_path.exists():
        raise PipelineError(f"Project manifest not found: {project}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    overview: dict[str, Any] = {
        "path": str(project),
        "manifest": manifest,
        "files": project_files(project),
        "preview": {},
    }
    preview_files = {
        "notes": project / "analysis" / "chapter_notes.json",
        "script": project / "script" / "narration.txt",
        "scenes": project / "scenes" / "scenes.json",
        "metadata": project / "metadata" / "metadata_bundle.json",
        "extraction": project / "extracted" / "extraction_report.json",
    }
    for key, path in preview_files.items():
        if not path.exists():
            continue
        if path.suffix == ".json":
            overview["preview"][key] = json.loads(path.read_text(encoding="utf-8"))
        else:
            overview["preview"][key] = path.read_text(encoding="utf-8")
    return overview


def project_files(project: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for path in sorted(project.rglob("*")):
        if path.is_file():
            files.append(
                {
                    "name": path.name,
                    "relative": str(path.relative_to(project)),
                    "path": str(path),
                    "size": path.stat().st_size,
                }
            )
    return files


def safe_workspace_path(raw_path: str) -> Path:
    if not raw_path:
        raise PipelineError("Missing path.")
    decoded = unquote(raw_path)
    path = Path(decoded)
    if not path.is_absolute():
        path = ROOT / path
    resolved = path.resolve()
    if not str(resolved).lower().startswith(str(ROOT).lower()):
        raise PipelineError("Path is outside the workspace.")
    return resolved


def delete_project(raw_path: str) -> str:
    """Permanently delete a project chapter folder.

    Validates the path is:
    - Inside the workspace
    - A directory that contains a manifest.json (so we don't accidentally
      delete unrelated folders)
    """
    project = safe_workspace_path(raw_path)
    if not project.is_dir():
        raise PipelineError(f"Project folder does not exist: {project}")
    if not (project / "manifest.json").exists():
        raise PipelineError(
            f"Refusing to delete '{project}': no manifest.json found. "
            "This does not look like a project folder."
        )
    shutil.rmtree(project)

    # If the parent slug folder is now empty, remove it too
    parent = project.parent
    try:
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
    except Exception:
        pass  # best-effort cleanup, not critical

    return str(project)


def safe_filename(name: str) -> str:
    cleaned = "".join(char for char in name if char.isalnum() or char in {" ", ".", "-", "_"}).strip()
    return cleaned.replace(" ", "_") or "upload.pdf"


def _first(query: dict[str, list[str]], key: str) -> str:
    return query.get(key, [""])[0]


if __name__ == "__main__":
    raise SystemExit(main())
