# Getting started

## Install

Requires **Python 3.11 or newer**.

```bash
pip install statsfolder
```

## Your first report

```bash
statsfolder ./my-project
```

The report opens in your browser and is saved as
`my-project-statsfolder-report.html` in the current directory. Run
`statsfolder` with no path to scan the current folder. Quote paths with spaces:

```bash
statsfolder "path/to/My Photos"
```

## Choose where it goes

```bash
statsfolder ./my-project --no-open -o reports/project.html
statsfolder ./my-project --timestamp   # keep every report
```

!!! note
    Existing output files are replaced unless you use `--timestamp` or another
    filename. The output file is excluded from the scan.

## Quick stats in the terminal

On a server or over SSH, skip the file:

```bash
statsfolder ./my-project --summary
```

Prints totals, the top 10 file types, and the 10 largest files.

## Command not found?

```bash
python -m statsfolder ./my-project
```

## Progress and cancel

Progress shows on interactive terminals (`--progress` / `--no-progress`).
Press **Ctrl+C** to cancel (exit code `130`); existing output is never
overwritten by a partial run.
