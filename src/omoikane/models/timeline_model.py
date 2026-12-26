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
whatever window is actually being displayed.

Every query that has to look at the whole file runs once, and only its compact
result is kept in Polars' native memory: the ids of the rows matching the
filters, the counts of each group, the ids of the rows of each opened group.
Scrolling then only reads the rows it shows.

The tree is not meant to be handed to a QTreeView, which visits every row on
each reset; VisibleRowsModel presents it as a flat table instead.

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
from dataclasses import dataclass, field, replace

import polars as pl
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt

from omoikane.core.data_loader import (
    GROUP_COUNT_COLUMN,
    ROW_ID_COLUMN,
    TimelineData,
    filter_by_path,
    group_counts,
    matching_row_ids,
    rows_by_id,
    sorted_row_ids,
    value_counts,
    window_slice,
)
from omoikane.core.event_category import event_category
from omoikane.core.filters import FilterOperator, FilterSet, build_expression
from omoikane.core.schema_mapping import ToolType, get_dtype_overrides

WINDOW_SIZE = 200
# Rows of a sorted view are scattered over the file. Finding them is what takes
# time, not reading them, so fetch more at once.
SORTED_WINDOW_SIZE = 1000
ROW_ID_ROLE = Qt.ItemDataRole.UserRole + 1
# On group rows only: a (friendly column name, value, row count) tuple.
GROUP_ROLE = Qt.ItemDataRole.UserRole + 2
# On the rows of a super timeline only: the value of the EventCategory (Qt loses the
# type of the enum), or None.
CATEGORY_ROLE = Qt.ItemDataRole.UserRole + 3

_CAMEL_CASE_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def friendly_column_name(column: str) -> str:
    """Turn a raw CSV header like "ParentPath" into "Parent Path" for display.

    Only splits before an uppercase letter that follows a lowercase letter or
    digit, so "Created0x10" stays as-is (matches EZ Tools' own convention).
    """
    return _CAMEL_CASE_BOUNDARY.sub(" ", column)


