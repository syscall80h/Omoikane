"""Qt item model exposing timeline data with virtual (windowed) pagination.

Uses QAbstractItemModel (not QAbstractTableModel) even though phase 1 was
flat-only: the tree shape was needed for grouping (phase 3), and switching
model base classes afterwards would have meant rewriting index/parent
handling from scratch.

Grouping supports an arbitrary chain of columns (e.g. group by User, then
within each user by EventId), driven by dropping one column header onto
another: the drop target becomes the outer level, the dragged column the
next level in. At every level, both the group values themselves and each
group's leaf rows are windowed and fetched lazily - a high-cardinality
grouped column (potentially millions of distinct values on a large forensic
CSV) never gets converted into millions of Python objects up front, only
`rowCount` (a cheap n_unique() query) and whatever window is actually being
displayed.

Tree indices are addressed through a small node registry rather than a
fixed-depth internalId scheme, since the grouping depth is no longer fixed
at "group + leaf": every _GroupNode gets an incrementing integer id;
createIndex()'s internalId stores the id of an index's *parent* node
(0 / _TOP_LEVEL for indices whose parent is the invisible root), which is
enough to reconstruct row/parent relationships in both directions.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

import polars as pl
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt

from omoikane.core.data_loader import (
    ROW_ID_COLUMN,
    TimelineData,
    count_distinct,
    filter_by_path,
    group_counts_window,
    locate_row_id,
    window_slice,
)
from omoikane.core.filters import FilterSet, build_expression

WINDOW_SIZE = 200
ROW_ID_ROLE = Qt.ItemDataRole.UserRole + 1

_CAMEL_CASE_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def friendly_column_name(column: str) -> str:
    """Turn a raw CSV header like "ParentPath" into "Parent Path" for display.

    Only splits before an uppercase letter that follows a lowercase letter or
    digit, so "Created0x10" stays as-is (matches EZ Tools' own convention).
    """
    return _CAMEL_CASE_BOUNDARY.sub(" ", column)


@dataclass
class _GroupNode:
    node_id: int
    level: int  # index into self._group_columns
    value: object
    count: int
    path: tuple[tuple[str, object], ...]
    parent_id: int  # 0 (_TOP_LEVEL) if this is a top-level group node
    row_in_parent: int


@dataclass
class _GroupWindow:
    offset: int
    node_ids: list[int] = field(default_factory=list)

    def __contains__(self, row: int) -> bool:
        return bool(self.node_ids) and self.offset <= row < self.offset + len(self.node_ids)


class TimelineModel(QAbstractItemModel):
    _TOP_LEVEL = 0

    def __init__(self, timeline_data: TimelineData, parent=None) -> None:
        super().__init__(parent)
        self._timeline = timeline_data
        self._base_lazy_frame = timeline_data.lazy_frame
        self._active_lazy_frame = self._base_lazy_frame
        self._filters = FilterSet()
        self._row_count = timeline_data.row_count()

        self._group_columns: list[str] = []
        self._display_columns: list[str] = list(timeline_data.columns)
        self._nodes: dict[int, _GroupNode] = {}
        self._next_node_id = 1
        # Keyed by parent node id (or _TOP_LEVEL): the currently cached
        # window of that parent's child *group* nodes.
        self._group_windows: dict[int, _GroupWindow] = {}
        # Keyed by parent node id (or _TOP_LEVEL): total number of distinct
        # child group values, cached separately since it's cheap (n_unique)
        # but still worth not re-querying on every rowCount() call.
        self._group_child_counts: dict[int, int] = {}
        # Keyed by the *last-level* group node id: windowed leaf rows.
        self._leaf_windows: dict[int, tuple[int, pl.DataFrame]] = {}

        self._window_offset = 0
        self._window: pl.DataFrame = pl.DataFrame()

    # -- QAbstractItemModel tree protocol -----------------------------------

    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        if not parent.isValid():
            return self.createIndex(row, column, self._TOP_LEVEL)
        parent_node_id = self._resolve_node_id(parent)
        return self.createIndex(row, column, parent_node_id)

    def parent(self, index: QModelIndex = QModelIndex()) -> QModelIndex:
        if not index.isValid():
            return QModelIndex()
        parent_node_id = index.internalId()
        if parent_node_id == self._TOP_LEVEL:
            return QModelIndex()
        parent_node = self._nodes[parent_node_id]
        return self.createIndex(parent_node.row_in_parent, 0, parent_node.parent_id)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if not parent.isValid():
            if not self._group_columns:
                return self._row_count
            return self._child_group_count(self._TOP_LEVEL, (), 0)
        if not self._group_columns or parent.column() != 0 or not self._is_group_node(parent):
            return 0

        node = self._nodes[self._resolve_node_id(parent)]
        if node.level < len(self._group_columns) - 1:
            return self._child_group_count(node.node_id, node.path, node.level + 1)
        return node.count

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self._display_columns)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole or orientation != Qt.Orientation.Horizontal:
            return None
        return friendly_column_name(self._display_columns[section])

    def column_at(self, section: int) -> str:
        """The raw (non-friendly) column name shown at header section `section`.

        Used for anything that needs to reference the underlying data (e.g.
        building a drag payload to group by that column) rather than what's
        rendered on screen.
        """
        return self._display_columns[section]

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if self._is_group_node(index):
            return self._group_node_data(index, role)
        return self._leaf_data(index, role)

    # -- node registry --------------------------------------------------------

    def _resolve_node_id(self, index: QModelIndex) -> int:
        """Return the group-node id that `index` itself refers to."""
        parent_id = index.internalId()
        row = index.row()
        window = self._group_windows.get(parent_id)
        if window is None or row not in window:
            window = self._fetch_group_window(parent_id, row)
        return window.node_ids[row - window.offset]

    def _is_group_node(self, index: QModelIndex) -> bool:
        if not self._group_columns:
            return False
        parent_id = index.internalId()
        if parent_id == self._TOP_LEVEL:
            return True
        return self._nodes[parent_id].level < len(self._group_columns) - 1

    def _child_group_count(self, parent_id: int, parent_path: tuple[tuple[str, object], ...], level: int) -> int:
        cached = self._group_child_counts.get(parent_id)
        if cached is not None:
            return cached
        column = self._group_columns[level]
        lazy_frame = filter_by_path(self._active_lazy_frame, parent_path)
        count = count_distinct(lazy_frame, column)
        self._group_child_counts[parent_id] = count
        return count

    def _fetch_group_window(self, parent_id: int, row: int) -> _GroupWindow:
        """Fetch (and cache) the window of child group nodes around `row`.

        Mirrors the leaf/flat windowing below, one level up: only the
        requested slice of distinct group values is ever pulled into Python.
        """
        if parent_id == self._TOP_LEVEL:
            parent_path: tuple[tuple[str, object], ...] = ()
            level = 0
        else:
            parent_node = self._nodes[parent_id]
            parent_path = parent_node.path
            level = parent_node.level + 1

        column = self._group_columns[level]
        new_offset = max(0, row - WINDOW_SIZE // 2)
        lazy_frame = filter_by_path(self._active_lazy_frame, parent_path)
        counts = group_counts_window(lazy_frame, column, new_offset, WINDOW_SIZE)

        node_ids: list[int] = []
        for i, (value, count) in enumerate(counts):
            node_id = self._next_node_id
            self._next_node_id += 1
            self._nodes[node_id] = _GroupNode(
                node_id=node_id,
                level=level,
                value=value,
                count=count,
                path=(*parent_path, (column, value)),
                parent_id=parent_id,
                row_in_parent=new_offset + i,
            )
            node_ids.append(node_id)

        window = _GroupWindow(offset=new_offset, node_ids=node_ids)
        self._group_windows[parent_id] = window
        return window

    def _group_node_data(self, index: QModelIndex, role: int):
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return None
        node = self._nodes[self._resolve_node_id(index)]
        if index.column() != 0:
            return ""
        display_value = "(empty)" if node.value is None else str(node.value)
        column_name = friendly_column_name(self._group_columns[node.level])
        return f"{column_name}: {display_value} (Count={node.count})"

    def _leaf_data(self, index: QModelIndex, role: int):
        parent_node_id = index.internalId()  # _TOP_LEVEL when there's no grouping at all
        row = index.row()

        if role == ROW_ID_ROLE:
            return self._leaf_cell(row, ROW_ID_COLUMN, parent_node_id)
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            column_name = self._display_columns[index.column()]
            value = self._leaf_cell(row, column_name, parent_node_id)
            return "" if value is None else str(value)
        return None

    # -- windowed cell access -------------------------------------------------

    def _leaf_cell(self, row: int, column_name: str, parent_node_id: int):
        if parent_node_id == self._TOP_LEVEL:
            self._ensure_flat_window_contains(row)
            offset, window = self._window_offset, self._window
        else:
            offset, window = self._ensure_leaf_window_contains(parent_node_id, row)
        local_row = row - offset
        return window[column_name][local_row]

    def _ensure_flat_window_contains(self, row: int) -> None:
        window_height = self._window.height
        if window_height and self._window_offset <= row < self._window_offset + window_height:
            return

        new_offset = max(0, row - WINDOW_SIZE // 2)
        self._window = window_slice(self._active_lazy_frame, new_offset, WINDOW_SIZE)
        self._window_offset = new_offset

    def _ensure_leaf_window_contains(self, node_id: int, row: int) -> tuple[int, pl.DataFrame]:
        cached = self._leaf_windows.get(node_id)
        if cached is not None:
            offset, window = cached
            if window.height and offset <= row < offset + window.height:
                return cached

        new_offset = max(0, row - WINDOW_SIZE // 2)
        node = self._nodes[node_id]
        lazy_frame = filter_by_path(self._active_lazy_frame, node.path)
        new_window = window_slice(lazy_frame, new_offset, WINDOW_SIZE)
        self._leaf_windows[node_id] = (new_offset, new_window)
        return self._leaf_windows[node_id]

    # -- filtering --------------------------------------------------------

    @property
    def timeline_data(self) -> TimelineData:
        return self._timeline

    @property
    def filters(self) -> FilterSet:
        return self._filters

    def set_filters(self, filters: FilterSet) -> None:
        """Apply a new filter set, replacing whatever filters were active."""
        expr = build_expression(filters, self._timeline.columns)
        new_frame = self._base_lazy_frame if expr is None else self._base_lazy_frame.filter(expr)
        new_row_count = new_frame.select(pl.len()).collect().item()

        self.beginResetModel()
        self._filters = filters
        self._active_lazy_frame = new_frame
        self._row_count = new_row_count
        self._rebuild_group_tree()
        self._reset_flat_window()
        self.endResetModel()

    def clear_filters(self) -> None:
        self.set_filters(FilterSet())

    def locate_row(self, row_id: int) -> int | None:
        """Find the row position of `row_id` in the *currently active flat* view.

        Only meaningful in flat (ungrouped) mode: in grouped mode there is no
        single top-level row per record, so this always returns a position
        relative to the flat active LazyFrame regardless of grouping.
        """
        return locate_row_id(self._active_lazy_frame, row_id)

    # -- grouping -----------------------------------------------------------

    @property
    def is_grouped(self) -> bool:
        return bool(self._group_columns)

    @property
    def group_columns(self) -> list[str]:
        return list(self._group_columns)

    def set_grouping(self, columns: Sequence[str]) -> None:
        """Group rows by a chain of columns: columns[0] is the outer level, etc.

        An empty sequence goes back to flat mode.
        """
        self.beginResetModel()
        self._group_columns = list(columns)
        self._rebuild_group_tree()
        self._reset_flat_window()
        self.endResetModel()

    def clear_grouping(self) -> None:
        self.set_grouping([])

    def _rebuild_group_tree(self) -> None:
        grouped = set(self._group_columns)
        self._display_columns = [c for c in self._timeline.columns if c not in grouped]
        self._nodes = {}
        self._next_node_id = 1
        self._group_windows = {}
        self._group_child_counts = {}
        self._leaf_windows = {}

    def _reset_flat_window(self) -> None:
        self._window_offset = 0
        self._window = pl.DataFrame()
