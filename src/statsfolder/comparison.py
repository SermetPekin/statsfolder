"""Validated, metadata-only comparisons of saved folder scans."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal

from statsfolder.scanner import Entry, ScanError, ScanResult


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str
    status: Literal["new", "removed", "changed"]
    before_size: int | None
    after_size: int | None

    @property
    def size_delta(self) -> int:
        return (self.after_size or 0) - (self.before_size or 0)


@dataclass(frozen=True, slots=True)
class FolderChange:
    path: str
    before_size: int
    after_size: int
    status: Literal["new", "removed", "existing"]

    @property
    def size_delta(self) -> int:
        return self.after_size - self.before_size


@dataclass(frozen=True, slots=True)
class TypeChange:
    extension: str
    before_count: int
    after_count: int
    before_size: int
    after_size: int

    @property
    def size_delta(self) -> int:
        return self.after_size - self.before_size


@dataclass(frozen=True, slots=True)
class ScanComparison:
    baseline_created_at: str
    size_delta: int
    files: tuple[FileChange, ...]
    folders: tuple[FolderChange, ...]
    types: tuple[TypeChange, ...]
    warnings: tuple[str, ...]

    def count(self, status: Literal["new", "removed", "changed"]) -> int:
        return sum(row.status == status for row in self.files)


def _number(value: object, label: str, *, integer: bool = False) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid snapshot {label}: expected a number")
    try:
        finite = math.isfinite(value)
    except OverflowError as error:
        raise ValueError(f"Invalid snapshot {label}: number is out of range") from error
    if not finite:
        raise ValueError(f"Invalid snapshot {label}: expected a finite number")
    if integer and (type(value) is not int or value < 0):
        raise ValueError(f"Invalid snapshot {label}: expected a non-negative integer")
    return value


def _path(value: object) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("Invalid snapshot entry path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != value or value == ".":
        raise ValueError(f"Invalid snapshot entry path: {value!r}")
    return value


def load_snapshot(path: str | Path) -> ScanResult:
    """Load current or legacy JSON exports without accessing their recorded paths."""
    data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid snapshot: expected a JSON object")
    if type(data.get("schema_version", 1)) is not int or data.get("schema_version", 1) != 1:
        raise ValueError("Unsupported snapshot schema version")
    root = data.get("root")
    created_at = data.get("created_at")
    if not isinstance(root, str) or not Path(root).is_absolute():
        raise ValueError("Invalid snapshot root: expected an absolute path")
    if not isinstance(created_at, str):
        raise ValueError("Invalid snapshot creation date")
    created = datetime.fromisoformat(created_at)
    if created.tzinfo is None:
        raise ValueError("Invalid snapshot creation date: timezone required")
    rows = data.get("entries")
    error_rows = data.get("errors")
    if not isinstance(rows, list) or not isinstance(error_rows, list):
        raise ValueError("Invalid snapshot: entries and errors must be lists")
    entries: list[Entry] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid snapshot entry")
        name = _path(row.get("path"))
        if name in seen:
            raise ValueError(f"Duplicate snapshot entry: {name}")
        seen.add(name)
        kind = row.get("kind")
        if kind not in ("file", "folder", "symlink", "other"):
            raise ValueError(f"Invalid snapshot entry kind: {kind!r}")
        size = int(_number(row.get("size"), "entry size", integer=True))
        modified = float(_number(row.get("modified"), "modification time"))
        if not -62_135_596_800 <= modified <= 253_402_300_799:
            raise ValueError("Invalid snapshot modification time: out of range")
        entries.append(Entry(name, kind, size, modified))
    errors: list[ScanError] = []
    for row in error_rows:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(key), str) for key in ("path", "message")
        ):
            raise ValueError("Invalid snapshot error")
        errors.append(ScanError(row["path"], row["message"]))
    options = data.get("scan_options", {})
    if not isinstance(options, dict):
        raise ValueError("Invalid snapshot scan options")
    return ScanResult(
        root=root,
        entries=tuple(entries),
        errors=tuple(errors),
        excluded_count=int(_number(data.get("excluded_count", 0), "excluded count", integer=True)),
        elapsed_seconds=float(_number(data.get("elapsed_seconds", 0), "duration")),
        created_at=created_at,
        min_size=int(_number(data.get("min_size", 0), "minimum size", integer=True)),
        not_owned_count=int(
            _number(data.get("not_owned_count", 0), "not-owned count", integer=True)
        ),
        small_count=int(_number(data.get("small_count", 0), "small-file count", integer=True)),
        small_size=int(_number(data.get("small_size", 0), "small-file size", integer=True)),
        scan_options=options,
    )


def compare_scans(baseline: ScanResult, current: ScanResult) -> ScanComparison:
    """Compare relative file paths by size and mtime, not by file content."""
    if Path(baseline.root) != Path(current.root):
        raise ValueError("Cannot compare scans of different root folders")
    before = {entry.path: entry for entry in baseline.files}
    after = {entry.path: entry for entry in current.files}
    changes: list[FileChange] = []
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        if old is None:
            changes.append(FileChange(path, "new", None, after[path].size))
        elif new is None:
            changes.append(FileChange(path, "removed", old.size, None))
        elif (old.size, old.modified) != (new.size, new.modified):
            changes.append(FileChange(path, "changed", old.size, new.size))
    old_folders = {str(row["path"]): int(row["size"]) for row in baseline.folder_sizes()}
    new_folders = {str(row["path"]): int(row["size"]) for row in current.folder_sizes()}
    folders = [
        FolderChange(
            path,
            old_folders.get(path, 0),
            new_folders.get(path, 0),
            "new"
            if path not in old_folders
            else "removed"
            if path not in new_folders
            else "existing",
        )
        for path in old_folders.keys() | new_folders.keys()
        if old_folders.get(path) != new_folders.get(path)
    ]
    old_types = {
        str(row["extension"]): (int(row["count"]), int(row["size"]))
        for row in baseline.file_types()
    }
    new_types = {
        str(row["extension"]): (int(row["count"]), int(row["size"])) for row in current.file_types()
    }
    types: list[TypeChange] = []
    for extension in old_types.keys() | new_types.keys():
        before_count, before_size = old_types.get(extension, (0, 0))
        after_count, after_size = new_types.get(extension, (0, 0))
        if (before_count, before_size) != (after_count, after_size):
            types.append(TypeChange(extension, before_count, after_count, before_size, after_size))
    warnings: list[str] = []
    if baseline.errors or current.errors:
        warnings.append(
            "At least one scan is partial; missing files may be unreadable, not removed."
        )
    if not baseline.scan_options or not current.scan_options:
        warnings.append("Scan settings are unavailable; verify both scans used the same filters.")
    elif baseline.scan_options != current.scan_options:
        warnings.append("Scan settings differ; exclusions and filters can appear as file changes.")
    return ScanComparison(
        baseline_created_at=baseline.created_at,
        size_delta=current.total_size - baseline.total_size,
        files=tuple(changes),
        folders=tuple(sorted(folders, key=lambda row: (-row.size_delta, row.path))),
        types=tuple(sorted(types, key=lambda row: (-row.size_delta, row.extension))),
        warnings=tuple(warnings),
    )
