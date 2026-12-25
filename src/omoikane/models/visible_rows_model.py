"""Flat table of the rows currently visible in a TimelineModel's tree.

Qt's table view only looks at the rows on screen, whereas its tree view visits
every row on each reset or expansion, which takes seconds on a large file. This
model lets the table view show the tree: it only keeps track of the expanded
groups, and works out from them which tree row any visible row stands for. Its
cost depends on how many groups are open, never on how many rows they hold.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from omoikane.models.timeline_model import GROUP_ROLE, TimelineModel


@dataclass
class _Branch:
    """The children of one tree node that has been expanded (or of the root)."""

    parent: QModelIndex  # in the TimelineModel
    depth: int
    row_count: int
    is_open: bool = True
    # Groups expanded among the children, by row. Closed ones are kept, so
    # that reopening a group finds its subgroups as they were left.
    expanded: dict[int, _Branch] = field(default_factory=dict)

    def visible_rows(self) -> int:
        return self.row_count + sum(b.visible_rows() for b in self.expanded.values()) if self.is_open else 0


class VisibleRowsModel(QAbstractTableModel):
    def __init__(self, timeline_model: TimelineModel, parent=None) -> None:
        super().__init__(parent)
        self.timeline_model = timeline_model
        timeline_model.modelAboutToBeReset.connect(self.beginResetModel)
        timeline_model.modelReset.connect(self._on_source_reset)
        # Sorting changes what rows contain, not which ones are visible.
        timeline_model.layoutAboutToBeChanged.connect(self.layoutAboutToBeChanged)
        timeline_model.layoutChanged.connect(self.layoutChanged)
        self._rebuild()

    def _rebuild(self) -> None:
        self._root = _Branch(QModelIndex(), depth=0, row_count=self.timeline_model.rowCount())
        self._refresh_layout()

    def _refresh_layout(self) -> None:
        self._row_count = self._root.visible_rows()
        self._located: dict[int, tuple[_Branch, int]] = {}

    def _on_source_reset(self) -> None:
        self._rebuild()
        self.endResetModel()

    # -- mapping --------------------------------------------------------------

    def _locate(self, row: int) -> tuple[_Branch, int]:
        """The branch that visible row `row` belongs to, and its row in there."""
        located = self._located.get(row)
        if located is None:
            located = self._located[row] = self._search(self._root, row)
        return located

    def _search(self, branch: _Branch, row: int) -> tuple[_Branch, int]:
        # `row` counts from the top of `branch`; take off the rows inserted by
        # each expanded group above it.
        for position in sorted(branch.expanded):
            if row <= position:
                break
            child = branch.expanded[position]
            child_rows = child.visible_rows()
            if row <= position + child_rows:
                return self._search(child, row - position - 1)
            row -= child_rows
        return branch, row

    def _source_index(self, row: int, column: int) -> QModelIndex:
        branch, branch_row = self._locate(row)
        return self.timeline_model.index(branch_row, column, branch.parent)

    # -- groups ---------------------------------------------------------------

    def is_group(self, row: int) -> bool:
        return self.index(row, 0).data(GROUP_ROLE) is not None

    def depth(self, row: int) -> int:
        return self._locate(row)[0].depth

    def is_expanded(self, row: int) -> bool:
        branch, branch_row = self._locate(row)
        child = branch.expanded.get(branch_row)
        return child is not None and child.is_open

    def set_expanded(self, row: int, expanded: bool) -> None:
        if not self.is_group(row) or self.is_expanded(row) == expanded:
            return
        branch, branch_row = self._locate(row)
        child = branch.expanded.get(branch_row)
        if child is None:
            source = self._source_index(row, 0)
            child = _Branch(source, branch.depth + 1, self.timeline_model.rowCount(source))

        if expanded:
            child.is_open = True
            self.beginInsertRows(QModelIndex(), row + 1, row + child.visible_rows())
            branch.expanded[branch_row] = child
            self._refresh_layout()
            self.endInsertRows()
        else:
            self.beginRemoveRows(QModelIndex(), row + 1, row + child.visible_rows())
            child.is_open = False
            self._refresh_layout()
            self.endRemoveRows()

    # -- QAbstractTableModel protocol -----------------------------------------

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else self._row_count

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else self.timeline_model.columnCount()

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        return self.timeline_model.data(self._source_index(index.row(), index.column()), role)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        return self.timeline_model.headerData(section, orientation, role)

    def column_at(self, section: int) -> str:
        return self.timeline_model.column_at(section)
