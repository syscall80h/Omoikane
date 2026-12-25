"""Export of the displayed rows to a new CSV file."""

from __future__ import annotations

import codecs
import os
from pathlib import Path

import polars as pl

from omoikane.core.data_loader import TimelineData

# Rows written at a time, and rows read at a time to find them. Together they
# bound the memory used, however large the file is: about 1.5 GB for MFTECmd.
_CHUNK_ROWS = 500_000
_SLICE_ROWS = 256 * 1024


def export_csv(timeline: TimelineData, row_ids: pl.Series | None, path: Path) -> int:
    """Write the rows carrying `row_ids`, in that order, with all their columns.

    None exports the whole file. Returns the number of rows written.
    """
    if path.exists() and path.samefile(timeline.csv_path):
        raise ValueError("This is the file being analyzed: choose another name.")
    if row_ids is None:
        row_ids = pl.int_range(0, timeline.row_count(), dtype=pl.UInt32, eager=True)

    # A failed export must not leave a truncated file that looks complete, nor
    # destroy the one it was meant to replace.
    partial_path = path.with_name(f"{path.name}.{os.getpid()}.partial")
    try:
        with partial_path.open("wb") as f:
            f.write(codecs.BOM_UTF8)  # Excel misreads accented names without it
            pl.DataFrame(schema=timeline.columns).write_csv(f)
            for offset in range(0, row_ids.len(), _CHUNK_ROWS):
                _read_rows(timeline, row_ids.slice(offset, _CHUNK_ROWS)).write_csv(f, include_header=False)
        partial_path.replace(path)
    finally:
        partial_path.unlink(missing_ok=True)
    return row_ids.len()


def _read_rows(timeline: TimelineData, row_ids: pl.Series) -> pl.DataFrame:
    """Read the rows carrying `row_ids`, in that order.

    Goes through the file slice by slice, keeping only the wanted rows of each.
    Joining `row_ids` with the whole file would be simpler, but makes Polars
    load most of it in memory.
    """
    ascending = row_ids.sort()
    parts = []
    # Rows are numbered from 0 in file order: a row's id is its position.
    for start in range(ascending[0] // _SLICE_ROWS * _SLICE_ROWS, ascending[-1] + 1, _SLICE_ROWS):
        first, end = ascending.search_sorted(start), ascending.search_sorted(start + _SLICE_ROWS)
        if first < end:
            rows = timeline.lazy_frame.slice(start, _SLICE_ROWS).select(timeline.columns).collect()
            parts.append(rows[ascending.slice(first, end - first) - start])
    rank = row_ids.arg_sort().arg_sort()
    return pl.concat(parts)[rank]
