"""Render a portable report with no network resources."""

from __future__ import annotations

import csv
import io
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from jinja2 import Environment, PackageLoader, select_autoescape

from statsfolder.comparison import ScanComparison
from statsfolder.scanner import DuplicateGroup, ScanResult, SortOrder

COLORS = ("#38bdf8", "#a78bfa", "#34d399", "#fb923c", "#f472b6", "#facc15", "#94a3b8")


def format_size(size: int | float) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(value) < 1024 or unit == "PiB":
            return f"{value:,.0f} {unit}" if unit == "B" else f"{value:,.2f} {unit}"
        value /= 1024
    raise AssertionError("Unreachable size unit")


def format_percent(part: int | float, whole: int | float) -> str:
    if not whole:
        return "0%"
    value = part / whole * 100
    return "<0.1%" if 0 < value < 0.1 else f"{value:.1f}%"


def build_insights(result: ScanResult, types: list[dict[str, str | int]]) -> list[str]:
    """Plain-language takeaways about where the space goes."""
    total = result.total_size
    if not total:
        return []
    insights: list[str] = []
    largest = result.largest_files(10)
    top_share = format_percent(sum(entry.size for entry in largest[:10]), total)
    insights.append(
        f"The {len(largest)} largest files use {top_share} of all space; "
        f"the biggest is {largest[0].path} ({format_size(largest[0].size)})."
    )
    top_level = [
        row for row in result.folder_sizes() if row["path"] != "." and "/" not in str(row["path"])
    ]
    if top_level:
        row = top_level[0]
        insights.append(
            f"Largest top-level folder: {row['path']} with {format_size(int(row['size']))} "
            f"({format_percent(int(row['size']), total)}) in {int(row['count']):,} files."
        )
    if types:
        kind = types[0]
        insights.append(
            f"{kind['extension']} files take the most space: {format_size(int(kind['size']))} "
            f"({format_percent(int(kind['size']), total)}) across {int(kind['count']):,} files."
        )
    big = [entry for entry in result.files if entry.size >= 100 * 1024 * 1024]
    if big:
        insights.append(
            f"{len(big)} file(s) are 100 MiB or larger, "
            f"together {format_size(sum(e.size for e in big))}; "
            "review these first for cleanup or archiving."
        )
    if result.empty_file_count:
        insights.append(f"{result.empty_file_count:,} empty files could likely be removed.")
    return insights


def format_date(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).strftime("%Y-%m-%d %H:%M UTC")


