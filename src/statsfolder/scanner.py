"""Iterative filesystem traversal without following symbolic links."""

from __future__ import annotations

import fnmatch
import hashlib
import ntpath
import os
import re
import stat
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypedDict

_FILE_ATTRIBUTE_SYSTEM = 0x4
_SYSTEM_ROOT = os.environ.get("SystemRoot", "").lower()


def _is_system(path: str, metadata: os.stat_result) -> bool:
    """Windows has no usable owner in stat(); use the system attribute and SystemRoot."""
    attributes = getattr(metadata, "st_file_attributes", 0)
    return bool(attributes & _FILE_ATTRIBUTE_SYSTEM) or (
        bool(_SYSTEM_ROOT) and path.lower() == _SYSTEM_ROOT
    )


def _is_other_profile(path: str, profile: str) -> bool:
    """True for a direct child of the Users folder that is not the user's own or Public."""
    if not profile:
        return False
    key = ntpath.normcase
    if key(ntpath.dirname(path)) != key(ntpath.dirname(profile)):
        return False
    return key(ntpath.basename(path)) not in {key(ntpath.basename(profile)), "public"}


EntryKind = Literal["file", "folder", "symlink", "other"]
SortOrder = Literal["path", "size", "modified"]


@dataclass(frozen=True, slots=True)
class Entry:
    path: str
    kind: EntryKind
    size: int
    modified: float

    @property
    def extension(self) -> str:
        return Path(self.path).suffix.lower() or "(no extension)"


@dataclass(frozen=True, slots=True)
class ScanError:
    path: str
    message: str


@dataclass(frozen=True, slots=True)
class ScanProgress:
    path: str
    files: int
    folders: int
    total_size: int
    pending: int = 0


class BucketStats(TypedDict):
    label: str
    count: int
    size: int


class DuplicateGroup(TypedDict):
    size: int
    copies: int
    wasted: int
    paths: list[str]


class FolderModification(TypedDict):
    path: str
    modified: float
    latest_file_modified: float | None
    count: int
    size: int


class FolderActivity(TypedDict):
    path: str
    latest_activity: float
    age_days: int
    count: int
    size: int


