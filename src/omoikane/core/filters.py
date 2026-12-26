"""Translation of UI filter state into Polars filter expressions.

Deliberately not a general filter DSL: only the five operators actually
exposed by the UI (contains, equals, regex, date range, one of a list of values) plus one AND
combination of an arbitrary number of column filters and one global filter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import polars as pl

from omoikane.core.schema_mapping import MFTECMD_DATETIME_FORMAT

# ISO 8601, as in super timelines: "2026-07-06T15:46:00.271285+00:00".
_ISO_DATETIME = r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2}(?:\.\d+)?)(?:Z|[+-]\d{2}:?\d{2})?$"


class FilterOperator(str, Enum):
    CONTAINS = "contains"
    EQUALS = "equals"
    REGEX = "regex"
    DATE_RANGE = "date_range"
    IN = "in"


@dataclass(frozen=True)
class ColumnFilter:
    column: str
    operator: FilterOperator
    # str for CONTAINS/EQUALS/REGEX, (start, end) for DATE_RANGE (either may be None),
    # the accepted values for IN ("" stands for empty cells).
    value: str | tuple[datetime | None, datetime | None] | tuple[str, ...]


@dataclass
class FilterSet:
    global_text: str = ""
    global_regex: bool = False
    global_case_insensitive: bool = False
    column_filters: list[ColumnFilter] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.global_text and not self.column_filters


def regex_error(pattern: str) -> str | None:
    """Return why `pattern` is not a valid regex, or None if it is valid.

    Polars uses Rust's regex engine, whose syntax differs from Python's `re`
    (no look-around, no backreferences), so it has to be the one asked.
    """
    try:
        pl.Series([""]).str.contains(pattern, literal=False)
    except pl.exceptions.ComputeError as exc:
        # The message is multi-line; the reason is what follows the last "error: ".
        return str(exc).rsplit("error: ", 1)[-1].splitlines()[0]
    return None


def _as_text(column: str) -> pl.Expr:
    return pl.col(column).cast(pl.Utf8, strict=False)


def _text_expr(column: str, operator: FilterOperator, value: str) -> pl.Expr:
    if operator is FilterOperator.EQUALS:
        return _as_text(column) == value
    return _as_text(column).str.contains(value, literal=operator is FilterOperator.CONTAINS)


def _date_range_expr(column: str, start: datetime | None, end: datetime | None) -> pl.Expr:
    # The offset from UTC is left out: the range applies to the time that the grid shows.
    text = _as_text(column).str.replace(_ISO_DATETIME, "$1 $2")
    parsed = text.str.to_datetime(MFTECMD_DATETIME_FORMAT, strict=False)
    expr = parsed.is_not_null()
    if start is not None:
        expr = expr & (parsed >= start)
    if end is not None:
        expr = expr & (parsed <= end)
    return expr


def _column_filter_expr(column_filter: ColumnFilter) -> pl.Expr:
    if column_filter.operator is FilterOperator.DATE_RANGE:
        start, end = column_filter.value
        return _date_range_expr(column_filter.column, start, end)
    if column_filter.operator is FilterOperator.IN:
        return _as_text(column_filter.column).fill_null("").is_in(list(column_filter.value))
    return _text_expr(column_filter.column, column_filter.operator, column_filter.value)


def _global_expr(text: str, regex: bool, case_insensitive: bool, columns: list[str]) -> pl.Expr:
    if regex:
        pattern = f"(?i){text}" if case_insensitive else text
        return pl.any_horizontal(_as_text(c).str.contains(pattern, literal=False) for c in columns)
    if case_insensitive:
        needle = text.lower()
        return pl.any_horizontal(_as_text(c).str.to_lowercase().str.contains(needle, literal=True) for c in columns)
    return pl.any_horizontal(_as_text(c).str.contains(text, literal=True) for c in columns)


def build_expression(filters: FilterSet, columns: list[str]) -> pl.Expr | None:
    """Combine all active filters into a single AND'd boolean expression.

    Returns None if there are no active filters (caller should skip filtering).
    """
    if filters.is_empty():
        return None

    expressions = [_column_filter_expr(column_filter) for column_filter in filters.column_filters]
    if filters.global_text:
        expressions.append(
            _global_expr(filters.global_text, filters.global_regex, filters.global_case_insensitive, columns)
        )
    return pl.all_horizontal(expressions)
