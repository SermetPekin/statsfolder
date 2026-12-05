# The HTML report

A single offline file with a light/dark toggle, responsive layout and print
styles.

- **Storage treemap:** tiles sized by file bytes. Select a folder to drill
  down; switch to **File types** to explore extensions.
- **Where file types live:** pick an extension (e.g. `.zip`) to rank
  containing folders by size and expand their files. `.` is the scanned root.
- **Largest files** and storage insights.
- **Folder activity:** latest change in each subtree. Filter by inactivity
  (180, 365, 730 days), size and path.
- **Explorer:** searchable (plain text), filterable, sortable.
- **Duplicates** (with `--duplicates`) and **scan comparison** (with `--compare`).

Every section can export all matching rows to CSV.

!!! warning "Old doesn't mean unnecessary"
    Folder activity tracks the latest change anywhere inside a folder, but
    excluded or unreadable contents are not seen. Review before deleting anything.
