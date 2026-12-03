from __future__ import annotations

import json
import os
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import pytest

from statsfolder import compare_scans, load_snapshot, render_report, scan, write_report
from statsfolder.cli import main


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "nested" / "deep").mkdir(parents=True)
    (tmp_path / "empty-folder").mkdir()
    (tmp_path / "readme.TXT").write_bytes(b"abc")
    (tmp_path / "nested" / "deep" / "data.txt").write_bytes(b"1234567")
    (tmp_path / "nested" / "empty").touch()
    (tmp_path / ".hidden").write_bytes(b"xx")
    return tmp_path


def test_recursive_statistics_and_folder_aggregation(tree: Path) -> None:
    result = scan(tree)
    assert len(result.files) == 4
    assert result.folder_count == 3
    assert result.total_size == 12
    assert result.empty_file_count == 1
    assert result.errors == ()
    assert result.file_types() == [
        {"extension": ".txt", "count": 2, "size": 10},
        {"extension": "(no extension)", "count": 2, "size": 2},
    ]
    folders = {row["path"]: (row["count"], row["size"]) for row in result.folder_sizes()}
    assert folders == {
        ".": (4, 12),
        "nested": (2, 7),
        "nested/deep": (1, 7),
        "empty-folder": (0, 0),
    }
    assert result.largest_files(1)[0].path == "nested/deep/data.txt"
    assert json.loads(json.dumps(result.to_dict()))["total_size"] == 12


def _embedded(html: str, element_id: str) -> list[list[Any]]:
    block = html.split(f'id="{element_id}">', 1)[1].split("</script>", 1)[0]
    return json.loads(block)


def test_large_scan_report_stays_compact(tmp_path: Path) -> None:
    for index in range(2000):
        (tmp_path / f"file-{index}.txt").write_bytes(b"x")
    html = render_report(scan(tmp_path))
    assert html.count("<tr") < 100
    assert len(_embedded(html, "entries-data")) == 2000
    assert len(html) < 400_000


def test_report_preserves_extension_identity_for_file_type_drilldown(tmp_path: Path) -> None:
    from statsfolder.scanner import Entry

    entries = (
        Entry("root.zip", "file", 100, 1_700_000_000),
        Entry("folder/UPPER.ZIP", "file", 500, 1_600_000_000),
        Entry("folder/README", "file", 0, 0),
        Entry("folder/.hidden", "file", 0, 0),
        Entry("folder/trailing.", "file", 0, 0),
        Entry("folder.zip", "folder", 0, 0),
        Entry("link.zip", "symlink", 0, 0),
    )
    result = replace(scan(tmp_path), entries=entries)
    html = render_report(result)
    extensions = [row["extension"] for row in result.file_types()]
    data = _embedded(html, "entries-data")
    assert {row[0]: extensions[row[4]] for row in data if row[1] == 0} == {
        entry.path: entry.extension for entry in entries if entry.kind == "file"
    }
    assert all(row[4] == -1 for row in data if row[1] != 0)
    assert '<option value="(no extension)">' in html
    assert 'data-extension=".zip"' in html


def test_report_exposes_rare_extensions_and_escapes_drilldown_labels(tmp_path: Path) -> None:
    from statsfolder.scanner import Entry

    malicious = "<img src=x onerror=alert(1)>"
    entries = tuple(Entry(f"file.type{index:02}", "file", 100, 0) for index in range(20)) + (
        Entry("rare/empty.rare", "file", 0, 0),
        Entry(f"unsafe/evil.{malicious}", "file", 0, 0),
    )
    result = replace(scan(tmp_path), entries=entries)
    html = render_report(result)
    assert '<option value=".rare">.rare</option>' in html
    assert malicious not in html
    assert '<option value=".&lt;img src=x onerror=alert(1)&gt;">' in html
    assert len(_embedded(html, "entries-data")) == len(entries)
    assert 'data-extension=".rare"' not in html


