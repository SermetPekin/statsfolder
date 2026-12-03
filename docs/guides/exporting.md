# Export data

```bash
statsfolder ./Downloads --json -o inventory.json
statsfolder ./Downloads --csv --sort size -o largest-first.csv
```

**CSV** has one row per entry (`path,name,parent,kind,extension,size,file_count,modified`);
folder rows hold totals. Files are UTF-8, and cells that could be read as
spreadsheet formulas are prefixed with an apostrophe.

**JSON** preserves entry metadata, with recursive folder sizes in `folder_sizes`.

The HTML report also has **Export CSV** buttons that download *all* matching
rows, not just the visible page.
