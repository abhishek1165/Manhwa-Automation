from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel

from pipeline.errors import PipelineError


PROJECT_DIRS = [
    "source",
    "extracted",
    "analysis",
    "script",
    "scenes",
    "audio",
    "images",
    "clips",
    "final",
    "metadata",
    "reports",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "chapter"


def ensure_project_dirs(project: Path) -> None:
    project.mkdir(parents=True, exist_ok=True)
    for name in PROJECT_DIRS:
        (project / name).mkdir(parents=True, exist_ok=True)


def to_plain(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: to_plain(item) for key, item in value.items()}
    return value


def write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_plain(data), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def read_json(path: Path) -> Any:
    if not path.exists():
        raise PipelineError(f"Missing required file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_csv(path: Path, rows: Iterable[Any], columns: list[str] | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    plain_rows = [to_plain(row) for row in rows]
    if not plain_rows:
        fieldnames = columns or []
    elif columns:
        fieldnames = columns
    else:
        seen: list[str] = []
        for row in plain_rows:
            for key in row.keys():
                if key not in seen:
                    seen.append(key)
        fieldnames = seen

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in plain_rows:
            cleaned = {}
            for key in fieldnames:
                value = row.get(key, "")
                if isinstance(value, (list, dict)):
                    value = json.dumps(value, ensure_ascii=False)
                cleaned[key] = value
            writer.writerow(cleaned)
    return path


def should_skip(path: Path, force: bool) -> bool:
    return path.exists() and not force


def read_manifest(project: Path) -> dict[str, Any]:
    return read_json(project / "manifest.json")


def write_manifest(project: Path, manifest: dict[str, Any]) -> None:
    manifest["updated_at"] = utc_now()
    write_json(project / "manifest.json", manifest)


def update_stage(project: Path, stage: str, status: str = "complete") -> None:
    manifest = read_manifest(project)
    manifest.setdefault("stages", {})[stage] = status
    write_manifest(project, manifest)