def test_folder_modifications_sort_dates_and_track_descendant_files(tree: Path) -> None:
    os.utime(tree / "nested" / "deep" / "data.txt", (1_750_000_000, 1_750_000_000))
    os.utime(tree / "nested" / "empty", (0, 0))
    (tree / "nested" / "link").symlink_to(tree / "readme.TXT")
    os.utime(tree / "nested", (1_600_000_000, 1_600_000_000))
    os.utime(tree / "nested" / "deep", (1_700_000_000, 1_700_000_000))
    os.utime(tree / "empty-folder", (1_500_000_000, 1_500_000_000))
    result = scan(tree)
    rows = result.folder_modifications()
    assert [row["path"] for row in rows] == ["empty-folder", "nested", "nested/deep"]
    assert rows[1] == {
        "path": "nested",
        "modified": 1_600_000_000,
        "latest_file_modified": 1_750_000_000,
        "count": 2,
        "size": 7,
    }
    assert rows[0]["latest_file_modified"] is None
    filtered = scan(tree, exclude=("nested/deep",)).folder_modifications()
    assert filtered[1]["latest_file_modified"] == 0
    assert filtered[1]["count"] == 1
    assert result.to_dict()["folder_modifications"] == rows
    data = _embedded(render_report(result), "folders-data")
    assert [row[0] for row in data] == ["empty-folder", "nested", "nested/deep"]
    assert data[1] == ["nested", 1_600_000_000, 1_750_000_000, 2, 7]
    assert data[0][2] is None


def test_folder_timeline_includes_all_folders_and_handles_empty_root(tmp_path: Path) -> None:
    assert "No subfolders found." in render_report(scan(tmp_path))
    for index in range(25):
        folder = tmp_path / f"folder-{index:02}"
        folder.mkdir()
        os.utime(folder, (1_500_000_000, 1_500_000_000))
    result = scan(tmp_path)
    rows = result.folder_modifications()
    assert [row["path"] for row in rows] == [f"folder-{index:02}" for index in range(25)]
    assert len(_embedded(render_report(result), "folders-data")) == 25


def test_exclusions_prune_subtrees_and_hidden_entries(tree: Path) -> None:
    result = scan(tree, exclude=("nested", "*.TXT"), include_hidden=False)
    assert not result.files
    assert result.folder_count == 1
    assert result.excluded_count == 3
    relative = scan(tree, exclude=("nested/deep",))
    assert "nested/deep/data.txt" not in {entry.path for entry in relative.entries}
    assert relative.total_size == 5


def test_include_patterns_find_nested_files_and_combine_as_alternatives(tree: Path) -> None:
    (tree / "nested" / "deep" / "tool.exe").write_bytes(b"12345")
    (tree / "nested" / "deep" / "other.EXE").write_bytes(b"12")
    events = []
    result = scan(tree, include=("*.exe", "*.TXT"), progress=events.append, sort_by="size")
    assert [entry.path for entry in result.entries] == [
        "nested/deep/tool.exe",
        "readme.TXT",
    ]
    assert result.total_size == 8
    assert result.folder_count == 0
    assert events[-1].files == 2 and events[-1].total_size == 8
    insensitive = scan(tree, include=("re:(?i)^nested/.+[.]exe$",))
    assert {entry.path for entry in insensitive.files} == {
        "nested/deep/tool.exe",
        "nested/deep/other.EXE",
    }
    assert scan(tree, include=("*.missing",)).entries == ()


def test_matching_folder_includes_descendants_but_scan_limits_still_apply(tmp_path: Path) -> None:
    cache = tmp_path / "outer" / "cache"
    (cache / "deep").mkdir(parents=True)
    (cache / "ignored").mkdir()
    (cache / "deep" / "keep.bin").write_bytes(b"123456")
    (cache / "deep" / "tiny.bin").write_bytes(b"x")
    (cache / "ignored" / "skip.bin").write_bytes(b"123456789")
    (cache / ".hidden").write_bytes(b"123")
    (tmp_path / "outside.bin").write_bytes(b"123")
    (tmp_path / "cache").write_bytes(b"123")
    (cache / "link").symlink_to(tmp_path, target_is_directory=True)
    result = scan(
        tmp_path,
        include=("cache/",),
        exclude=("ignored/",),
        include_hidden=False,
        min_size=2,
    )
    assert {entry.path for entry in result.entries} == {
        "outer/cache",
        "outer/cache/deep",
        "outer/cache/deep/keep.bin",
        "outer/cache/link",
    }
    assert result.total_size == 6 and result.symlink_count == 1
    assert result.small_count == 1 and result.small_size == 1
    assert result.excluded_count == 2
    assert result.folder_activity()[0]["size"] == 6


