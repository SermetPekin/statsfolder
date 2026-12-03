# Filter and search

## Include

Find matching entries, largest first:

```bash
statsfolder ./Downloads --include "*.exe" --include "*.dll" --sort size
statsfolder ./Downloads --include "re:(?i)[.]exe$" --sort size
statsfolder ./my-project --include "*cache*/" --sort size
```

- Patterns match names or root-relative paths (using `/`).
- Globs are case-sensitive; prefix a regex with `re:`.
- A trailing `/` matches folders only.
- A matching folder includes its **entire subtree**.
- Quote patterns so your shell doesn't expand them.

## Exclude

```bash
statsfolder . --exclude .git --exclude .venv --exclude node_modules
statsfolder . --exclude "*.pyc" --exclude "re:[.]log$"
```

Exclusions always win, even inside matching folders.

### Save exclusions

Create `.statsfolderignore` in the scanned folder, one pattern per line:

```text
# Dependencies and generated files
.git
.venv
node_modules
*.pyc
```

Load other files with `--ignore-file patterns.txt` (repeatable).

## Size and hidden files

```bash
statsfolder . --min-size 10MB
statsfolder . --exclude-hidden
```

Units are 1024-based (`10KB`, `1.5MB`, `2GB`).

## Sorting

`--sort path` (default), `--sort size` (largest first), or `--sort modified`
(newest first). It sets the report's initial order and the JSON/CSV order.
