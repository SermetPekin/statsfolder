# statsfolder

**Your storage, understood.**

Turn any folder into a clear, interactive HTML report. See what's taking up
space, find your largest files, and review folders that haven't changed in a
while, all from one command. Reports work offline, with no external assets or
uploads.

```bash
pip install statsfolder
statsfolder ./my-project
```

## What you can do

| Question | Answer |
| --- | --- |
| Where is my space going? | Interactive treemap, file types, largest folders. |
| Which files are biggest? | Top 20 files and plain-language insights. |
| Which folders are stale? | Folder activity, filtered by inactivity and size. |
| Any duplicates? | Optional analysis with `--duplicates`. |
| What changed since last time? | Compare against a saved JSON scan. |
| No browser? | `--summary` prints highlights in the terminal. |

## Where next

- [Getting started](getting-started.md): install and make your first report.
- [Filter and search](guides/filtering.md): focus on what matters.
- [CLI options](cli.md): every flag in one table.
- [Python API](python-api.md): use statsfolder from code.

statsfolder never deletes your files.