def test_cli_include_filter_sorts_json_and_html_and_preserves_snapshot_settings(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    (source / "deep").mkdir(parents=True)
    (source / "deep" / "z.exe").write_bytes(b"12345")
    (source / "a.exe").write_bytes(b"123")
    (source / "skip.txt").write_bytes(b"123456789")
    output = tmp_path / "result.json"
    options = [str(source), "--include", "*.exe", "--sort", "size"]
    assert main([*options, "--json", "-o", str(output)]) == 0
    data = json.loads(output.read_text())
    assert [(entry["path"], entry["size"]) for entry in data["entries"]] == [
        ("deep/z.exe", 5),
        ("a.exe", 3),
    ]
    restored = load_snapshot(output)
    assert restored.scan_options["include"] == ["*.exe"]
    assert compare_scans(restored, scan(source, include=("*.exe",))).warnings == ()
    assert compare_scans(restored, scan(source)).warnings
    html_output = tmp_path / "result.html"
    assert main([*options, "--no-open", "-o", str(html_output)]) == 0
    html = html_output.read_text()
    assert [row[0] for row in _embedded(html, "entries-data")] == ["deep/z.exe", "a.exe"]
    assert '<option value="size" selected>' in html
    assert "Filtered scan" in html and "<code>*.exe</code>" in html


def test_include_regex_error_does_not_replace_existing_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "report.html"
    output.write_text("keep this")
    assert main([str(tmp_path), "--include", "re:[", "-o", str(output)]) == 1
    assert "Invalid include regex" in capsys.readouterr().err
    assert output.read_text() == "keep this"


def test_size_and_modified_sort_use_subtree_bytes_and_deterministic_ties(tree: Path) -> None:
    for path in (tree / "nested", tree / "nested" / "deep"):
        os.utime(path, (1_500_000_000, 1_500_000_000))
    os.utime(tree / ".hidden", (1_900_000_000, 1_900_000_000))
    result = scan(tree, sort_by="size")
    assert [entry.path for entry in result.entries[:3]] == [
        "nested",
        "nested/deep",
        "nested/deep/data.txt",
    ]
    assert result.sorted_entries("modified")[0].path == ".hidden"
    assert result.sorted_entries("path") == list(scan(tree).entries)
    # Sorting does not change the scan's filter settings or comparison results.
    baseline = scan(tree)
    assert baseline.scan_options == result.scan_options
    assert compare_scans(baseline, result).warnings == ()
    assert compare_scans(baseline, result).files == ()


def test_comparison_tracks_file_type_growth(tmp_path: Path) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "a.zst").write_bytes(b"x" * 100)
    (folder / "b.txt").write_bytes(b"y" * 10)
    (folder / "keep.bin").write_bytes(b"k" * 7)
    baseline = scan(folder)
    (folder / "c.zst").write_bytes(b"x" * 400)
    (folder / "b.txt").unlink()
    (folder / "new.log").write_bytes(b"z" * 5)
    comparison = compare_scans(baseline, scan(folder))
    assert [
        (row.extension, row.before_count, row.after_count, row.size_delta)
        for row in comparison.types
    ] == [
        (".zst", 1, 2, 400),
        (".log", 0, 1, 5),
        (".txt", 1, 0, -10),
    ]
    assert comparison.types[0].before_size == 100
    assert comparison.types[0].after_size == 500
    assert json.loads(json.dumps(asdict(comparison)))["types"][0]["extension"] == ".zst"
    html = render_report(scan(folder), comparison=comparison)
    assert "File type growth and shrinkage" in html
    assert html.count("<td>.zst</td>") == 1
    empty = compare_scans(baseline, baseline)
    assert empty.types == ()
    assert "No file type changes." in render_report(scan(folder), comparison=empty)


