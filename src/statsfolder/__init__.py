"""Offline folder analytics for Python and the command line.

Copyright (C) 2026 Sermet Pekin. Licensed under GPL-3.0-or-later.
"""

from statsfolder.comparison import compare_scans, load_snapshot
from statsfolder.report import render_report, write_report
from statsfolder.scanner import Entry, ScanError, ScanProgress, ScanResult, scan

__all__ = [
    "Entry",
    "ScanError",
    "ScanProgress",
    "ScanResult",
    "compare_scans",
    "load_snapshot",
    "render_report",
    "scan",
    "write_report",
]
