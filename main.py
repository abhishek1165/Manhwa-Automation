from __future__ import annotations

import argparse
import sys
from pathlib import Path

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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Review-first manwha chapter video pipeline.")
    parser.add_argument("--config", default=None, help="Optional JSON config file.")
    parser.add_argument("--force", action="store_true", help="Regenerate outputs even if files already exist.")

    sub = parser.add_subparsers(dest="command", required=True)

    ingest = sub.add_parser("ingest", help="Create project folder and copy/download source.")
    ingest.add_argument("--input", required=True, help="PDF, TXT, or URL input.")
    ingest.add_argument("--chapter", required=True, type=int, help="Chapter number.")
    ingest.add_argument("--title", required=True, help="Chapter title.")
    ingest.add_argument("--slug", default=None, help="Optional project slug.")

    for name in [
        "extract",
        "notes",
        "script",
        "scenes",
        "narration",
        "images",
        "motion",
        "assemble",
        "metadata",
    ]:
        cmd = sub.add_parser(name, help=f"Run the {name} stage.")
        cmd.add_argument("--project", required=True, help="Project chapter folder.")

    all_cmd = sub.add_parser("all", help="Run ingest through metadata. Motion/assemble require FFmpeg.")
    all_cmd.add_argument("--input", required=True, help="PDF, TXT, or URL input.")
    all_cmd.add_argument("--chapter", required=True, type=int, help="Chapter number.")
    all_cmd.add_argument("--title", required=True, help="Chapter title.")
    all_cmd.add_argument("--slug", default=None, help="Optional project slug.")
    all_cmd.add_argument(
        "--include-video",
        action="store_true",
        help="Also run motion and assemble stages. Requires FFmpeg.",
    )

    return parser


def run(args: argparse.Namespace) -> Path | None:
    settings = load_settings(args.config)
    if args.force:
        settings.force_regenerate = True

    if args.command == "ingest":
        return ingest_source(args.input, args.chapter, args.title, settings, args.slug)

    if args.command == "extract":
        return extract_source(Path(args.project), settings)
    if args.command == "notes":
        return make_notes(Path(args.project), settings)
    if args.command == "script":
        return generate_script(Path(args.project), settings)
    if args.command == "scenes":
        return generate_scenes(Path(args.project), settings)
    if args.command == "narration":
        return generate_narration(Path(args.project), settings)
    if args.command == "images":
        return generate_images(Path(args.project), settings)
    if args.command == "motion":
        return make_motion_clips(Path(args.project), settings)
    if args.command == "assemble":
        return assemble_video(Path(args.project), settings)
    if args.command == "metadata":
        return generate_metadata(Path(args.project), settings)

    if args.command == "all":
        project = ingest_source(args.input, args.chapter, args.title, settings, args.slug)
        extract_source(project, settings)
        make_notes(project, settings)
        generate_script(project, settings)
        generate_scenes(project, settings)
        generate_narration(project, settings)
        generate_images(project, settings)
        generate_metadata(project, settings)
        if args.include_video:
            make_motion_clips(project, settings)
            assemble_video(project, settings)
        return project

    return None


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        result = run(args)
    except PipelineError as exc:
        project = Path(getattr(args, "project", ".")) if hasattr(args, "project") else None
        write_error(project, exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        project = Path(getattr(args, "project", ".")) if hasattr(args, "project") else None
        write_error(project, exc)
        print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
        return 1

    if result:
        print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