def test_cli_summary_prints_stats_without_writing_report(
    tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    assert main([str(tree), "--summary"]) == 0
    out = capsys.readouterr().out
    assert "Top file types" in out and ".txt" in out
    assert "Largest files" in out and "nested/deep/data.txt" in out
    assert "Report:" not in out
    assert list(workdir.iterdir()) == []
    baseline = tmp_path / "baseline.json"
    assert main([str(tree), "--json", "-o", str(baseline)]) == 0
    (tree / "nested" / "big.zst").write_bytes(b"x" * 50)
    capsys.readouterr()
    assert main([str(tree), "--summary", "--compare", str(baseline)]) == 0
    out = capsys.readouterr().out
    assert "File type changes" in out and ".zst" in out and "+50 B" in out
    for forbidden in ("--json", "-o x.html", "--timestamp", "--streamlit"):
        with pytest.raises(SystemExit):
            main([str(tree), "--summary", *forbidden.split()])


def test_symlinks_are_recorded_without_following_cycles_or_broken_targets(tree: Path) -> None:
    (tree / "cycle").symlink_to(tree, target_is_directory=True)
    (tree / "file-link").symlink_to(tree / "readme.TXT")
    (tree / "broken").symlink_to(tree / "missing")
    result = scan(tree)
    assert result.symlink_count == 3
    assert result.total_size == 12
    assert len(result.entries) == 10
    assert result.errors == ()


def test_unreadable_subtree_is_an_explicit_partial_scan(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = os.scandir

    def denied(path: str | Path) -> os.ScandirIterator[str]:
        if Path(path).name == "nested":
            raise PermissionError("Access denied")
        return original(path)

    monkeypatch.setattr(os, "scandir", denied)
    result = scan(tree)
    assert result.total_size == 5
    assert len(result.errors) == 1
    assert result.errors[0].path == "nested"
    assert "Access denied" in result.errors[0].message
    assert "Partial results" in render_report(result)
    assert main([str(tree), "-o", str(tree / "partial.html")]) == 2


def test_missing_and_non_directory_roots_fail(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        scan(tmp_path / "missing")
    file = tmp_path / "file"
    file.touch()
    with pytest.raises(NotADirectoryError):
        scan(file)


def test_html_escapes_paths_and_title_and_has_no_network_assets(tmp_path: Path) -> None:
    name = "file & report.txt"
    (tmp_path / name).write_bytes(b"x")
    html = render_report(scan(tmp_path), title="<script>alert(1)</script>")
    assert name not in html
    assert "file &amp; report.txt" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script src=" not in html
    assert "<link " not in html
    assert 'id="explorer"' in html


def test_empty_folder_report_and_atomic_output(tmp_path: Path) -> None:
    result = scan(tmp_path)
    output = write_report(result, tmp_path / "reports" / "empty.html")
    assert "No regular files found." in output.read_text()
    assert "0 B" in output.read_text()
    assert list(output.parent.glob("*.tmp")) == []


def test_cli_html_and_json_exclude_previous_output(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    html = tree / "report.html"
    html.write_bytes(b"old report" * 100)
    assert main([str(tree), "-o", str(html)]) == 0
    assert "12 B" in capsys.readouterr().out
    assert "<!doctype html>" in html.read_text()
    output = tree / "inventory.json"
    output.write_text("{}")
    assert main([str(tree), "--json", "-o", str(output), "--exclude", "report.html"]) == 0
    data = json.loads(output.read_text())
    assert data["file_count"] == 4
    assert data["total_size"] == 12
    assert data["excluded_count"] == 2


def test_cli_fatal_error_is_not_reported_as_success(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "missing")]) == 1
    assert "statsfolder:" in capsys.readouterr().err


def test_cli_reports_missing_streamlit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("statsfolder.cli.importlib.util.find_spec", lambda name: None)
    assert main(["--streamlit"]) == 1


def test_cli_launches_streamlit_with_scan_options(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr("statsfolder.cli.importlib.util.find_spec", lambda name: object())

    def launch(command: list[str]) -> int:
        calls.append(command)
        return 0

    monkeypatch.setattr("statsfolder.cli.subprocess.call", launch)
    assert main(["some-folder", "--streamlit", "--exclude", ".git", "--exclude-hidden"]) == 0
    assert calls[0][1:4] == ["-m", "streamlit", "run"]
    assert "--server.address=127.0.0.1" in calls[0]
    assert "--browser.gatherUsageStats=false" in calls[0]
    assert calls[0][7:] == ["--", "some-folder", "--exclude", ".git", "--exclude-hidden"]
    assert main(["some-folder", "--streamlit", "--include", "*.exe", "--sort", "size"]) == 0
    assert calls[1][7:] == ["--", "some-folder", "--include", "*.exe", "--sort", "size"]


def test_scan_skips_foreign_owned_entries_unless_all(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "mine.txt").write_text("x")
    monkeypatch.setattr(os, "getuid", lambda: os.stat(tmp_path).st_uid + 1, raising=False)
    assert scan(tmp_path).files == ()
    assert len(scan(tmp_path, include_all=True).files) == 1


def test_is_system_detects_windows_system_attribute() -> None:
    from types import SimpleNamespace

    from statsfolder.scanner import _is_system

    assert _is_system("x", SimpleNamespace(st_file_attributes=0x4))  # type: ignore[arg-type]
    assert not _is_system("x", SimpleNamespace(st_file_attributes=0x20))  # type: ignore[arg-type]


def test_not_owned_entries_counted_separately(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "a.txt").write_text("x")
    monkeypatch.setattr(os, "getuid", lambda: os.stat(tmp_path).st_uid + 1, raising=False)
    result = scan(tmp_path, exclude=("nothing",))
    assert (result.not_owned_count, result.excluded_count) == (1, 0)
    assert scan(tmp_path, include_all=True).not_owned_count == 0


def test_is_other_profile_only_matches_foreign_user_folders() -> None:
    from statsfolder.scanner import _is_other_profile

    me = r"C:\Users\Me"
    assert _is_other_profile(r"C:\Users\Alice", me)
    assert not _is_other_profile(r"c:\users\me", me)
    assert not _is_other_profile(r"C:\Users\Public", me)
    assert not _is_other_profile(r"C:\Users\Alice\Docs", me)
    assert not _is_other_profile(r"C:\Users\Alice", "")


def test_age_size_buckets_duplicates_and_report(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "x.bin").write_bytes(b"1" * 2_000_000)
    (tmp_path / "b" / "y.bin").write_bytes(b"1" * 2_000_000)
    (tmp_path / "b" / "z.bin").write_bytes(b"2" * 2_000_000)
    result = scan(tmp_path)
    dups = result.find_duplicates()
    assert len(dups) == 1 and dups[0]["wasted"] == 2_000_000
    assert sum(r["count"] for r in result.age_buckets()) == 3
    assert sum(r["count"] for r in result.size_buckets()) == 3
    assert result.direct_folder_sizes()[0]["path"] == "b"
    assert result.median_file_size == 2_000_000
    html = render_report(result, duplicates=dups)
    assert "Duplicate files" in html and "By age" in html


def test_min_size_skips_small_files(tmp_path):
    from statsfolder.cli import parse_size

    (tmp_path / "small.txt").write_bytes(b"x" * 10)
    (tmp_path / "big.txt").write_bytes(b"x" * 2048)
    result = scan(tmp_path, min_size=parse_size("1KB"))
    assert [e.path for e in result.files] == ["big.txt"]
    assert (result.small_count, result.small_size) == (1, 10)
    assert "1 files under 1.00 KiB ignored" in render_report(result)


def test_snapshot_comparison_detects_metadata_changes_and_folder_growth(tmp_path: Path) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "nested").mkdir()
    (folder / "nested" / "changed").write_bytes(b"abc")
    (folder / "removed").write_bytes(b"12345")
    (folder / "metadata-only").touch()
    baseline = scan(folder)
    snapshot = tmp_path / "baseline.json"
    snapshot.write_text(json.dumps(baseline.to_dict()))
    (folder / "nested" / "changed").write_bytes(b"abcdefgh")
    (folder / "removed").unlink()
    (folder / "new").write_bytes(b"12")
    old_mtime = (folder / "metadata-only").stat().st_mtime
    os.utime(folder / "metadata-only", (old_mtime + 10, old_mtime + 10))
    comparison = compare_scans(load_snapshot(snapshot), scan(folder))
    assert comparison.size_delta == 2
    assert {row.path: row.status for row in comparison.files} == {
        "nested/changed": "changed",
        "metadata-only": "changed",
        "removed": "removed",
        "new": "new",
    }
    assert comparison.count("changed") == 2
    assert comparison.warnings == ()
    assert [(row.path, row.size_delta) for row in comparison.folders] == [("nested", 5), (".", 2)]
    html = render_report(scan(folder), comparison=comparison)
    assert "Changes since previous scan" in html
    assert _embedded(html, "changes-data") == [
        ["metadata-only", "changed", 0, 0],
        ["nested/changed", "changed", 3, 8],
        ["new", "new", None, 2],
        ["removed", "removed", 5, None],
    ]


def test_comparison_warns_about_partial_and_filtered_scans(tree: Path) -> None:
    from statsfolder.scanner import ScanError

    baseline = scan(tree)
    partial = replace(
        scan(tree, exclude=("nested",)), errors=(ScanError("nested", "Access denied"),)
    )
    assert len(compare_scans(baseline, partial).warnings) == 2
    assert compare_scans(replace(baseline, scan_options={}), baseline).warnings
    with pytest.raises(ValueError, match="different root"):
        compare_scans(baseline, scan(tree / "nested"))
    assert compare_scans(baseline, baseline).files == ()
    assert compare_scans(baseline, baseline).folders == ()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("path", "../escape"),
        ("path", "/absolute"),
        ("path", "a/../b"),
        ("path", "."),
        ("kind", "invalid"),
        ("size", -1),
        ("size", True),
        ("modified", 10**400),
        ("modified", float("nan")),
        ("modified", float("inf")),
        ("modified", "yesterday"),
    ],
)
def test_snapshot_rejects_invalid_entries(tmp_path: Path, field: str, value: object) -> None:
    from statsfolder.scanner import Entry

    result = replace(scan(tmp_path), entries=(Entry("file", "file", 1, 0),))
    data = json.loads(json.dumps(result.to_dict()))
    data["entries"][0][field] = value
    snapshot = tmp_path / "invalid.json"
    snapshot.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_snapshot(snapshot)