@dataclass(frozen=True)
class Sort:
    column: str
    descending: bool
    order: pl.Series = field(repr=False)  # ids of all rows of the file, sorted
    rank: pl.Series = field(repr=False)  # position in `order` of each row id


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
        self._filters = FilterSet()
        # Ids of the rows matching the filters, or None when there are none.
        self._matches: pl.Series | None = None
        self._sort: Sort | None = None
        self._row_count = timeline_data.row_count()
        self._numeric_columns = get_dtype_overrides(timeline_data.tool_type).keys()

        self._has_categories = timeline_data.tool_type is ToolType.PLASO

        self._group_columns: list[str] = []
        self._display_columns: list[str] = list(timeline_data.columns)
        self._nodes: dict[int, _GroupNode] = {}
        self._node_ids_by_position: dict[tuple[int, int], int] = {}
        # Keyed by parent node id (or _TOP_LEVEL): the currently cached
        # window of that parent's child *group* nodes.
        self._group_windows: dict[int, _GroupWindow] = {}
        # Keyed by parent node id (or _TOP_LEVEL): every child group value
        # with its row count.
        self._group_child_counts: dict[int, pl.DataFrame] = {}
        # Keyed like _leaf_windows: ids of the group's rows, in display order.
        self._leaf_row_ids: dict[int, pl.Series] = {}
        # Keyed by the *last-level* group node id (or _TOP_LEVEL in flat
        # mode): windowed leaf rows.
        self._leaf_windows: dict[int, tuple[int, pl.DataFrame]] = {}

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
            return self._child_groups(self._TOP_LEVEL).height
        if not self._group_columns or parent.column() != 0 or not self._is_group_node(parent):
            return 0

        node = self._nodes[self._resolve_node_id(parent)]
        if node.level < len(self._group_columns) - 1:
            return self._child_groups(node.node_id).height
        return node.count

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self._display_columns)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return self._alignment(section)
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        return friendly_column_name(self._display_columns[section])

    def _alignment(self, section: int) -> Qt.AlignmentFlag | None:
        """Numbers line up on the right; everything else keeps the default."""
        if self._display_columns[section] in self._numeric_columns:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None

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

    @property
    def has_categories(self) -> bool:
        return self._has_categories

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

    def _scope(self, parent_id: int) -> tuple[pl.LazyFrame, tuple[tuple[str, object], ...], int]:
        """Return (rows under `parent_id`, its group path, level of its children)."""
        if parent_id == self._TOP_LEVEL:
            return self._active_lazy_frame(), (), 0
        node = self._nodes[parent_id]
        return filter_by_path(self._active_lazy_frame(), node.path), node.path, node.level + 1

    def _active_lazy_frame(self) -> pl.LazyFrame:
        """The rows matching the filters, without evaluating the filters again."""
        if self._matches is None:
            return self._base_lazy_frame
        return self._base_lazy_frame.join(self._matches.to_frame().lazy(), on=ROW_ID_COLUMN, how="semi")

    def _child_groups(self, parent_id: int) -> pl.DataFrame:
        groups = self._group_child_counts.get(parent_id)
        if groups is None:
            lazy_frame, _, level = self._scope(parent_id)
            groups = group_counts(lazy_frame, self._group_columns[level])
            self._group_child_counts[parent_id] = groups
        return groups

    def _fetch_group_window(self, parent_id: int, row: int) -> _GroupWindow:
        """Fetch (and cache) the window of child group nodes around `row`.

        Mirrors the leaf/flat windowing below, one level up: only the
        requested slice of distinct group values is ever pulled into Python.
        """
        _, parent_path, level = self._scope(parent_id)
        column = self._group_columns[level]
        new_offset = max(0, row - WINDOW_SIZE // 2)
        groups = self._child_groups(parent_id).slice(new_offset, WINDOW_SIZE)

        node_ids: list[int] = []
        for position, (value, count) in enumerate(zip(groups[column], groups[GROUP_COUNT_COLUMN]), start=new_offset):
            # A group keeps its id when its window is fetched again: the view
            # identifies expanded and selected child rows by it.
            node_id = self._node_ids_by_position.setdefault((parent_id, position), len(self._nodes) + 1)
            if node_id not in self._nodes:
                self._nodes[node_id] = _GroupNode(
                    node_id=node_id,
                    level=level,
                    value=value,
                    count=count,
                    path=(*parent_path, (column, value)),
                    parent_id=parent_id,
                    row_in_parent=position,
                )
            node_ids.append(node_id)

        window = _GroupWindow(offset=new_offset, node_ids=node_ids)
        self._group_windows[parent_id] = window
        return window

    def _group_node_data(self, index: QModelIndex, role: int):
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole, GROUP_ROLE):
            return None
        node = self._nodes[self._resolve_node_id(index)]
        display_value = "(empty)" if node.value is None else str(node.value)
        column_name = friendly_column_name(self._group_columns[node.level])
        if role == GROUP_ROLE:
            return column_name, display_value, node.count
        if index.column() != 0:
            return ""
        return f"{column_name}: {display_value} (Count={node.count})"

    def _leaf_data(self, index: QModelIndex, role: int):
        parent_node_id = index.internalId()  # _TOP_LEVEL when there's no grouping at all
        row = index.row()

        if role == ROW_ID_ROLE:
            return self._leaf_cell(row, ROW_ID_COLUMN, parent_node_id)
        if role == CATEGORY_ROLE:
            if not self._has_categories:
                return None
            category = event_category(self._leaf_cell(row, "parser", parent_node_id))
            return None if category is None else category.value
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            column_name = self._display_columns[index.column()]
            value = self._leaf_cell(row, column_name, parent_node_id)
            return "" if value is None else str(value)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return self._alignment(index.column())
        return None

    # -- windowed cell access -------------------------------------------------

    def _leaf_cell(self, row: int, column_name: str, parent_node_id: int):
        offset, window = self._leaf_window_containing(parent_node_id, row)
        return window[column_name][row - offset]

    def _leaf_window_containing(self, parent_node_id: int, row: int) -> tuple[int, pl.DataFrame]:
        cached = self._leaf_windows.get(parent_node_id)
        if cached is not None:
            offset, window = cached
            if offset <= row < offset + window.height:
                return cached

        size = WINDOW_SIZE if self._sort is None else SORTED_WINDOW_SIZE
        new_offset = max(0, row - size // 2)
        row_ids = self._leaf_ids(parent_node_id)
        if row_ids is None:
            window = window_slice(self._base_lazy_frame, new_offset, size)
        else:
            window = rows_by_id(self._base_lazy_frame, row_ids.slice(new_offset, size))
        fetched = (new_offset, window)
        self._leaf_windows[parent_node_id] = fetched
        return fetched

    def _leaf_ids(self, parent_node_id: int) -> pl.Series | None:
        """Ids of the rows under a last-level group, or of all rows in flat mode.

        In display order. None means every row, in file order.
        """
        if parent_node_id == self._TOP_LEVEL and self._sort is None:
            return self._matches
        row_ids = self._leaf_row_ids.get(parent_node_id)
        if row_ids is None:
            row_ids = self._sorted_leaf_ids(parent_node_id)
            self._leaf_row_ids[parent_node_id] = row_ids
        return row_ids

    def _sorted_leaf_ids(self, parent_node_id: int) -> pl.Series:
        if parent_node_id != self._TOP_LEVEL:
            lazy_frame, _, _ = self._scope(parent_node_id)
            row_ids = lazy_frame.select(ROW_ID_COLUMN).collect()[ROW_ID_COLUMN]
        elif self._matches is not None:
            row_ids = self._matches
        else:
            return self._sort.order
        if self._sort is None:
            return row_ids.sort()
        return row_ids.gather(self._sort.rank.gather(row_ids).arg_sort())

    # -- filtering --------------------------------------------------------

    @property
    def timeline_data(self) -> TimelineData:
        return self._timeline

    @property
    def filters(self) -> FilterSet:
        return self._filters

    def find_matches(self, filters: FilterSet) -> pl.Series | None:
        """Ids of the rows matching `filters`, or None if there are no filters.

        This is the slow part of filtering. It changes nothing on the model, so
        it can run in another thread, followed by apply_matches() in the GUI's.
        """
        expr = build_expression(filters, self._timeline.columns)
        return None if expr is None else matching_row_ids(self._base_lazy_frame, expr)

    def selected_values(self, column: str) -> tuple[str, ...]:
        """The values picked from the list of `column`, if any."""
        for column_filter in self._filters.column_filters:
            if column_filter.column == column and column_filter.operator is FilterOperator.IN:
                return column_filter.value
        return ()

    def is_filtered(self, column: str) -> bool:
        return any(column_filter.column == column for column_filter in self._filters.column_filters)

    def column_values(self, column: str) -> pl.DataFrame:
        """The values that can be picked in `column`, with their number of rows.

        Every filter applies except the list of values of this column, so that
        more values can be added to it. Safe to run in another thread.
        """
        others = [
            f for f in self._filters.column_filters if not (f.column == column and f.operator is FilterOperator.IN)
        ]
        expr = build_expression(replace(self._filters, column_filters=others), self._timeline.columns)
        rows = self._base_lazy_frame if expr is None else self._base_lazy_frame.filter(expr)
        return value_counts(rows, column)

    def apply_matches(self, filters: FilterSet, matches: pl.Series | None) -> None:
        self.beginResetModel()
        self._filters = filters
        self._matches = matches
        self._row_count = self._timeline.row_count() if matches is None else matches.len()
        self._rebuild_group_tree()
        self.endResetModel()

    def set_filters(self, filters: FilterSet) -> None:
        """Apply a new filter set, replacing whatever filters were active."""
        self.apply_matches(filters, self.find_matches(filters))

    def clear_filters(self) -> None:
        self.set_filters(FilterSet())

    def locate_row(self, row_id: int) -> int | None:
        """Find the row position of `row_id` in the *currently active flat* view.

        Only meaningful in flat (ungrouped) mode: in grouped mode there is no
        single top-level row per record, so this always returns a position
        relative to the flat view regardless of grouping.
        """
        row_ids = self._leaf_ids(self._TOP_LEVEL)
        if row_ids is None:
            # Ids number the rows of the file from 0.
            return row_id if 0 <= row_id < self._row_count else None
        return row_ids.index_of(row_id)

    # -- sorting ------------------------------------------------------------

    @property
    def sort_state(self) -> Sort | None:
        return self._sort

    def find_sort(self, column: str, descending: bool) -> Sort:
        """Work out the row order for apply_sort().

        This is the slow part of sorting. It changes nothing on the model, so
        it can run in another thread.
        """
        order = sorted_row_ids(self._base_lazy_frame, column, descending)
        return Sort(column, descending, order, rank=order.arg_sort())

    def apply_sort(self, sort: Sort | None) -> None:
        """Order rows by `sort` (within each group), or as in the file if None.

        Groups themselves stay sorted by value, so only the contents of rows
        change: this is a layout change rather than a reset, and open groups
        stay open.
        """
        self.layoutAboutToBeChanged.emit()
        self._sort = sort
        self._leaf_row_ids = {}
        self._leaf_windows = {}
        self.layoutChanged.emit()

    def displayed_row_ids(self) -> pl.Series | None:
        """Ids of the rows matching the filters, sorted, regardless of grouping.

        None means every row, in file order.
        """
        return self._leaf_ids(self._TOP_LEVEL)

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
        self.endResetModel()

    def clear_grouping(self) -> None:
        self.set_grouping([])

    def _rebuild_group_tree(self) -> None:
        grouped = set(self._group_columns)
        self._display_columns = [c for c in self._timeline.columns if c not in grouped]
        self._nodes = {}
        self._node_ids_by_position = {}
        self._group_windows = {}
        self._group_child_counts = {}
        self._leaf_row_ids = {}
        self._leaf_windows = {}
