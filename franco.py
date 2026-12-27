#!/usr/bin/env python3
"""Check readable source files and build a Franco data archive locally."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from franco_data import (
    Catalog, FrancoError, TITLE_PREFIX, movie_sources, optional_extras, pack,
    publish_file, resolve_inputs, verify,
)
from franco_video import PRESETS, encode, materialize, source_info, verify_archive


def bounded(value: str, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected a whole number.") from error
    if not minimum <= number <= maximum:
        raise argparse.ArgumentTypeError(f"Choose a value between {minimum} and {maximum}.")
    return number


def encoding_parameters(command: argparse.ArgumentParser) -> None:
    command.add_argument("--quality", type=lambda value: bounded(value, 1, 10),
                         help="Override the selected preset's Theora quality (1–10)")
    command.add_argument("--ffmpeg", default="ffmpeg")
    command.add_argument("--ffprobe", default="ffprobe")


def video_preset(args):
    preset = PRESETS[args.preset]
    return preset if args.quality is None else replace(preset, quality=args.quality)


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)

    inspect = commands.add_parser("inspect", help="Compare your readable Xbox or PS3 files with the supported Xbox layout")
    inspect.add_argument("--xbox", type=Path)
    inspect.add_argument("--ps3", type=Path)

    build = commands.add_parser("build", help="Build and verify a new Franco.marker")
    build.add_argument("--xbox", type=Path, required=True, help="Readable Xbox title directory or an extracted Franco folder")
    build.add_argument("--ps3", type=Path, help="Optional PS3 USRDIR or movie directory for identical Bink inputs")
    build.add_argument("--output", type=Path, required=True, help="Path for the new Franco.marker, in a separate directory")
    build.add_argument("--extras", type=Path, help="Directory with the optional fonts and localization files")
    video = build.add_mutually_exclusive_group()
    video.add_argument("--existing-ogv", type=Path, help="Reuse matching, validated OGV files from this directory")
    video.add_argument("--preset", choices=PRESETS, default="720p", help="Theora output size, default 720p")
    encoding_parameters(build)
    build.add_argument("--jobs", type=lambda value: bounded(value, 1, 8), default=2)

    transcode = commands.add_parser("transcode", help="Convert and validate a single readable Bink video")
    transcode.add_argument("--input", type=Path, required=True)
    transcode.add_argument("--output", type=Path, required=True)
    transcode.add_argument("--preset", choices=PRESETS, default="720p")
    encoding_parameters(transcode)

    check = commands.add_parser("verify", help="Check the archive layout and every file's SHA-256")
    check.add_argument("archive", type=Path)
    check.add_argument("--decode-videos", action="store_true", help="Also check all OGV frame counts and streams")
    check.add_argument("--ffprobe", default="ffprobe")
    return cli


def report_plan(plan, catalog):
    return {
        "xbox_files_matched": len(plan.files),
        "xbox_files_expected": len(catalog.files),
        "xbox_missing": plan.missing,
        "xbox_different": plan.different,
        "ps3_movies_byte_identical": plan.ps3_matches,
        "ps3_movies_different": plan.ps3_different,
        "ps3_movies_missing": plan.ps3_missing,
    }


def transcode_one(args) -> dict:
    if args.output.suffix.lower() != ".ogv" or args.output.exists() or args.output.is_symlink():
        raise FrancoError("Choose a new .ogv output file.")
    source = args.input.resolve(strict=True)
    target = args.output.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    expected = source_info(source)
    preset = video_preset(args)
    with TemporaryDirectory(prefix=".franco-video-", dir=target.parent) as scratch:
        staged = encode(source, "video", Path(scratch), args.ffmpeg, args.ffprobe, preset)
        publish_file(staged, target)
    return {
        "output": str(target), "bytes": target.stat().st_size, "frames": expected.frames,
        "frame_rate": str(expected.rate), "dimensions": preset.dimensions(expected),
        "preset": f"{args.preset} Theora q{preset.quality}",
    }


def main() -> int:
    args = parser().parse_args()
    try:
        catalog = Catalog.load()
        if args.command == "transcode":
            report = transcode_one(args)
        elif args.command == "verify":
            report = verify(args.archive.resolve(), catalog, archive_hash=True)
            if args.decode_videos:
                with TemporaryDirectory(prefix="franco-verify-") as directory:
                    report["decoded_videos"] = verify_archive(args.archive.resolve(), catalog, Path(directory), args.ffprobe)
        else:
            if args.xbox is None and args.ps3 is None:
                raise FrancoError("Select an Xbox and/or PS3 input directory.")
            if args.command == "build" and (args.output.exists() or args.output.is_symlink()):
                raise FrancoError(f"Choose a new output file: {args.output}")
            plan = resolve_inputs(catalog, args.xbox, args.ps3)
            report = report_plan(plan, catalog)
            if args.command == "build":
                if plan.missing or plan.different:
                    print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)
                    raise FrancoError("The Xbox title inputs are incomplete or differ from the supported revision.")
                extras = optional_extras(args.extras, catalog)
                sources = movie_sources(plan, catalog)
                target = args.output.resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                preset = video_preset(args)
                with TemporaryDirectory(prefix=".franco-video-", dir=target.parent) as scratch:
                    converted = materialize(
                        sources, output=Path(scratch), videos=args.existing_ogv, ffmpeg=args.ffmpeg,
                        ffprobe=args.ffprobe, preset=preset, jobs=args.jobs,
                        progress=lambda name, count, total: print(f"[{count}/{total}] {name}.ogv", file=sys.stderr),
                    )
                    files = {TITLE_PREFIX + name: path for name, path in plan.files.items()}
                    files.update(converted)
                    files.update(extras)
                    report = pack(target, files, catalog)
                report.update({
                    "output": str(target), "ps3_movies_reused": plan.ps3_matches,
                    "video_preset": "existing OGV" if args.existing_ogv else f"{args.preset} Theora q{preset.quality}",
                })
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (FrancoError, OSError, BadZipFile, UnicodeError, KeyboardInterrupt) as error:
        print(f"Franco Tools: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