def test_snapshot_rejects_duplicate_paths_and_supports_legacy_exports(tmp_path: Path) -> None:
    (tmp_path / "file").touch()
    data = json.loads(json.dumps(scan(tmp_path).to_dict()))
    data.pop("schema_version")
    data.pop("scan_options")
    snapshot = tmp_path / "baseline.json"
    snapshot.write_text(json.dumps(data))
    assert load_snapshot(snapshot).files[0].path == "file"
    data["entries"].append(data["entries"][0])
    snapshot.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Duplicate snapshot"):
        load_snapshot(snapshot)
    snapshot.write_text('{"schema_version": 2}')
    with pytest.raises(ValueError, match="Unsupported"):
        load_snapshot(snapshot)


def test_folder_activity_propagates_nested_changes_and_retains_empty_folders(tree: Path) -> None:
    for path in [tree / "nested" / "deep" / "data.txt", tree / "nested" / "empty"]:
        os.utime(path, (1_600_000_000, 1_600_000_000))
    os.utime(tree / "nested" / "deep", (1_700_000_000, 1_700_000_000))
    os.utime(tree / "nested", (1_500_000_000, 1_500_000_000))
    os.utime(tree / "empty-folder", (1_400_000_000, 1_400_000_000))
    result = scan(tree)
    activity = result.folder_activity(now=1_700_000_000 + 365 * 86400)
    assert activity[0]["path"] == "empty-folder"
    rows = {row["path"]: row for row in activity}
    assert rows["nested"]["latest_activity"] == 1_700_000_000
    assert rows["nested"]["age_days"] == 365
    assert rows["nested"]["size"] == 7
    assert rows["nested/deep"]["age_days"] == 365
    assert rows["empty-folder"]["count"] == 0
    assert rows["empty-folder"]["size"] == 0
    assert all(row["age_days"] == 0 for row in result.folder_activity(now=0))
    assert len(_embedded(render_report(result), "activity-data")) == 3


