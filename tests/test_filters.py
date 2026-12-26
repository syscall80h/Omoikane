from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import polars as pl

from omoikane.core.data_loader import load_csv
from omoikane.core.filters import ColumnFilter, FilterOperator, FilterSet, build_expression, regex_error

SAMPLE_CSV = Path(__file__).parent.parent / "testdata" / "sample_mftecmd.csv"


def _raw_rows() -> list[dict[str, str]]:
    with SAMPLE_CSV.open() as f:
        return list(csv.DictReader(f))


def _filtered_count(filters: FilterSet) -> int:
    timeline = load_csv(SAMPLE_CSV)
    expr = build_expression(filters, timeline.columns)
    lf = timeline.lazy_frame if expr is None else timeline.lazy_frame.filter(expr)
    return lf.select("EntryNumber").collect().height


def test_empty_filters_produce_no_expression() -> None:
    assert build_expression(FilterSet(), ["FileName"]) is None


def test_contains_operator_matches_substring() -> None:
    rows = _raw_rows()
    expected = sum(1 for r in rows if "Documents" in r["ParentPath"])
    filters = FilterSet(column_filters=[ColumnFilter("ParentPath", FilterOperator.CONTAINS, "Documents")])
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_equals_operator_matches_exact_value() -> None:
    rows = _raw_rows()
    expected = sum(1 for r in rows if r["Extension"] == "docx")
    filters = FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")])
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_equals_operator_does_not_match_substring() -> None:
    filters = FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "doc")])
    assert _filtered_count(filters) == 0


def test_regex_operator_matches_pattern() -> None:
    import re

    rows = _raw_rows()
    pattern = r"file_000000[0-9]\.docx"
    expected = sum(1 for r in rows if re.search(pattern, r["FileName"]))
    filters = FilterSet(column_filters=[ColumnFilter("FileName", FilterOperator.REGEX, pattern)])
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_date_range_operator_matches_window() -> None:
    rows = _raw_rows()
    start = datetime(2020, 1, 1)
    end = datetime(2020, 12, 31, 23, 59, 59)
    expected = sum(
        1 for r in rows if start <= datetime.strptime(r["Created0x10"], "%Y-%m-%d %H:%M:%S.%f") <= end
    )
    filters = FilterSet(
        column_filters=[ColumnFilter("Created0x10", FilterOperator.DATE_RANGE, (start, end))]
    )
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_date_range_operator_open_ended_start() -> None:
    rows = _raw_rows()
    end = datetime(2018, 1, 1)
    expected = sum(1 for r in rows if datetime.strptime(r["Created0x10"], "%Y-%m-%d %H:%M:%S.%f") <= end)
    filters = FilterSet(column_filters=[ColumnFilter("Created0x10", FilterOperator.DATE_RANGE, (None, end))])
    assert _filtered_count(filters) == expected


def test_multiple_column_filters_combine_with_and() -> None:
    rows = _raw_rows()
    expected = sum(1 for r in rows if "Documents" in r["ParentPath"] and r["Extension"] == "docx")
    filters = FilterSet(
        column_filters=[
            ColumnFilter("ParentPath", FilterOperator.CONTAINS, "Documents"),
            ColumnFilter("Extension", FilterOperator.EQUALS, "docx"),
        ]
    )
    result = _filtered_count(filters)
    assert result == expected
    assert 0 < result < len(rows)


def test_global_filter_matches_any_column() -> None:
    rows = _raw_rows()
    columns = list(rows[0].keys())
    expected = sum(1 for r in rows if any("Acme" in r[c] for c in columns))
    filters = FilterSet(global_text="Acme")
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_global_filter_combines_with_column_filter_via_and() -> None:
    rows = _raw_rows()
    columns = list(rows[0].keys())
    expected = sum(
        1
        for r in rows
        if r["Extension"] == "docx" and any("Acme" in r[c] for c in columns)
    )
    filters = FilterSet(
        global_text="Acme",
        column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")],
    )
    assert _filtered_count(filters) == expected


def test_global_filter_regex_toggle() -> None:
    rows = _raw_rows()
    import re

    pattern = r"file_00000[0-2]\d"
    expected = sum(1 for r in rows if re.search(pattern, r["FileName"]))
    filters = FilterSet(global_text=pattern, global_regex=True)
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_global_filter_case_insensitive_matches_regardless_of_case() -> None:
    rows = _raw_rows()
    columns = list(rows[0].keys())
    expected = sum(1 for r in rows if any("acme" in r[c].lower() for c in columns))
    assert expected > 0

    # Sanity: without the toggle, the lowercase needle doesn't match "Acme".
    assert _filtered_count(FilterSet(global_text="acme")) == 0

    filters = FilterSet(global_text="acme", global_case_insensitive=True)
    assert _filtered_count(filters) == expected


def test_global_filter_case_insensitive_with_regex() -> None:
    import re

    rows = _raw_rows()
    pattern = r"FILE_00000[0-2]\d"
    # Sanity: FileName values are lowercase "file_...", so the uppercase
    # pattern matches nothing case-sensitively.
    assert sum(1 for r in rows if re.search(pattern, r["FileName"])) == 0

    expected = sum(1 for r in rows if re.search(pattern, r["FileName"], re.IGNORECASE))
    assert expected > 0

    filters = FilterSet(global_text=pattern, global_regex=True, global_case_insensitive=True)
    assert _filtered_count(filters) == expected


def test_equals_matches_true_false_flags_as_displayed() -> None:
    expected = sum(1 for r in _raw_rows() if r["InUse"] == "True")
    filters = FilterSet(column_filters=[ColumnFilter("InUse", FilterOperator.EQUALS, "True")])
    assert _filtered_count(filters) == expected
    assert expected > 0


def test_date_range_on_a_numeric_column_matches_nothing() -> None:
    value = (datetime(2000, 1, 1), None)
    filters = FilterSet(column_filters=[ColumnFilter("EntryNumber", FilterOperator.DATE_RANGE, value)])
    assert _filtered_count(filters) == 0


def test_regex_error_explains_invalid_patterns() -> None:
    assert regex_error(r"file_\d+") is None
    assert regex_error("(") == "unclosed group"
    assert "look-around" in regex_error("a(?=b)")


def test_date_range_on_iso_8601_values() -> None:
    values = [
        "2026-07-06T15:45:59.999999+00:00",
        "2026-07-06T15:46:00+00:00",
        "2026-07-06T15:46:00.271285+00:00",
        "2026-07-06T15:46:30Z",
        # The time as shown counts, not the time in UTC.
        "2026-07-06T15:46:40+03:00",
        "2026-07-06T15:46:50",
        "2026-07-06 15:46:59.5",
        "2026-07-06T15:47:00.000001+00:00",
        "0000-00-00T00:00:00.000000+00:00",
        "not a date",
        None,
    ]
    value = (datetime(2026, 7, 6, 15, 46), datetime(2026, 7, 6, 15, 47))
    filters = FilterSet(column_filters=[ColumnFilter("datetime", FilterOperator.DATE_RANGE, value)])
    frame = pl.DataFrame({"datetime": values}, schema={"datetime": pl.Utf8})
    assert frame.filter(build_expression(filters, ["datetime"]))["datetime"].to_list() == values[1:7]
