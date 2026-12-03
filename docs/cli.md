# CLI options

```text
statsfolder [PATH] [options]
```

| Option | What it does |
| --- | --- |
| `-o`, `--output FILE` | Where to save the report. |
| `--title TEXT` | Customize the HTML heading. |
| `--no-open` | Save without opening a browser. |
| `--exclude PATTERN` | Skip matches; repeatable. |
| `--include PATTERN` | Include matches (and matching folders' contents); repeatable. |
| `--sort path\|size\|modified` | Report, JSON and CSV order. |
| `--ignore-file FILE` | Load exclusions from a file. |
| `--exclude-hidden` | Skip dotfiles and dotfolders. |
| `--min-size SIZE` | Ignore smaller files (e.g. `10MB`). |
| `-a`, `--all` | Include other users' and system entries, where permitted. |
| `--duplicates` | Check for duplicate files (HTML only). |
| `--min-duplicate-mb MB` | Minimum size for duplicate checks. |
| `--json` | Save JSON instead of HTML. |
| `--csv` | Save a CSV inventory instead of HTML. |
| `--summary` | Print highlights in the terminal; no file written. |
| `--compare SNAPSHOT` | Compare with a previous JSON scan. |
| `--timestamp` | Add a UTC timestamp to the output filename. |
| `--progress`, `--no-progress` | Force or hide scan progress. |
| `--streamlit` | Launch the live dashboard. |

Run `statsfolder --help` for examples.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Complete. |
| `1` | Fatal error. |
| `2` | Partial scan; unreadable entries listed as warnings. |
| `130` | Cancelled with Ctrl+C. |
