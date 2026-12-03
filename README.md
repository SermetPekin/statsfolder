# statsfolder

Scan a folder and get an interactive HTML report: a storage treemap, largest
files, file types with per-folder drilldown, duplicate detection, stale-folder
analysis, and change tracking between scans. Reports are single offline files —
no uploads, no external assets.

Docs: <https://statsfolder.readthedocs.io/> ·
Examples: [USAGE.md](https://github.com/SermetPekin/statsfolder/blob/main/USAGE.md)

## Install

Requires Python 3.11+.

```bash
pip install statsfolder
```

## Usage

```bash
statsfolder ./my-project
```

Saves `my-project-statsfolder-report.html` in the current directory and opens it
in your browser (`--no-open` to skip, `-o FILE` to pick the path).

```bash
# quick stats in the terminal, no report file
statsfolder ./my-project --summary

# find files by pattern, largest first
statsfolder ./Downloads --include "*.exe" --sort size

# skip dependencies and caches
statsfolder . --exclude .git --exclude node_modules --exclude "*cache*/"

# find duplicate files (reads contents, slower)
statsfolder ./my-project --duplicates

# save a baseline, then see what changed later
statsfolder ./my-project --json -o scans/baseline.json
statsfolder ./my-project --compare scans/baseline.json -o changes.html
```

Exclude patterns can also live in a `.statsfolderignore` file in the scanned
folder. Patterns are globs or `re:` regexes, matched against names or relative
paths; a trailing `/` matches folders only.

## The report

- **Treemap** — drill into folders or file types by size.
- **Storage composition** — click an extension to rank the folders containing
  those files, largest first.
- **Largest files**, age/size buckets, and duplicate sets (with `--duplicates`).
- **Explorer** — search, filter, and sort every entry; export any view as CSV.
- **Folder timeline and activity** — find big folders untouched for 6+ months.
- **Comparison** — new/removed/changed files, folder growth, and file-type
  growth against a saved JSON baseline (by size and mtime, not content hashes).

## Options

| Option | Description |
| --- | --- |
| `-o`, `--output FILE` | Output path. |
| `--include PATTERN` | Only matching entries (matching folders include contents); repeatable. |
| `--exclude PATTERN` | Skip matching entries; repeatable. |
| `--ignore-file FILE` | Load exclude patterns from a file. |
| `--sort path\|size\|modified` | Order for report, JSON, and CSV output. |
| `--min-size SIZE` | Ignore files below SIZE (e.g. `10KB`, `1.5MB`). |
| `--exclude-hidden` | Skip dotfiles and dotfolders. |
| `-a`, `--all` | Include entries not owned by you. |
| `--duplicates` | Hash same-sized files (≥ `--min-duplicate-mb`, default 1). |
| `--json` / `--csv` | Write JSON or CSV inventory instead of HTML. |
| `--summary` | Print stats to the terminal; write nothing. |
| `--compare SNAPSHOT` | Diff against a saved JSON scan of the same folder. |
| `--timestamp` | Timestamp output filenames to keep history. |
| `--progress` / `--no-progress` | Toggle scan progress output. |
| `--streamlit` | Launch the optional dashboard (`pip install "statsfolder[streamlit]"`). |

`statsfolder --help` shows the full list with examples.

## Python API

```python
from statsfolder import scan, write_report

result = scan("./my-project", exclude=(".git", ".venv"))
print(f"{len(result.files):,} files, {result.total_size:,} bytes")
write_report(result, "reports/project.html")
```

Also available: `render_report()`, `result.to_dict()`, `load_snapshot()`,
`compare_scans()`, and a `progress=` callback for `scan()`.

## Notes

- Sizes are logical bytes, not disk usage. Folder totals include subfolders.
- Symlinks are recorded but never followed. Only your own entries are scanned
  by default (`--all` to widen).
- Exit codes: `0` complete, `1` fatal, `2` partial (unreadable entries warned).
- Reports contain paths, sizes, and dates — review before sharing. Only
  `--duplicates` reads file contents.

## License

Copyright (C) 2026 Sermet Pekin. GPL-3.0-or-later — see
[LICENSE](https://github.com/SermetPekin/statsfolder/blob/main/LICENSE).
