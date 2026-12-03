# Duplicates

```bash
statsfolder ./my-project --duplicates
statsfolder ./my-project --duplicates --min-duplicate-mb 10
```

Same-sized files are compared with SHA-256. By default only files of at least
1 MiB are checked. This reads file contents, so it can be slower. Results
appear in the HTML report (and wasted-space totals with `--summary`). Nothing
is deleted.
