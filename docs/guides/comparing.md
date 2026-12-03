# Compare scans

Save a baseline, then compare later:

```bash
statsfolder ./my-project --json -o scans/baseline.json
statsfolder ./my-project --compare scans/baseline.json -o changes.html
```

The comparison shows new, removed and changed files, total size change, folder
growth, and which **file types** grew most. In the terminal:

```bash
statsfolder ./my-project --summary --compare scans/baseline.json
```

Save the current snapshot too:

```bash
statsfolder ./my-project --compare scans/baseline.json --json -o scans/current.json
```

!!! tip
    Use the same root folder and filters for both scans, and keep snapshots
    outside the scanned tree (or `--exclude scans`).

- Changes are detected by **size and modification time**, not content.
- Renames show as one removed plus one new file.
- In a partial scan, a missing file may just be unreadable.
