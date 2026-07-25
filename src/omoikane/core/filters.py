"""Translation of UI filter state into Polars filter expressions.

Deliberately not a general filter DSL: only the four operators actually
exposed by the UI (contains, equals, regex, date range) plus one AND
combination of an arbitrary number of column filters and one global filter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import polars as pl

from omoikane.core.schema_mapping import MFTECMD_DATETIME_FORMAT


class FilterOperator(str, Enum):
    CONTAINS = "contains"
    EQUALS = "equals"
    REGEX = "regex"
    DATE_RANGE = "date_range"


@dataclass(frozen=True)
class ColumnFilter:
    column: str
    operator: FilterOperator
    # str for CONTAINS/EQUALS/REGEX, (start, end) for DATE_RANGE (either may be None).
    value: str | tuple[datetime | None, datetime | None]


@dataclass
class FilterSet:
    global_text: str = ""
    global_regex: bool = False
    global_case_insensitive: bool = False
    column_filters: list[ColumnFilter] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.global_text and not self.column_filters


def _text_expr(column: str, operator: FilterOperator, value: str) -> pl.Expr:
    col_expr = pl.col(column).cast(pl.Utf8, strict=False)
    if operator is FilterOperator.EQUALS:
        return col_expr == value
    if operator is FilterOperator.REGEX:
        return col_expr.str.contains(value, literal=False)
    return col_expr.str.contains(value, literal=True)


def _date_range_expr(column: str, start: datetime | None, end: datetime | None) -> pl.Expr:
    parsed = pl.col(column).str.to_datetime(MFTECMD_DATETIME_FORMAT, strict=False)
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
    return _text_expr(column_filter.column, column_filter.operator, column_filter.value)


def _global_expr(text: str, regex: bool, case_insensitive: bool, columns: list[str]) -> pl.Expr:
    if regex:
        pattern = f"(?i){text}" if case_insensitive else text
        per_column = [pl.col(c).cast(pl.Utf8, strict=False).str.contains(pattern, literal=False) for c in columns]
    elif case_insensitive:
        needle = text.lower()
        per_column = [
            pl.col(c).cast(pl.Utf8, strict=False).str.to_lowercase().str.contains(needle, literal=True)
            for c in columns
        ]
    else:
        per_column = [pl.col(c).cast(pl.Utf8, strict=False).str.contains(text, literal=True) for c in columns]

    expr = per_column[0]
    for column_expr in per_column[1:]:
        expr = expr | column_expr
    return expr


def build_expression(filters: FilterSet, columns: list[str]) -> pl.Expr | None:
    """Combine all active filters into a single AND'd boolean expression.

    Returns None if there are no active filters (caller should skip filtering).
    """
    if filters.is_empty():
        return None

    expr: pl.Expr | None = None
    for column_filter in filters.column_filters:
        column_expr = _column_filter_expr(column_filter)
        expr = column_expr if expr is None else expr & column_expr

    if filters.global_text:
        global_expr = _global_expr(filters.global_text, filters.global_regex, filters.global_case_insensitive, columns)
        expr = global_expr if expr is None else expr & global_expr

    return expr
