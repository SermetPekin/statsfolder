"""Optional UI, executed by the Streamlit runner rather than imported by the package."""

from __future__ import annotations

import argparse
from pathlib import Path

import streamlit as st

from statsfolder.report import format_date, format_size, render_report
from statsfolder.scanner import ScanResult, SortOrder, scan


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", nargs="?", default=".")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--include", action="append", default=[])
    parser.add_argument("--sort", choices=("path", "size", "modified"), default="path")
    parser.add_argument("--exclude-hidden", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--min-size", type=int, default=0)
    args = parser.parse_args()

    st.set_page_config(
        page_title="statsfolder | Folder intelligence", page_icon=":bar_chart:", layout="wide"
    )
    st.title("Folder intelligence")
    st.caption("statsfolder / Local files. Clear insights. No uploads.")
    with st.sidebar:
        st.header("Scan settings")
        folder = st.text_input("Folder on the server", value=str(Path(args.folder).expanduser()))
        exclusions = st.text_area("Exclude patterns (one per line)", value="\n".join(args.exclude))
        inclusions = st.text_area("Include patterns (one per line)", value="\n".join(args.include))
        st.caption(
            "Leave includes blank for everything. Use globs or re:regex. "
            "Matching folders include their contents; exclusions still apply."
        )
        include_hidden = st.checkbox("Include hidden entries", value=not args.exclude_hidden)
        include_all = st.checkbox("Include files not owned by me", value=args.all)
        min_size = st.number_input(
            "Ignore files smaller than (bytes)", min_value=0, value=args.min_size
        )
        start = st.button("Analyze folder", type="primary", use_container_width=True)
        st.caption("Symbolic links are never followed. Folder totals include descendants.")
    if start:
        try:
            with st.spinner("Exploring your folder..."):
                st.session_state["scan_result"] = scan(
                    folder,
                    exclude=tuple(line.strip() for line in exclusions.splitlines() if line.strip()),
                    include=tuple(line.strip() for line in inclusions.splitlines() if line.strip()),
                    include_hidden=include_hidden,
                    include_all=include_all,
                    min_size=int(min_size),
                )
        except (OSError, ValueError) as error:
            st.session_state.pop("scan_result", None)
            st.error(f"Unable to scan: {error}")
    result: ScanResult | None = st.session_state.get("scan_result")
    if result is None:
        st.info("Choose a folder in the sidebar, then select Analyze folder.")
        return
    st.code(result.root, language=None)
    columns = st.columns(4)
    columns[0].metric("Total size", format_size(result.total_size))
    columns[1].metric("Files", f"{len(result.files):,}")
    columns[2].metric("Folders", f"{result.folder_count:,}")
    columns[3].metric("Symbolic links", f"{result.symlink_count:,}")
    st.caption(
        f"Scanned {result.created_at} in {result.elapsed_seconds:.2f}s. "
        f"{result.excluded_count:,} entries pruned; {result.empty_file_count:,} empty files."
    )
    if result.errors:
        st.warning(f"Partial scan: {len(result.errors)} filesystem errors.")
        with st.expander("Scan errors"):
            st.dataframe([{"Path": e.path, "Error": e.message} for e in result.errors])
    overview, inventory, activity_tab = st.tabs(
        ["Overview", "File & folder explorer", "Folder activity"]
    )
    with overview:
        left, right = st.columns(2)
        with left:
            st.subheader("Storage by file type")
            types = result.file_types()
            if types:
                st.bar_chart(types, x="extension", y="size", x_label="Type", y_label="Bytes")
                st.dataframe(types, hide_index=True, use_container_width=True)
            else:
                st.info("No regular files found.")
        with right:
            st.subheader("Largest files")
            st.dataframe(
                [{"Path": e.path, "Size": format_size(e.size)} for e in result.largest_files()],
                hide_index=True,
                use_container_width=True,
            )
    with activity_tab:
        st.subheader("Folder activity")
        st.caption(
            "Newest modification anywhere in each observed subtree, including folder entries. "
            "Excluded and unreadable contents are not included. Inactivity does not prove a "
            "folder is safe to delete."
        )
        minimum_days = st.selectbox("Minimum inactivity (days)", [0, 180, 365, 730])
        minimum_bytes = st.number_input("Minimum folder size (bytes)", min_value=0, value=0)
        st.dataframe(
            [
                {
                    "Folder": row["path"],
                    "Latest activity (UTC)": format_date(row["latest_activity"]),
                    "Days unchanged": row["age_days"],
                    "Files": row["count"],
                    "Bytes": row["size"],
                }
                for row in result.folder_activity()
                if row["age_days"] >= minimum_days and row["size"] >= minimum_bytes
            ],
            hide_index=True,
            use_container_width=True,
        )
        st.subheader("Folder footprint")
        st.dataframe(result.folder_sizes()[:20], hide_index=True, use_container_width=True)
    with inventory:
        query = st.text_input("Filter paths").casefold()
        sort_options: tuple[SortOrder, ...] = ("path", "size", "modified")
        sort_labels = {
            "path": "Path A-Z",
            "size": "Largest first",
            "modified": "Newest first",
        }
        sort_by = st.selectbox(
            "Sort entries",
            sort_options,
            index=sort_options.index(args.sort),
            format_func=lambda value: sort_labels[value],
        )
        folder_sizes = {row["path"]: row["size"] for row in result.folder_sizes()}
        kinds = st.multiselect(
            "Entry kinds",
            ["file", "folder", "symlink", "other"],
            default=["file", "folder", "symlink", "other"],
        )
        st.dataframe(
            [
                {
                    "Path": e.path,
                    "Kind": e.kind,
                    "Bytes": folder_sizes[e.path] if e.kind == "folder" else e.size,
                }
                for e in result.sorted_entries(sort_by)
                if query in e.path.casefold() and e.kind in kinds
            ],
            hide_index=True,
            use_container_width=True,
        )
    st.download_button(
        "Download offline HTML report",
        data=render_report(result, sort_by=sort_by),
        file_name="statsfolder-report.html",
        mime="text/html",
    )


if __name__ == "__main__":
    main()
