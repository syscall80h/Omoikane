"""CSV loading, Parquet caching and windowed access for timeline data.

Large forensic CSVs (multi-million rows) are never materialized fully in
memory. On first load a CSV is streamed once into a local Parquet cache
file; every subsequent access (row count, windowed reads) is served from
that Parquet file, on which random slices are cheap.

The cache holds full copies of evidence, so it doesn't outlive its use: files
not opened for CACHE_MAX_AGE_DAYS are deleted at startup, and clear_cache()
deletes everything on demand.
"""

from __future__ import annotations

import csv
import hashlib
import os
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from omoikane.core.schema_mapping import ToolType, detect_schema, get_dtype_overrides

ROW_ID_COLUMN = "_row_id"

# Part of the cache key: bump whenever the way a CSV is converted changes, so
# Parquet files written by an older version are not reused.
_CACHE_VERSION = 5

CACHE_MAX_AGE_DAYS = 7

# In order of preference, when the header row does not settle it.
_DELIMITERS = (",", ";", "\t", "|")

GROUP_COUNT_COLUMN = "_count"

# Small Parquet pages and row groups: the rows of a sorted view are scattered
# over the whole file, and any page holding one of them has to be decompressed.
_PAGE_BYTES = 8 * 1024
_ROW_GROUP_ROWS = 32 * 1024


def _cache_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA", str(Path.home()))
    else:
        base = os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))
    cache_dir = Path(base) / "omoikane" / "parquet_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.chmod(0o700)  # evidence: keep other users of the machine out
    return cache_dir


def _delete_cache_files(paths: Iterable[Path]) -> list[Path]:
    """Delete `paths` and return those that could not be."""
    failed = []
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:  # typically: open in another window, on Windows
            failed.append(path)
    return failed


def cache_size() -> int:
    """Total size of the cached files, in bytes."""
    return sum(path.stat().st_size for path in _cache_dir().iterdir())


def clear_cache() -> list[Path]:
    """Delete every cached file. Returns those that could not be deleted."""
    return _delete_cache_files(_cache_dir().iterdir())


def delete_expired_cache() -> None:
    """Delete cached files that have not been opened for CACHE_MAX_AGE_DAYS."""
    oldest_allowed = time.time() - CACHE_MAX_AGE_DAYS * 24 * 3600
    _delete_cache_files(path for path in _cache_dir().iterdir() if path.stat().st_atime < oldest_allowed)


def _cache_path_for(csv_path: Path) -> Path:
    stat = csv_path.stat()
    key = f"v{_CACHE_VERSION}:{csv_path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}"
    digest = hashlib.sha256(key.encode()).hexdigest()[:24]
    return _cache_dir() / f"{digest}.parquet"


def _read_headers(csv_path: Path) -> tuple[list[str], str]:
    """The column names and the delimiter: the one that splits the header row the most."""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        header_line = f.readline()
    splits = [(next(csv.reader([header_line], delimiter=d)), d) for d in _DELIMITERS]
    return max(splits, key=lambda split: len(split[0]))


def _ensure_parquet_cache(csv_path: Path, tool_type: ToolType, delimiter: str) -> Path:
    parquet_path = _cache_path_for(csv_path)
    if parquet_path.exists():
        # Record the access explicitly, as many systems don't: it is what
        # delete_expired_cache() goes by.
        os.utime(parquet_path, ns=(time.time_ns(), parquet_path.stat().st_mtime_ns))
        return parquet_path

    # No type inference: columns without an explicit dtype stay text. Inferring
    # from the first rows fails on files whose later rows don't fit the guess,
    # and rewrites evidence on the way in ("007" -> 7, "1.10" -> 1.1).
    lf = pl.scan_csv(csv_path, separator=delimiter, schema_overrides=get_dtype_overrides(tool_type), infer_schema=False)
    lf = lf.with_row_index(name=ROW_ID_COLUMN)

    # Write to a temporary file first: an interrupted or failed conversion must
    # never leave a partial Parquet file that a later load would trust.
    partial_path = parquet_path.with_name(f"{parquet_path.name}.{os.getpid()}.partial")
    try:
        lf.sink_parquet(partial_path, data_page_size=_PAGE_BYTES, row_group_size=_ROW_GROUP_ROWS)
        partial_path.replace(parquet_path)
    finally:
        partial_path.unlink(missing_ok=True)
    return parquet_path


def window_slice(lazy_frame: pl.LazyFrame, offset: int, length: int) -> pl.DataFrame:
    """Return `length` rows starting at `offset` from an already-ordered LazyFrame.

    Cheap on a plain Parquet scan only. Slicing a filtered LazyFrame would run
    the filter again for every window: use rows_by_id() for that.
    """
    return lazy_frame.slice(offset, length).collect()


