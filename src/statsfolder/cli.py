"""Command line entry point."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import time
import webbrowser
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from statsfolder.comparison import compare_scans, load_snapshot
from statsfolder.report import format_size, write_csv, write_report, write_text_atomic
from statsfolder.scanner import ScanProgress, read_ignore_file, scan

_SIZE_UNITS = {
    "": 1,
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "m": 1024**2,
    "mb": 1024**2,
    "g": 1024**3,
    "gb": 1024**3,
}


def parse_size(text: str) -> int:
    """Parse sizes such as 500, 10KB or 1.5MB into bytes."""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", text)
    unit = match.group(2).lower() if match else None
    if not match or unit not in _SIZE_UNITS:
        raise argparse.ArgumentTypeError(f"invalid size: {text!r} (examples: 500, 10KB, 1.5MB)")
    return int(float(match.group(1)) * _SIZE_UNITS[unit])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="statsfolder",
        description="Explore folder statistics with a beautiful, offline HTML dashboard.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  statsfolder ./Downloads                         HTML report, opens in browser
  statsfolder . --summary                         quick stats in the terminal
  statsfolder . --include "*.exe" --sort size     matching files, largest first
  statsfolder . --exclude node_modules --min-size 10MB
  statsfolder . --json -o scans/baseline.json     save a snapshot
  statsfolder . --compare scans/baseline.json     what changed since the snapshot

more examples: https://github.com/SermetPekin/statsfolder/blob/main/USAGE.md""",
    )
    parser.add_argument("folder", nargs="?", default=".", help="Directory to scan (default: .)")
    parser.add_argument(
        "-o", "--output", help="Output path (default: <folder>-statsfolder-report.html)"
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Name/path glob, 're:<regex>', or trailing / for folders only "
        "(e.g. '*cache*/', '*.exe', 're:[.]log$'); repeatable",
    )
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        help="Include matching names/paths (glob or 're:<regex>'); repeatable. "
        "Matching folders include their contents; exclusions still apply",
    )
    parser.add_argument(
        "--sort",
        choices=("path", "size", "modified"),
        default="path",
        help="Initial inventory order: path, largest file/folder first, or newest first",
    )
    parser.add_argument(
        "--ignore-file",
        action="append",
        default=[],
        help="File of exclude patterns, one per line (# comments allowed); repeatable. "
        "A .statsfolderignore in the scanned folder is read automatically",
    )
    parser.add_argument(
        "--exclude-hidden", action="store_true", help="Prune dotfiles and dotfolders"
    )
    parser.add_argument(
        "--min-size",
        type=parse_size,
        default=0,
        metavar="SIZE",
        help="Ignore files smaller than SIZE, e.g. 500, 10KB, 1.5MB (default: 0)",
    )
    parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="Include files and folders not owned by you, such as system files "
        "(default: only your own)",
    )
    parser.add_argument(
        "--duplicates", action="store_true", help="Hash files to find duplicates (slower)"
    )
    parser.add_argument(
        "--min-duplicate-mb", type=float, default=1.0, help="Smallest file checked for duplicates"
    )
    parser.add_argument("--title", default="Folder intelligence", help="HTML dashboard heading")
    parser.add_argument(
        "--open",
        dest="open",
        action="store_true",
        default=True,
        help="Open the HTML report in your browser (default)",
    )
    parser.add_argument(
        "--no-open", dest="open", action="store_false", help="Do not open the report in a browser"
    )
    parser.add_argument("--json", action="store_true", help="Write JSON instead of HTML")
    parser.add_argument(
        "--csv",
        action="store_true",
        help="Write a CSV file inventory (path, kind, size, modified, extension) instead of HTML",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print top file types and largest files to the terminal; no report file is written",
    )
    parser.add_argument("--compare", metavar="SNAPSHOT", help="Compare with a saved JSON scan")
    parser.add_argument(
        "--timestamp", action="store_true", help="Append a UTC timestamp to the output filename"
    )
    parser.add_argument(
        "--progress",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Show scan progress (default: enabled on interactive terminals)",
    )
    parser.add_argument(
        "--streamlit", action="store_true", help="Launch the optional interactive UI"
    )
    args = parser.parse_args(argv)
    if args.json and args.csv:
        parser.error("--json and --csv cannot be combined")
    if args.summary and (args.json or args.csv or args.output or args.timestamp):
        parser.error(
            "--summary cannot be combined with --json, --csv, -o/--output, or --timestamp"
        )
    if args.streamlit:
        if (
            args.output
            or args.json
            or args.csv
            or args.compare
            or args.timestamp
            or args.summary
            or args.progress is not None
            or args.title != "Folder intelligence"
        ):
            parser.error(
                "--streamlit cannot be combined with output, JSON, comparison, timestamp, "
                "summary, progress, or title options"
            )
        if importlib.util.find_spec("streamlit") is None:
            print(
                "Streamlit is not installed. Run: uv sync --extra streamlit\n"
                "For pip installations: pip install 'statsfolder[streamlit]'",
                file=sys.stderr,
            )
            return 1
        app = Path(__file__).with_name("streamlit_app.py")
        command = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app),
            "--server.address=127.0.0.1",
            "--browser.gatherUsageStats=false",
            "--",
            args.folder,
        ]
        if args.all:
            command.append("--all")
        for pattern in args.exclude:
            command.extend(["--exclude", pattern])
        for pattern in args.include:
            command.extend(["--include", pattern])
        if args.sort != "path":
            command.extend(["--sort", args.sort])
        if args.exclude_hidden:
            command.append("--exclude-hidden")
        if args.min_size:
            command.extend(["--min-size", str(args.min_size)])
        try:
            return subprocess.call(command)
        except KeyboardInterrupt:
            return 130
    show_progress = args.progress if args.progress is not None else sys.stderr.isatty()
    last_progress = 0.0
    progress_visible = False
    dirs_done = 0

    def update_progress(event: ScanProgress) -> None:
        nonlocal last_progress, progress_visible, dirs_done
        dirs_done += 1
        now = time.monotonic()
        if now - last_progress < 0.1 and event.path != ".":
            return
        # repr escapes control characters in names before writing to a terminal.
        path = repr(event.path)
        fraction = dirs_done / (dirs_done + event.pending)
        filled = int(fraction * 20)
        bar = "#" * filled + "-" * (20 - filled)
        print(
            f"\rScanning [{bar}] {fraction:4.0%} | {event.files:,} files | "
            f"{event.folders:,} folders | "
            f"{format_size(event.total_size)} | {path[:100]}",
            end="\033[K" if sys.stderr.isatty() else "\n",
            file=sys.stderr,
            flush=True,
        )
        last_progress = now
        progress_visible = True

    try:
        output: Path | None = None
        if not args.summary:
            stem = Path(args.folder).expanduser().resolve().name or "root"
            extension = "json" if args.json else "csv" if args.csv else "html"
            output = Path(args.output or f"{stem}-statsfolder-report.{extension}").expanduser()
            if args.timestamp:
                timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
                output = output.with_name(f"{output.stem}-{timestamp}{output.suffix}")
            output = output.resolve()
        baseline_path = Path(args.compare).expanduser().resolve() if args.compare else None
        if baseline_path is not None and baseline_path == output:
            raise ValueError("Comparison output must not overwrite the baseline snapshot")
        baseline = load_snapshot(baseline_path) if baseline_path is not None else None
        ignore_files = [Path(name) for name in args.ignore_file]
        default_ignore = Path(args.folder).expanduser() / ".statsfolderignore"
        if default_ignore.is_file():
            ignore_files.append(default_ignore)
        exclusions = list(args.exclude)
        for ignore_file in ignore_files:
            exclusions.extend(read_ignore_file(ignore_file))
        result = scan(
            args.folder,
            exclude=tuple(exclusions),
            include=tuple(args.include),
            include_hidden=not args.exclude_hidden,
            include_all=args.all,
            ignore_paths=tuple(path for path in (output, baseline_path) if path is not None),
            min_size=args.min_size,
            progress=update_progress if show_progress else None,
            sort_by=args.sort,
        )
        if progress_visible:
            print(file=sys.stderr)
            progress_visible = False
        comparison = compare_scans(baseline, result) if baseline is not None else None
        duplicates = (
            result.find_duplicates(int(args.min_duplicate_mb * 1024 * 1024))
            if args.duplicates and not (args.json or args.csv)
            else None
        )
        if args.json and output is not None:
            payload = result.to_dict()
            if comparison is not None:
                payload["comparison"] = asdict(comparison)
            write_text_atomic(output, json.dumps(payload, indent=2))
        elif args.csv and output is not None:
            write_csv(result, output)
        elif output is not None:
            write_report(
                result,
                output,
                title=args.title,
                duplicates=duplicates,
                comparison=comparison,
                sort_by=args.sort,
            )
    except KeyboardInterrupt:
        print("\nScan cancelled. No complete report was produced.", file=sys.stderr)
        return 130
    except (OSError, ValueError) as error:
        print(f"statsfolder: {error}", file=sys.stderr)
        return 1
    finally:
        if progress_visible:
            print(file=sys.stderr)
    print(
        f"{len(result.files):,} files | {result.folder_count:,} folders | "
        f"{format_size(result.total_size)} | {result.elapsed_seconds:.2f}s"
        + (f"\nReport: {output}" if output is not None else "")
    )
    if args.summary:
        types = result.file_types()[:10]
        if types:
            print("\nTop file types")
            for row in types:
                share = int(row["size"]) / result.total_size * 100 if result.total_size else 0.0
                print(
                    f"  {str(row['extension']):<20} {int(row['count']):>9,} files"
                    f"  {format_size(int(row['size'])):>12}  {share:5.1f}%"
                )
        largest = result.largest_files(10)
        if largest:
            print("\nLargest files")
            for entry in largest:
                print(f"  {format_size(entry.size):>12}  {entry.path}")
        if duplicates:
            wasted = sum(group["wasted"] for group in duplicates)
            print(
                f"\nDuplicates: {len(duplicates)} sets | "
                f"{format_size(wasted)} wasted by extra copies"
            )
    if result.not_owned_count:
        print(
            f"{result.not_owned_count:,} entries not owned by you were skipped "
            "(use --all to include them)"
        )
    for scan_error in result.errors:
        print(f"Warning: {scan_error.path}: {scan_error.message}", file=sys.stderr)
    if comparison is not None:
        print(
            f"Compared with {comparison.baseline_created_at}: "
            f"{comparison.count('new')} new, {comparison.count('removed')} removed, "
            f"{comparison.count('changed')} changed files | "
            f"Size change: {comparison.size_delta:+,} bytes"
        )
        if args.summary and comparison.types:
            print("\nFile type changes")
            for type_change in comparison.types[:5]:
                sign = "+" if type_change.size_delta > 0 else ""
                print(
                    f"  {type_change.extension:<20} {sign}{format_size(type_change.size_delta)}"
                    f"  ({type_change.before_count} -> {type_change.after_count} files)"
                )
        for warning in comparison.warnings:
            print(f"Warning: {warning}", file=sys.stderr)
    if args.open and output is not None and not (args.json or args.csv):
        if not webbrowser.open(output.as_uri()):
            print("Warning: Could not open a browser; open the report manually.", file=sys.stderr)
    return 2 if result.errors else 0
