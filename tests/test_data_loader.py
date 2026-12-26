from __future__ import annotations

import os
import stat
import sys
import time
from pathlib import Path

import polars as pl
import pytest

from omoikane.core.data_loader import (
    ROW_ID_COLUMN,
    clear_cache,
    delete_expired_cache,
    filter_by_path,
    group_counts,
    load_csv,
    matching_row_ids,
    rows_by_id,
    sorted_row_ids,
    window_slice,
)
from omoikane.core.schema_mapping import ToolType

SAMPLE_CSV = Path(__file__).parent.parent / "testdata" / "sample_mftecmd.csv"


def test_load_csv_detects_mftecmd_schema() -> None:
    timeline = load_csv(SAMPLE_CSV)
    assert timeline.tool_type is ToolType.MFTECMD


def test_load_csv_reports_correct_row_count() -> None:
    timeline = load_csv(SAMPLE_CSV)
    expected = sum(1 for _ in SAMPLE_CSV.open()) - 1  # minus header
    assert timeline.row_count() == expected


def test_load_csv_creates_parquet_cache() -> None:
    timeline = load_csv(SAMPLE_CSV)
    assert timeline.parquet_path.exists()
    assert timeline.parquet_path.suffix == ".parquet"


def test_load_csv_reuses_existing_cache(tmp_path: Path) -> None:
    csv_copy = tmp_path / "sample.csv"
    csv_copy.write_bytes(SAMPLE_CSV.read_bytes())

    first = load_csv(csv_copy)
    first_mtime = first.parquet_path.stat().st_mtime_ns

    second = load_csv(csv_copy)

    assert second.parquet_path == first.parquet_path
    assert second.parquet_path.stat().st_mtime_ns == first_mtime


def test_columns_exclude_row_id() -> None:
    timeline = load_csv(SAMPLE_CSV)
    assert ROW_ID_COLUMN not in timeline.columns
    assert "FileName" in timeline.columns
    assert "EntryNumber" in timeline.columns


def test_window_returns_requested_length_and_offset() -> None:
    timeline = load_csv(SAMPLE_CSV)
    window = timeline.window(offset=10, length=5)
    assert window.height == 5
    assert window[ROW_ID_COLUMN].to_list() == [10, 11, 12, 13, 14]


def test_window_near_end_is_truncated() -> None:
    timeline = load_csv(SAMPLE_CSV)
    total = timeline.row_count()
    window = timeline.window(offset=total - 3, length=10)
    assert window.height == 3


def test_group_counts_match_raw_csv() -> None:
    import csv
    from collections import Counter

    timeline = load_csv(SAMPLE_CSV)
    with SAMPLE_CSV.open() as f:
        # polars treats empty CSV fields as null, not empty string.
        expected = Counter(r["Extension"] or None for r in csv.DictReader(f))

    groups = group_counts(timeline.lazy_frame, "Extension")

    assert dict(groups.iter_rows()) == dict(expected)
    values = groups["Extension"].drop_nulls().to_list()
    assert values == sorted(values)


def test_rows_by_id_returns_exactly_those_rows() -> None:
    timeline = load_csv(SAMPLE_CSV)
    row_ids = matching_row_ids(timeline.lazy_frame, pl.col("Extension") == "docx")
    window = rows_by_id(timeline.lazy_frame, row_ids.slice(3, 5))
    assert window[ROW_ID_COLUMN].to_list() == row_ids.to_list()[3:8]
    assert set(window["Extension"]) == {"docx"}
    assert rows_by_id(timeline.lazy_frame, row_ids.head(0)).height == 0


def test_filter_by_path_single_condition() -> None:
    timeline = load_csv(SAMPLE_CSV)
    filtered = filter_by_path(timeline.lazy_frame, [("Extension", "docx")])
    window = window_slice(filtered, offset=0, length=5)
    assert window.height == 5
    assert set(window["Extension"].to_list()) == {"docx"}


def test_filter_by_path_matches_null_value() -> None:
    timeline = load_csv(SAMPLE_CSV)
    filtered = filter_by_path(timeline.lazy_frame, [("Extension", None)])
    window = window_slice(filtered, offset=0, length=3)
    assert window.height == 3
    assert window["Extension"].to_list() == [None, None, None]


def test_filter_by_path_offset_within_group() -> None:
    import csv

    timeline = load_csv(SAMPLE_CSV)
    with SAMPLE_CSV.open() as f:
        docx_rows = [r for r in csv.DictReader(f) if r["Extension"] == "docx"]

    filtered = filter_by_path(timeline.lazy_frame, [("Extension", "docx")])
    window = window_slice(filtered, offset=2, length=3)
    assert window["FileName"].to_list() == [r["FileName"] for r in docx_rows[2:5]]


def test_filter_by_path_combines_multiple_conditions_with_and() -> None:
    import csv

    timeline = load_csv(SAMPLE_CSV)
    with SAMPLE_CSV.open() as f:
        expected = [
            r["FileName"]
            for r in csv.DictReader(f)
            if r["Extension"] == "docx" and r["ParentPath"] == r"." + "\\Users\\alice\\Documents"
        ]

    filtered = filter_by_path(
        timeline.lazy_frame, [("Extension", "docx"), ("ParentPath", r".\Users\alice\Documents")]
    )
    window = window_slice(filtered, offset=0, length=len(expected))
    assert window.height == len(expected)
    assert set(window["FileName"].to_list()) == set(expected)


def test_filter_by_path_empty_path_returns_everything() -> None:
    timeline = load_csv(SAMPLE_CSV)
    filtered = filter_by_path(timeline.lazy_frame, [])
    assert filtered.select(pl.len()).collect().item() == 300