def matching_row_ids(lazy_frame: pl.LazyFrame, expr: pl.Expr) -> pl.Series:
    """Row ids of the rows matching `expr`, in order (4 bytes per match)."""
    return lazy_frame.filter(expr).select(ROW_ID_COLUMN).collect()[ROW_ID_COLUMN]


def rows_by_id(lazy_frame: pl.LazyFrame, row_ids: pl.Series) -> pl.DataFrame:
    """Fetch the rows carrying `row_ids`, in that order. Meant for small windows."""
    if row_ids.is_empty():
        return lazy_frame.head(0).collect()
    row_id = pl.col(ROW_ID_COLUMN)
    # The bounds are redundant, but let Polars skip whole Parquet row groups.
    in_range = row_id.is_between(row_ids.min(), row_ids.max())
    rows = lazy_frame.filter(in_range & row_id.is_in(row_ids.implode())).collect()
    return row_ids.to_frame().join(rows, on=ROW_ID_COLUMN, how="left", maintain_order="left")


def sorted_row_ids(lazy_frame: pl.LazyFrame, column: str, descending: bool) -> pl.Series:
    """Ids of all rows, ordered by `column`.

    Rows with equal values stay in file order, and empty values come last in
    both directions. `lazy_frame` must be the whole timeline.
    """
    values = _as_numbers(lazy_frame.select(column).collect().to_series())
    order = pl.arg_sort_by(column, descending=descending, nulls_last=True, maintain_order=True)
    # Rows are numbered from 0 in file order: a row's position is its id.
    return values.to_frame().select(order.cast(pl.UInt32).alias(ROW_ID_COLUMN)).to_series()


def _as_numbers(values: pl.Series) -> pl.Series:
    """Convert a text column holding only numbers, so that 9 sorts before 10."""
    if values.dtype != pl.Utf8:
        return values
    for dtype in (pl.Int64, pl.Float64):
        # Most text columns are ruled out by their first values.
        for candidate in (values.head(1000), values):
            numbers = candidate.cast(dtype, strict=False)
            if numbers.null_count() != candidate.null_count():
                break
        else:
            return numbers
    return values


def group_counts(lazy_frame: pl.LazyFrame, column: str) -> pl.DataFrame:
    """Each distinct value of `column` with its number of rows, sorted by value.

    Stays in Polars' native memory: even with millions of distinct values,
    callers should only convert the slice they display to Python objects.
    """
    return lazy_frame.group_by(column).agg(pl.len().alias(GROUP_COUNT_COLUMN)).sort(column).collect()


def value_counts(lazy_frame: pl.LazyFrame, column: str) -> pl.DataFrame:
    """Like group_counts(), with the values as text and every empty cell under ""."""
    groups = group_counts(lazy_frame, column)
    return groups.group_by(pl.col(column).cast(pl.Utf8).fill_null(""), maintain_order=True).agg(
        pl.col(GROUP_COUNT_COLUMN).sum()
    )


def filter_by_path(lazy_frame: pl.LazyFrame, path: Sequence[tuple[str, object]]) -> pl.LazyFrame:
    """Apply a chain of column == value conditions (ANDed), one per grouping level.

    Used to scope a LazyFrame down to the rows belonging to a specific node in
    a (possibly multi-level) group tree, e.g. path=[("User", "alice"),
    ("EventId", 4624)] narrows down to alice's rows with EventId 4624.
    """
    result = lazy_frame
    for column, value in path:
        if value is None:
            result = result.filter(pl.col(column).is_null())
        else:
            result = result.filter(pl.col(column) == value)
    return result


@dataclass
class TimelineData:
    """A loaded timeline CSV, backed by its Parquet cache."""

    csv_path: Path
    parquet_path: Path
    tool_type: ToolType
    columns: list[str]
    _row_count: int | None = field(default=None, repr=False)

    @property
    def lazy_frame(self) -> pl.LazyFrame:
        return pl.scan_parquet(self.parquet_path)

    def row_count(self) -> int:
        if self._row_count is None:
            self._row_count = self.lazy_frame.select(pl.len()).collect().item()
        return self._row_count

    def window(self, offset: int, length: int) -> pl.DataFrame:
        return window_slice(self.lazy_frame, offset, length)


def load_csv(path: str | Path) -> TimelineData:
    """Load a CSV, converting it to a Parquet cache on first access."""
    csv_path = Path(path)
    if csv_path.stat().st_size == 0:
        raise pl.exceptions.NoDataError("This file is empty (0 bytes).")
    headers, delimiter = _read_headers(csv_path)
    tool_type = detect_schema(headers)
    parquet_path = _ensure_parquet_cache(csv_path, tool_type, delimiter)
    schema_names = pl.scan_parquet(parquet_path).collect_schema().names()
    columns = [name for name in schema_names if name != ROW_ID_COLUMN]
    return TimelineData(
        csv_path=csv_path,
        parquet_path=parquet_path,
        tool_type=tool_type,
        columns=columns,
    )
