from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from traceback import format_exception


class PipelineError(RuntimeError):
    """Expected pipeline failure with a useful user-facing message."""


def write_error(project: Path | None, exc: BaseException) -> None:
    if project is None:
        return
    try:
        report_dir = project / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        path = report_dir / "error_log.json"
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "error_type": exc.__class__.__name__,
            "message": str(exc),
            "traceback": "".join(format_exception(exc)),
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:
        return