def test_row_id_matches_original_csv_order() -> None:
    timeline = load_csv(SAMPLE_CSV)
    window = timeline.window(offset=0, length=5)

    raw_rows = pl.read_csv(SAMPLE_CSV).head(5)
    assert window["FileName"].to_list() == raw_rows["FileName"].to_list()
    assert window["EntryNumber"].to_list() == raw_rows["EntryNumber"].to_list()


def test_values_are_kept_exactly_as_written_in_the_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "ids.csv"
    csv_path.write_text("Id,Version\n007,1.10\n")
    window = load_csv(csv_path).window(offset=0, length=1)
    assert window["Id"].to_list() == ["007"]
    assert window["Version"].to_list() == ["1.10"]


def test_column_turning_textual_late_in_the_file_loads(tmp_path: Path) -> None:
    csv_path = tmp_path / "late.csv"
    csv_path.write_text("Id\n" + "1\n" * 20_000 + "abc\n")
    assert load_csv(csv_path).row_count() == 20_001


def test_failed_conversion_leaves_no_cache_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Regression: the partial Parquet file of a failed load used to be served
    # on the next attempt, showing an empty timeline without any error.
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    header, first_row = SAMPLE_CSV.read_text().splitlines()[:2]
    csv_path = tmp_path / "broken.csv"
    csv_path.write_text("\n".join([header, *[first_row] * 20_000, "not-a-number" + first_row[1:]]) + "\n")

    for _attempt in range(2):
        with pytest.raises(pl.exceptions.ComputeError):
            load_csv(csv_path)
    assert [p for p in (tmp_path / "cache").rglob("*") if p.is_file()] == []


@pytest.fixture
def cache_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    return tmp_path / "cache"


def test_only_cache_files_unused_for_long_expire(cache_home: Path, tmp_path: Path) -> None:
    csv_path = tmp_path / "other.csv"
    csv_path.write_text("A\n1\n")
    old, recent, reopened = load_csv(csv_path), load_csv(SAMPLE_CSV), None
    csv_path.write_text("A\n1\n2\n")
    reopened = load_csv(csv_path)
    eight_days_ago = time.time() - 8 * 24 * 3600
    for timeline in (old, reopened):
        os.utime(timeline.parquet_path, (eight_days_ago, eight_days_ago))
    load_csv(csv_path)  # opening it again makes it recent

    delete_expired_cache()

    assert not old.parquet_path.exists()
    assert recent.parquet_path.exists()
    assert reopened.parquet_path.exists()


def test_clear_cache_deletes_every_copy_but_not_the_csv(cache_home: Path) -> None:
    timeline = load_csv(SAMPLE_CSV)
    assert clear_cache() == []
    assert not timeline.parquet_path.exists()
    assert SAMPLE_CSV.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_cache_is_private_to_the_user(cache_home: Path) -> None:
    cache_dir = load_csv(SAMPLE_CSV).parquet_path.parent
    assert stat.S_IMODE(cache_dir.stat().st_mode) == 0o700


def test_rows_by_id_keeps_the_requested_order() -> None:
    timeline = load_csv(SAMPLE_CSV)
    row_ids = pl.Series(ROW_ID_COLUMN, [250, 3, 299, 0], dtype=pl.UInt32)
    assert rows_by_id(timeline.lazy_frame, row_ids)["EntryNumber"].to_list() == [255, 8, 304, 5]


def _sorted_values(tmp_path: Path, values: list[str], descending: bool) -> list[tuple[int, str]]:
    csv_path = tmp_path / "values.csv"
    csv_path.write_text("Position,Value\n" + "".join(f"{i},{v}\n" for i, v in enumerate(values)))
    lazy_frame = load_csv(csv_path).lazy_frame
    rows = rows_by_id(lazy_frame, sorted_row_ids(lazy_frame, "Value", descending))
    return [(int(position), value or "") for position, value in zip(rows["Position"], rows["Value"])]


def test_sorting_keeps_file_order_on_ties_and_empty_values_last(tmp_path: Path) -> None:
    values = ["b", "", "a", "b", "a", ""]
    ascending = [(2, "a"), (4, "a"), (0, "b"), (3, "b"), (1, ""), (5, "")]
    descending = [(0, "b"), (3, "b"), (2, "a"), (4, "a"), (1, ""), (5, "")]
    assert _sorted_values(tmp_path, values, descending=False) == ascending
    assert _sorted_values(tmp_path, values, descending=True) == descending


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["10", "9", "-1"], ["-1", "9", "10"]),
        (["10.5", "9", "9.25"], ["9", "9.25", "10.5"]),
        (["10", "9", "x"], ["10", "9", "x"]),  # not all numbers: text order
        (["9007199254740993", "9007199254740992"], ["9007199254740992", "9007199254740993"]),
    ],
)
def test_text_columns_holding_only_numbers_sort_as_numbers(tmp_path: Path, values, expected) -> None:
    assert [value for _, value in _sorted_values(tmp_path, values, descending=False)] == expected


def test_a_late_text_value_prevents_sorting_as_numbers(tmp_path: Path) -> None:
    ordered = _sorted_values(tmp_path, ["10", "9"] * 600 + ["x"], descending=False)
    assert [ordered[0][1], ordered[-1][1]] == ["10", "x"]


@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
def test_load_csv_detects_the_delimiter(tmp_path: Path, delimiter: str) -> None:
    path = tmp_path / "data.csv"
    rows = [["name", "note"], ["alice", '"a,b;c|d\te"']]
    path.write_text("".join(delimiter.join(row) + "\n" for row in rows))

    timeline = load_csv(path)

    assert timeline.columns == ["name", "note"]
    assert timeline.lazy_frame.collect()["note"][0] == "a,b;c|d\te"
