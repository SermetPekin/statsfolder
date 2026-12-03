# statsfolder: quick usage examples

Install with `pip install statsfolder`. Replace the example paths with your own;
quote paths containing spaces.

## Create your first report

```bash
statsfolder ./Downloads
statsfolder "path/to/My Photos"
```

The HTML report opens automatically and works offline. Scanning `./Downloads`
saves `Downloads-statsfolder-report.html` in your current directory.
Run `statsfolder` with no path to scan the current directory.

## Find executables, largest first

> Requires **statsfolder 0.1.12 or newer**. Upgrade with
> `pip install --upgrade statsfolder`.

```bash
statsfolder ./Downloads --include "*.exe" --sort size
```

Search several types, or use a case-insensitive regex to also match `.EXE`:

```bash
statsfolder ./Downloads --include "*.exe" --include "*.dll" --sort size
statsfolder ./Downloads --include "re:(?i)[.]exe$" --sort size
```

Patterns match names or relative paths. Globs are case-sensitive; quote them so
your shell does not expand them. Unmatched folders are still searched.
Other sort choices are `--sort path` (default) and `--sort modified` (newest first).
Sorting sets the initial HTML explorer order and the entry order in JSON.

## Explore matching folders and their contents

```bash
statsfolder ./my-project --include "*cache*/" --sort size
```

A trailing `/` matches folders only. **Matching folders include their contents**,
even when individual files do not match. Folder sizes count included regular
files recursively; parent and child totals overlap.

## Skip noise and focus on large files

```bash
statsfolder ./my-project --exclude .git --exclude .venv --exclude node_modules
statsfolder ./Downloads --min-size 100MB --exclude-hidden
```

Exclusions always win, including inside matching folders. Sizes use 1024-based
units. Save recurring exclusions in a `.statsfolderignore` file in the scanned
folder, one pattern per line.

## Save reports without opening a browser

```bash
statsfolder ./Downloads --no-open -o reports/downloads.html
statsfolder ./Downloads --timestamp -o reports/downloads.html
```

Existing output files are replaced unless you use `--timestamp` or a different
filename. Keep report folders outside the scanned tree, or exclude them.

## Export data for other tools

```bash
statsfolder ./Downloads --json -o inventory.json
statsfolder ./Downloads --csv --sort size -o largest-first.csv
```

The CSV has one row per entry (`path,name,parent,kind,extension,size,file_count,modified`)
in `--sort` order. Folder rows hold totals for everything inside them.

## Compare with an earlier scan

```bash
statsfolder ./my-project --json -o scans/baseline.json
# Later, after the folder has changed:
statsfolder ./my-project --compare scans/baseline.json -o reports/changes.html
```

Use the same root folder and filters for both scans. Changes are detected by path,
size, and modification time, not file contents. Renames appear as removed/new files.
The HTML comparison also shows which **file types** grew the most since the baseline.
Here, `scans` and `reports` are outside `my-project`.

## Quick stats in the terminal

Working over SSH or scripting? Skip the report file entirely
(requires statsfolder 0.1.13 or newer):

```bash
statsfolder ./my-project --summary
statsfolder ./my-project --summary --compare scans/baseline.json
```

Prints totals, top file types with shares, and the largest files. The second
form also lists the file types that changed most since the baseline.

## Check duplicates

```bash
statsfolder ./Downloads --duplicates
```

This reads file contents and may take longer. By default, only files of at least
1 MiB are checked. Nothing is deleted.

## Use the report

- **Storage treemap:** select folders or file types to drill down.
- **Where these file types live:** choose `.exe`, `.zip`, or another extension;
  expand a containing folder to see its matching files, largest first.
- **File & folder explorer:** search paths, choose **Files**, and sort
  **Largest first**. Its search is plain text, not glob/regex.
- **Export CSV:** download all matching rows, including those beyond the current page.

## Prefer a live dashboard?

```bash
pip install "statsfolder[streamlit]"
statsfolder ./Downloads --streamlit
```

Choose your settings and select **Analyze folder**. Stop the dashboard with
**Ctrl+C**.

By default, scans include only entries owned by you. Add `--all` to include other
owners' or system entries where permissions allow. Symbolic links are never
followed. Use `statsfolder --help` for all options, or
`python -m statsfolder` if the command is not on your PATH.