def render_report(
    result: ScanResult,
    *,
    title: str = "Folder intelligence",
    duplicates: list[DuplicateGroup] | None = None,
    comparison: ScanComparison | None = None,
    sort_by: SortOrder = "path",
) -> str:
    """Return escaped, self-contained HTML suitable for saving or downloading."""
    environment = Environment(
        loader=PackageLoader("statsfolder", "templates"),
        autoescape=select_autoescape(("html",)),
    )
    environment.filters["size"] = format_size
    environment.filters["date"] = format_date
    environment.filters["percent"] = format_percent
    types = result.file_types()
    chart = [
        {"label": row["extension"], "size": row["size"], "color": COLORS[index]}
        for index, row in enumerate(types[:6])
    ]
    if len(types) > 6:
        chart.append(
            {
                "label": "Other types",
                "size": sum(int(row["size"]) for row in types[6:]),
                "color": COLORS[6],
            }
        )
    table_types = types[:15]
    if len(types) > 15:
        table_types.append(
            {
                "extension": f"Other ({len(types) - 15} types)",
                "count": sum(int(row["count"]) for row in types[15:]),
                "size": sum(int(row["size"]) for row in types[15:]),
            }
        )
    total = result.total_size
    file_count = sum(entry.kind == "file" for entry in result.entries)
    stops: list[str] = []
    cursor = 0.0
    for segment in chart:
        end = cursor + (int(segment["size"]) / total * 100 if total else 0)
        stops.append(f"{segment['color']} {cursor:.4f}% {end:.4f}%")
        cursor = end
    gradient = ", ".join(stops) if total else "#334155 0% 100%"
    kinds = ("file", "folder", "symlink", "other")
    type_extensions = [str(row["extension"]) for row in types]
    type_indices = {extension: index for index, extension in enumerate(type_extensions)}
    entries_data = [
        [
            entry.path,
            kinds.index(entry.kind),
            entry.size,
            int(entry.modified),
            type_indices[entry.extension] if entry.kind == "file" else -1,
        ]
        for entry in result.sorted_entries(sort_by)
    ]
    folder_modifications = result.folder_modifications()
    folders_data = [
        [
            row["path"],
            int(row["modified"]),
            None if row["latest_file_modified"] is None else int(row["latest_file_modified"]),
            row["count"],
            row["size"],
        ]
        for row in folder_modifications
    ]
    return environment.get_template("report.html").render(
        result=result,
        root_name=Path(result.root).name or result.root,
        generated=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        title=title,
        types=types,
        type_extensions=type_extensions,
        sort_by=sort_by,
        table_types=table_types,
        min_size=result.min_size,
        chart=chart,
        gradient=gradient,
        file_count=file_count,
        total=total,
        entries_data=entries_data,
        folders_data=folders_data,
        activity_data=[
            [row["path"], row["latest_activity"], row["age_days"], row["count"], row["size"]]
            for row in result.folder_activity()
        ],
        comparison=comparison,
        comparison_data=[
            [row.path, row.status, row.before_size, row.after_size] for row in comparison.files
        ]
        if comparison is not None
        else [],
        insights=build_insights(result, types),
        largest=result.largest_files(),
        median=result.median_file_size,
        oldest=result.oldest_file(),
        newest=result.newest_file(),
        stale=result.stale_size(),
        age_buckets=result.age_buckets(),
        size_buckets=result.size_buckets(),
        direct_folders=result.direct_folder_sizes()[:20],
        duplicates=duplicates,
        dup_wasted=sum(d["wasted"] for d in duplicates) if duplicates else 0,
        folders=result.folder_sizes()[:20],
        folder_modifications=folder_modifications,
    )


def write_report(
    result: ScanResult,
    output: str | Path = "statsfolder-report.html",
    *,
    title: str = "Folder intelligence",
    duplicates: list[DuplicateGroup] | None = None,
    comparison: ScanComparison | None = None,
    sort_by: SortOrder = "path",
) -> Path:
    """Atomically write an HTML report, creating its parent folder if needed."""
    html = render_report(
        result, title=title, duplicates=duplicates, comparison=comparison, sort_by=sort_by
    )
    return write_text_atomic(output, html)


def write_csv(result: ScanResult, output: str | Path) -> Path:
    """Write one row per scanned entry, in the scan's sort order, for other tools.

    Folder rows report their whole-subtree size and file count; other rows report
    their own size and a file count of 1 for files.
    """
    totals = {row["path"]: row for row in result.folder_sizes()}
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["path", "name", "parent", "kind", "extension", "size", "file_count", "modified"]
    )
    for entry in result.entries:
        path = PurePosixPath(entry.path)
        folder = totals.get(entry.path) if entry.kind == "folder" else None
        writer.writerow(
            [
                entry.path,
                path.name,
                path.parent.as_posix(),
                entry.kind,
                entry.extension if entry.kind == "file" else "",
                folder["size"] if folder else entry.size,
                folder["count"] if folder else int(entry.kind == "file"),
                datetime.fromtimestamp(entry.modified, UTC).isoformat(),
            ]
        )
    return write_text_atomic(output, buffer.getvalue())


def write_text_atomic(output: str | Path, text: str) -> Path:
    """Replace a report only after the complete payload has been written."""
    destination = Path(output).expanduser().absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(text)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
