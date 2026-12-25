"""CSV loading, Parquet caching and windowed access for timeline data.

Large forensic CSVs (multi-million rows) are never materialized fully in
memory. On first load a CSV is streamed once into a local Parquet cache
file; every subsequent access (row count, windowed reads) is served from
that Parquet file, on which random slices are cheap.
"""

from __future__ import annotations

import csv
import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from omoikane.core.schema_mapping import ToolType, detect_schema, get_dtype_overrides

ROW_ID_COLUMN = "_row_id"

# Part of the cache key: bump whenever the way a CSV is converted changes, so
# Parquet files written by an older version are not reused.
_CACHE_VERSION = 2


def _cache_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA", str(Path.home()))
    else:
        base = os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))
    cache_dir = Path(base) / "omoikane" / "parquet_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def _cache_path_for(csv_path: Path) -> Path:
    stat = csv_path.stat()
    key = f"v{_CACHE_VERSION}:{csv_path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}"
    digest = hashlib.sha256(key.encode()).hexdigest()[:24]
    return _cache_dir() / f"{digest}.parquet"


def _read_headers(csv_path: Path) -> list[str]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        header_line = f.readline()
    return next(csv.reader([header_line]))


def _ensure_parquet_cache(csv_path: Path, tool_type: ToolType) -> Path:
    parquet_path = _cache_path_for(csv_path)
    if parquet_path.exists():
        return parquet_path

    # No type inference: columns without an explicit dtype stay text. Inferring
    # from the first rows fails on files whose later rows don't fit the guess,
    # and rewrites evidence on the way in ("007" -> 7, "1.10" -> 1.1).
    lf = pl.scan_csv(csv_path, schema_overrides=get_dtype_overrides(tool_type), infer_schema=False)
    lf = lf.with_row_index(name=ROW_ID_COLUMN)

    # Write to a temporary file first: an interrupted or failed conversion must
    # never leave a partial Parquet file that a later load would trust.
    partial_path = parquet_path.with_name(f"{parquet_path.name}.{os.getpid()}.partial")
    try:
        lf.sink_parquet(partial_path)
        partial_path.replace(parquet_path)
    finally:
        partial_path.unlink(missing_ok=True)
    return parquet_path


def window_slice(lazy_frame: pl.LazyFrame, offset: int, length: int) -> pl.DataFrame:
    """Return `length` rows starting at `offset` from an already-ordered LazyFrame.

    Used both for the raw (unfiltered) timeline and for a filtered view built
    by the model: in both cases the input LazyFrame is expected to already be
    in the desired row order, so this is a cheap slice, never a sort.
    """
    return lazy_frame.slice(offset, length).collect()


def locate_row_id(lazy_frame: pl.LazyFrame, row_id: int) -> int | None:
    """Return the position of the row carrying `row_id` in `lazy_frame`, or None."""
    result = (
        lazy_frame.with_row_index("_position")
        .filter(pl.col(ROW_ID_COLUMN) == row_id)
        .select("_position")
        .collect()
    )
    return result.item() if result.height else None


_GROUP_COUNT_COLUMN = "_count"


def count_distinct(lazy_frame: pl.LazyFrame, column: str) -> int:
    """Number of distinct values of `column`, without materializing any of them.

    Used to answer "how many top-level rows does this group have" (for
    rowCount) without pulling every group value into Python - important when
    the grouped column has high cardinality.
    """
    return lazy_frame.select(pl.col(column).n_unique()).collect().item()


def group_counts_window(lazy_frame: pl.LazyFrame, column: str, offset: int, length: int) -> list[tuple[object, int]]:
    """A window of `length` distinct (value, count) pairs for `column`, sorted by value.

    Grouping still requires one full pass over `lazy_frame` to compute every
    group's count (Polars does this internally, in native code), but only the
    requested window is ever converted to Python objects - a column with
    millions of distinct values doesn't mean millions of Python objects.
    """
    counts = (
        lazy_frame.group_by(column)
        .agg(pl.len().alias(_GROUP_COUNT_COLUMN))
        .sort(column)
        .slice(offset, length)
        .collect()
    )
    return list(zip(counts[column].to_list(), counts[_GROUP_COUNT_COLUMN].to_list()))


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
    headers = _read_headers(csv_path)
    tool_type = detect_schema(headers)
    parquet_path = _ensure_parquet_cache(csv_path, tool_type)
    schema_names = pl.scan_parquet(parquet_path).collect_schema().names()
    columns = [name for name in schema_names if name != ROW_ID_COLUMN]
    return TimelineData(
        csv_path=csv_path,
        parquet_path=parquet_path,
        tool_type=tool_type,
        columns=columns,
    )