def test_progress_reports_final_totals_and_cancellation_propagates(tree: Path) -> None:
    from statsfolder.scanner import ScanProgress

    events: list[ScanProgress] = []
    result = scan(tree, progress=events.append)
    assert events[0].files == 0
    assert events[-1].files == len(result.files)
    assert events[-1].folders == result.folder_count
    assert events[-1].total_size == result.total_size

    def cancel(event: ScanProgress) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        scan(tree, progress=cancel)


def test_timestamped_output_preserves_history_and_progress_is_optional(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "file").write_bytes(b"abc")
    monkeypatch.chdir(tmp_path)
    for _ in range(2):
        assert main([str(folder), "--timestamp", "--no-open", "--progress"]) == 0
        assert "Scanning [" in capsys.readouterr().err
    html_reports = list(tmp_path.glob("source-statsfolder-report-*.html"))
    assert len(html_reports) == 2
    assert all(report.name.endswith("Z.html") for report in html_reports)
    assert (
        main(
            [
                str(folder),
                "--timestamp",
                "--json",
                "--no-progress",
                "-o",
                str(tmp_path / "custom.json"),
            ]
        )
        == 0
    )
    assert "Scanning [" not in capsys.readouterr().err
    assert len(list(tmp_path.glob("custom-*.json"))) == 1
    assert not (tmp_path / "custom.json").exists()