@dataclass(frozen=True, slots=True)
class ScanResult:
    root: str
    entries: tuple[Entry, ...]
    errors: tuple[ScanError, ...]
    excluded_count: int
    elapsed_seconds: float
    created_at: str
    not_owned_count: int = 0
    min_size: int = 0
    small_count: int = 0
    small_size: int = 0
    scan_options: dict[str, object] = field(default_factory=dict)

    @property
    def files(self) -> tuple[Entry, ...]:
        return tuple(entry for entry in self.entries if entry.kind == "file")

    @property
    def total_size(self) -> int:
        return sum(entry.size for entry in self.entries if entry.kind == "file")

    @property
    def folder_count(self) -> int:
        return sum(entry.kind == "folder" for entry in self.entries)

    @property
    def symlink_count(self) -> int:
        return sum(entry.kind == "symlink" for entry in self.entries)

    @property
    def empty_file_count(self) -> int:
        return sum(entry.kind == "file" and entry.size == 0 for entry in self.entries)

    def largest_files(self, limit: int = 20) -> list[Entry]:
        return sorted(self.files, key=lambda entry: (-entry.size, entry.path))[:limit]

    def sorted_entries(self, sort_by: SortOrder = "path") -> list[Entry]:
        """Order entries by path, descending file/subtree bytes, or newest mtime."""
        if sort_by == "path":
            return sorted(self.entries, key=lambda entry: entry.path)
        if sort_by == "modified":
            return sorted(self.entries, key=lambda entry: (-entry.modified, entry.path))
        if sort_by == "size":
            sizes, _, _ = self._folder_totals()
            return sorted(
                self.entries,
                key=lambda entry: (
                    -(sizes[entry.path] if entry.kind == "folder" else entry.size),
                    entry.path,
                ),
            )
        raise ValueError(f"Invalid sort order: {sort_by!r}")

    def file_types(self) -> list[dict[str, str | int]]:
        sizes: Counter[str] = Counter()
        counts: Counter[str] = Counter()
        for entry in self.files:
            sizes[entry.extension] += entry.size
            counts[entry.extension] += 1
        return [
            {"extension": extension, "count": counts[extension], "size": sizes[extension]}
            for extension in sorted(counts, key=lambda ext: (-sizes[ext], ext))
        ]

    def _folder_totals(self) -> tuple[Counter[str], Counter[str], dict[str, float]]:
        sizes: Counter[str] = Counter(
            {entry.path: 0 for entry in self.entries if entry.kind == "folder"}
        )
        counts: Counter[str] = Counter()
        latest: dict[str, float] = {}
        sizes["."] = 0
        for entry in self.files:
            parent = Path(entry.path).parent
            while True:
                key = parent.as_posix()
                sizes[key] += entry.size
                counts[key] += 1
                if key not in latest or entry.modified > latest[key]:
                    latest[key] = entry.modified
                if key == ".":
                    break
                parent = parent.parent
        return sizes, counts, latest

    def folder_sizes(self) -> list[dict[str, str | int]]:
        sizes, counts, _ = self._folder_totals()
        return [
            {"path": path, "count": counts[path], "size": sizes[path]}
            for path in sorted(sizes, key=lambda path: (-sizes[path], path))
        ]

    def folder_modifications(self) -> list[FolderModification]:
        """List all scanned subfolders by directory mtime, oldest first.

        Latest file modification includes regular files in every descendant
        folder, or None when no regular files were observed.
        """
        sizes, counts, latest = self._folder_totals()
        return [
            FolderModification(
                path=entry.path,
                modified=entry.modified,
                latest_file_modified=latest.get(entry.path),
                count=counts[entry.path],
                size=sizes[entry.path],
            )
            for entry in sorted(
                (entry for entry in self.entries if entry.kind == "folder"),
                key=lambda entry: (entry.modified, entry.path),
            )
        ]

    def folder_activity(self, now: float | None = None) -> list[FolderActivity]:
        """Activity includes each folder and every observed descendant's mtime."""
        now = datetime.fromisoformat(self.created_at).timestamp() if now is None else now
        sizes, counts, _ = self._folder_totals()
        latest = {entry.path: entry.modified for entry in self.entries if entry.kind == "folder"}
        for entry in sorted(self.entries, key=lambda entry: entry.path.count("/"), reverse=True):
            parent = Path(entry.path).parent.as_posix()
            modified = latest.get(entry.path, entry.modified)
            if parent in latest:
                latest[parent] = max(latest[parent], modified)
        return [
            FolderActivity(
                path=path,
                latest_activity=modified,
                age_days=max(0, int((now - modified) // 86400)),
                count=counts[path],
                size=sizes[path],
            )
            for path, modified in sorted(latest.items(), key=lambda item: (item[1], item[0]))
        ]

    @property
    def median_file_size(self) -> float:
        sizes = sorted(entry.size for entry in self.files)
        if not sizes:
            return 0
        middle = len(sizes) // 2
        return sizes[middle] if len(sizes) % 2 else (sizes[middle - 1] + sizes[middle]) / 2

    def oldest_file(self) -> Entry | None:
        return min(self.files, key=lambda entry: (entry.modified, entry.path), default=None)

    def newest_file(self) -> Entry | None:
        return max(self.files, key=lambda entry: (entry.modified, entry.path), default=None)

    def age_buckets(self, now: float | None = None) -> list[BucketStats]:
        """Count and size files by days since last modification."""
        now = time.time() if now is None else now
        buckets = [
            ("Last 30 days", 0, 30),
            ("30 - 90 days", 30, 90),
            ("90 - 180 days", 90, 180),
            ("180 days - 1 year", 180, 365),
            ("1 - 2 years", 365, 730),
            ("Over 2 years", 730, float("inf")),
        ]
        rows: list[BucketStats] = [
            {"label": label, "count": 0, "size": 0} for label, _, _ in buckets
        ]
        for entry in self.files:
            days = (now - entry.modified) / 86400
            for row, (_, low, high) in zip(rows, buckets, strict=True):
                if low <= days < high or (low == 0 and days < 0):
                    row["count"] += 1
                    row["size"] += entry.size
                    break
        return rows

    def stale_size(self, now: float | None = None, days: int = 365) -> int:
        now = time.time() if now is None else now
        return sum(e.size for e in self.files if (now - e.modified) / 86400 >= days)

    def size_buckets(self) -> list[BucketStats]:
        kib, mib, gib = 1024, 1024**2, 1024**3
        buckets = [
            ("Empty (0 B)", 0, 1),
            ("< 100 KiB", 1, 100 * kib),
            ("100 KiB - 1 MiB", 100 * kib, mib),
            ("1 - 10 MiB", mib, 10 * mib),
            ("10 - 100 MiB", 10 * mib, 100 * mib),
            ("100 MiB - 1 GiB", 100 * mib, gib),
            ("> 1 GiB", gib, float("inf")),
        ]
        rows: list[BucketStats] = [
            {"label": label, "count": 0, "size": 0} for label, _, _ in buckets
        ]
        for entry in self.files:
            for row, (_, low, high) in zip(rows, buckets, strict=True):
                if low <= entry.size < high:
                    row["count"] += 1
                    row["size"] += entry.size
                    break
        return rows

    def direct_folder_sizes(self) -> list[dict[str, str | int]]:
        """Size of files directly inside each folder, excluding subfolders."""
        sizes: Counter[str] = Counter()
        counts: Counter[str] = Counter()
        for entry in self.files:
            parent = Path(entry.path).parent.as_posix()
            sizes[parent] += entry.size
            counts[parent] += 1
        return [
            {"path": path, "count": counts[path], "size": sizes[path]}
            for path in sorted(sizes, key=lambda path: (-sizes[path], path))
        ]

    def find_duplicates(self, min_size: int = 1024 * 1024) -> list[DuplicateGroup]:
        """Group files with identical size and SHA-256; largest wasted space first."""
        by_size: dict[int, list[Entry]] = {}
        for entry in self.files:
            if entry.size > 0 and entry.size >= min_size:
                by_size.setdefault(entry.size, []).append(entry)
        by_hash: dict[tuple[int, str], list[str]] = {}
        for size, group in by_size.items():
            if len(group) < 2:
                continue
            for entry in group:
                digest = hashlib.sha256()
                try:
                    with open(Path(self.root, entry.path), "rb") as handle:
                        while chunk := handle.read(1024 * 1024):
                            digest.update(chunk)
                except OSError:
                    continue
                by_hash.setdefault((size, digest.hexdigest()), []).append(entry.path)
        sets: list[DuplicateGroup] = [
            {
                "size": size,
                "copies": len(paths),
                "wasted": size * (len(paths) - 1),
                "paths": sorted(paths),
            }
            for (size, _), paths in by_hash.items()
            if len(paths) > 1
        ]
        return sorted(sets, key=lambda row: (-row["wasted"], row["paths"][0]))

    def to_dict(self) -> dict[str, object]:
        return {
            **asdict(self),
            "schema_version": 1,
            "file_count": len(self.files),
            "folder_count": self.folder_count,
            "symlink_count": self.symlink_count,
            "total_size": self.total_size,
            "file_types": self.file_types(),
            "folder_sizes": self.folder_sizes(),
            "folder_modifications": self.folder_modifications(),
        }


def compile_exclusions(patterns: tuple[str, ...]) -> list[tuple[re.Pattern[str] | str, bool]]:
    """Parse exclusion patterns into (matcher, folders_only) pairs."""
    return _compile_patterns(patterns, label="exclude")


def _compile_patterns(
    patterns: tuple[str, ...], *, label: str
) -> list[tuple[re.Pattern[str] | str, bool]]:
    """Parse include/exclude globs and regexes with optional folder-only suffixes.

    A "re:" prefix means a regular expression searched in the name or relative path;
    anything else is a glob. A trailing "/" limits the pattern to folders.
    """
    parsed: list[tuple[re.Pattern[str] | str, bool]] = []
    for pattern in patterns:
        folders_only = pattern.endswith("/") and len(pattern) > 1
        if folders_only:
            pattern = pattern.rstrip("/")
        if pattern.startswith("re:"):
            try:
                parsed.append((re.compile(pattern[3:]), folders_only))
            except re.error as error:
                raise ValueError(f"Invalid {label} regex {pattern!r}: {error}") from error
        else:
            parsed.append((pattern, folders_only))
    return parsed


def read_ignore_file(path: str | Path) -> list[str]:
    """Read exclusion patterns, one per line; blank lines and # comments are skipped."""
    lines = Path(path).expanduser().read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]


def _matches_patterns(
    rules: list[tuple[re.Pattern[str] | str, bool]], name: str, relative: str, is_dir: bool
) -> bool:
    for matcher, folders_only in rules:
        if folders_only and not is_dir:
            continue
        if isinstance(matcher, str):
            if fnmatch.fnmatchcase(name, matcher) or fnmatch.fnmatchcase(relative, matcher):
                return True
        elif matcher.search(name) or matcher.search(relative):
            return True
    return False


def scan(
    folder: str | Path,
    *,
    exclude: tuple[str, ...] = (),
    include: tuple[str, ...] = (),
    include_hidden: bool = True,
    include_all: bool = False,
    ignore_paths: tuple[Path, ...] = (),
    min_size: int = 0,
    progress: Callable[[ScanProgress], None] | None = None,
    sort_by: SortOrder = "path",
) -> ScanResult:
    """Scan a directory, recording unreadable entries instead of hiding errors.

    Exclusions are globs (or 're:' regexes) matched against an entry's name or
    root-relative POSIX path; a trailing '/' restricts one to folders. Matching folders
    are pruned. Links are counted but never followed or included in byte totals.
    The root itself is not counted as a folder. Unless include_all is set, entries
    not owned by the current user (e.g. system files) are skipped. Without POSIX
    user ids (Windows), system-flagged entries, the Windows folder and other users'
    profiles are skipped. Regular files smaller than min_size bytes are skipped
    and tallied in small_count/small_size.
    Includes use the same syntax. A matching folder includes its descendants;
    unmatched folders are still traversed. Exclusions and other scan limits win.
    """
    started = time.perf_counter()
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")

    has_uid = hasattr(os, "getuid")
    uid = os.getuid() if has_uid and not include_all else None
    skip_system = not has_uid and not include_all
    profile = os.environ.get("USERPROFILE", "") if skip_system else ""
    rules = compile_exclusions(exclude)
    inclusions = _compile_patterns(include, label="include")
    ignored = {path.absolute() for path in ignore_paths}
    entries: list[Entry] = []
    errors: list[ScanError] = []
    excluded_count = 0
    not_owned_count = 0
    small_count = 0
    small_size = 0
    file_count = 0
    folder_count = 0
    total_size = 0
    pending = [(root, not inclusions)]
    while pending:
        directory, inherited_include = pending.pop()
        if progress is not None:
            progress(
                ScanProgress(
                    directory.relative_to(root).as_posix(),
                    file_count,
                    folder_count,
                    total_size,
                    len(pending),
                )
            )
        try:
            with os.scandir(directory) as children:
                for child in children:
                    path = Path(child.path)
                    relative = path.relative_to(root).as_posix()
                    if (
                        path in ignored
                        or (not include_hidden and child.name.startswith("."))
                        or (
                            rules
                            and _matches_patterns(
                                rules, child.name, relative, child.is_dir(follow_symlinks=False)
                            )
                        )
                    ):
                        excluded_count += 1
                        continue
                    try:
                        metadata = child.stat(follow_symlinks=False)
                        if (uid is not None and metadata.st_uid != uid) or (
                            skip_system
                            and (
                                _is_system(child.path, metadata)
                                or _is_other_profile(child.path, profile)
                            )
                        ):
                            not_owned_count += 1
                            continue
                        mode = metadata.st_mode
                        is_dir = stat.S_ISDIR(mode)
                        included = inherited_include or _matches_patterns(
                            inclusions, child.name, relative, is_dir
                        )
                        if is_dir:
                            pending.append((path, included))
                        if not included:
                            continue
                        kind: EntryKind
                        if stat.S_ISLNK(mode):
                            kind = "symlink"
                        elif stat.S_ISDIR(mode):
                            kind = "folder"
                        elif stat.S_ISREG(mode):
                            if metadata.st_size < min_size:
                                small_count += 1
                                small_size += metadata.st_size
                                continue
                            kind = "file"
                        else:
                            kind = "other"
                        entries.append(
                            Entry(
                                relative,
                                kind,
                                metadata.st_size if kind == "file" else 0,
                                metadata.st_mtime,
                            )
                        )
                        if kind == "file":
                            file_count += 1
                            total_size += metadata.st_size
                        elif kind == "folder":
                            folder_count += 1
                    except OSError as error:
                        errors.append(ScanError(relative, str(error)))
                    if progress is not None:
                        progress(ScanProgress(relative, file_count, folder_count, total_size))
        except OSError as error:
            errors.append(ScanError(directory.relative_to(root).as_posix(), str(error)))

    if progress is not None:
        progress(ScanProgress(".", file_count, folder_count, total_size))
    result = ScanResult(
        root=str(root),
        entries=tuple(entries),
        errors=tuple(errors),
        excluded_count=excluded_count,
        not_owned_count=not_owned_count,
        min_size=min_size,
        small_count=small_count,
        small_size=small_size,
        scan_options={
            "exclude": list(exclude),
            "include_hidden": include_hidden,
            "include_all": include_all,
            "min_size": min_size,
            **({"include": list(include)} if include else {}),
        },
        elapsed_seconds=time.perf_counter() - started,
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    return replace(result, entries=tuple(result.sorted_entries(sort_by)))
