# Python API

```python
from statsfolder import scan, write_report

result = scan("./my-project", exclude=(".git", ".venv"))
print(f"{len(result.files):,} files, {result.total_size:,} bytes")
write_report(result, "reports/project.html", title="Project audit")
```

| Function | Purpose |
| --- | --- |
| `scan(path, ...)` | Scan a folder; pass `progress=callback` to track it. |
| `write_report(result, path, title=...)` | Write the HTML report. |
| `render_report(result)` | Return the HTML as a string. |
| `result.to_dict()` | JSON-serializable snapshot. |
| `compare_scans(load_snapshot(path), result)` | Compare with a saved snapshot. |