def test_comparison_html_escapes_snapshot_paths(tmp_path: Path) -> None:
    from statsfolder.scanner import Entry

    baseline = scan(tmp_path)
    malicious = "<script>alert(1)</script>"
    current = replace(baseline, entries=(Entry(malicious, "file", 1, 0),))
    html = render_report(current, comparison=compare_scans(baseline, current))
    assert malicious not in html
    assert _embedded(html, "changes-data")[0][0] == malicious


def test_cli_cancellation_preserves_existing_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "existing.html"
    output.write_text("keep this")

    def cancel(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("statsfolder.cli.scan", cancel)
    assert main([str(tmp_path), "-o", str(output), "--no-open"]) == 130
    assert output.read_text() == "keep this"
    assert "cancelled" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.tmp"))


def test_cli_comparison_workflow_and_invalid_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "file").write_bytes(b"first")
    baseline = tmp_path / "baseline.json"
    assert main([str(folder), "--json", "-o", str(baseline)]) == 0
    (folder / "file").write_bytes(b"longer content")
    output = tmp_path / "comparison.json"
    assert main([str(folder), "--compare", str(baseline), "--json", "-o", str(output)]) == 0
    data = json.loads(output.read_text())
    assert data["comparison"]["files"][0]["status"] == "changed"
    assert data["comparison"]["size_delta"] == 9
    assert main([str(folder), "--compare", str(baseline), "-o", str(tmp_path / "diff.html")]) == 0
    assert "Changes since previous scan" in (tmp_path / "diff.html").read_text()
    before = baseline.read_text()
    assert main([str(folder), "--compare", str(baseline), "--json", "-o", str(baseline)]) == 1
    assert baseline.read_text() == before
    baseline.write_text("not JSON")
    assert main([str(folder), "--compare", str(baseline), "-o", str(tmp_path / "bad.html")]) == 1
    assert not (tmp_path / "bad.html").exists()
    assert "statsfolder:" in capsys.readouterr().err


@pytest.mark.parametrize("as_json", [False, True])
def test_timestamp_preserves_history_with_default_and_custom_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool
) -> None:
    from datetime import UTC, datetime, timedelta

    folder = tmp_path / "project"
    folder.mkdir()
    monkeypatch.chdir(tmp_path)
    dates = iter(
        [datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC) + timedelta(microseconds=i) for i in range(3)]
    )

    class Clock:
        @classmethod
        def now(cls, tz: object) -> datetime:
            return next(dates)

    monkeypatch.setattr("statsfolder.cli.datetime", Clock)
    options = ["--json"] if as_json else ["--no-open"]
    extension = "json" if as_json else "html"
    for _ in range(2):
        assert main([str(folder), "--timestamp", *options]) == 0
    assert len(list(tmp_path.glob(f"project-statsfolder-report-*.{extension}"))) == 2
    custom = tmp_path / f"report.{extension}"
    custom.write_text("previous report")
    assert main([str(folder), "--timestamp", "-o", str(custom), *options]) == 0
    assert custom.read_text() == "previous report"
    assert (tmp_path / f"report-20261130T120000000002Z.{extension}").is_file()


def test_cli_progress_is_opt_in_for_non_terminal_output(
    tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "scan.html"
    assert main([str(tree), "-o", str(output), "--progress", "--no-open"]) == 0
    assert "Scanning [" in capsys.readouterr().err
    assert main([str(tree), "-o", str(output), "--no-progress", "--no-open"]) == 0
    assert "Scanning [" not in capsys.readouterr().err


def test_cli_csv_writes_machine_readable_inventory(tmp_path: Path) -> None:
    import csv

    folder = tmp_path / "data"
    (folder / "sub").mkdir(parents=True)
    (folder / "small.TXT").write_text("hi")
    (folder / "sub" / "big.bin").write_bytes(b"x" * 10)
    output = tmp_path / "out.csv"
    assert main([str(folder), "--csv", "--sort", "size", "-o", str(output), "--no-open"]) == 0
    rows = list(csv.DictReader(output.open(encoding="utf-8")))
    assert [(r["path"], r["kind"], r["size"], r["file_count"]) for r in rows] == [
        ("sub", "folder", "10", "1"),
        ("sub/big.bin", "file", "10", "1"),
        ("small.TXT", "file", "2", "1"),
    ]
    assert rows[1]["name"] == "big.bin" and rows[1]["parent"] == "sub"
    assert rows[2]["extension"] == ".txt" and rows[2]["parent"] == "."
    with pytest.raises(SystemExit):
        main([str(folder), "--csv", "--json"])
