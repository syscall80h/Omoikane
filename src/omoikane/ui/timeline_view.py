"""The timeline grid: a QTreeView with full-width group rows and sized columns."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QTreeView, QWidget

from omoikane.models.timeline_model import GROUP_ROLE, TimelineModel
from omoikane.ui.column_header import DraggableHeaderView
from omoikane.ui.theme import current_theme

_CELL_PADDING = 30
_MAX_FITTED_WIDTH = 340
_ROWS_MEASURED = 50


def _semibold(font: QFont) -> QFont:
    result = QFont(font)
    result.setWeight(QFont.Weight.DemiBold)
    return result


class TimelineView(QTreeView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column_widths: dict[str, int] = {}
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(True)
        self.setHeader(DraggableHeaderView(parent=self))
        self._set_expandable(False)

    def show_timeline(self, model: TimelineModel) -> None:
        """Display `model`, disposing of the previously displayed one."""
        previous = self.model()
        self.setModel(model)
        if previous is not None:
            previous.deleteLater()
        self._set_expandable(False)
        self._column_widths = self._fitted_widths(model)
        self._apply_column_widths()

    def set_grouping(self, columns: list[str]) -> None:
        """Regroup the model, keeping each remaining column at its current width."""
        self._remember_column_widths()
        self.model().set_grouping(columns)
        self._set_expandable(bool(columns))
        self._apply_column_widths()

    def _set_expandable(self, expandable: bool) -> None:
        self.setRootIsDecorated(expandable)
        self.setItemsExpandable(expandable)

    # -- column widths --------------------------------------------------------

    def _fitted_widths(self, model: TimelineModel) -> dict[str, int]:
        """Width of each column's header and first rows, within reason."""
        header_metrics = QFontMetrics(_semibold(self.font()))
        cell_metrics = self.fontMetrics()
        rows = range(min(model.rowCount(), _ROWS_MEASURED))
        widths = {}
        for column in range(model.columnCount()):
            title = model.headerData(column, Qt.Orientation.Horizontal)
            content = max((cell_metrics.horizontalAdvance(model.index(r, column).data()) for r in rows), default=0)
            width = max(header_metrics.horizontalAdvance(title), content) + _CELL_PADDING
            widths[model.column_at(column)] = min(width, _MAX_FITTED_WIDTH)
        return widths

    def _tree_indent(self) -> int:
        """Room the expand arrows take in the first column, on top of its content."""
        return self.indentation() * (len(self.model().group_columns) + 1) if self.model().is_grouped else 0

    def _remember_column_widths(self) -> None:
        for section in range(self.model().columnCount()):
            width = self.columnWidth(section) - (self._tree_indent() if section == 0 else 0)
            self._column_widths[self.model().column_at(section)] = width

    def _apply_column_widths(self) -> None:
        for section in range(self.model().columnCount()):
            width = self._column_widths[self.model().column_at(section)]
            self.setColumnWidth(section, width + (self._tree_indent() if section == 0 else 0))

    # -- painting -------------------------------------------------------------

    def drawRow(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        first = index.siblingAtColumn(0)
        group = first.data(GROUP_ROLE)
        if group is None:
            super().drawRow(painter, option, index)
            return

        # A group's label belongs to the whole row, not to the first column,
        # where it would be cut off at that column's width.
        name, value, count = group
        theme = current_theme()
        selected = self.selectionModel().isSelected(first)
        row = QRect(0, option.rect.y(), self.viewport().width(), option.rect.height())
        cell = self.visualRect(first)

        painter.save()
        painter.fillRect(row, QColor(theme.selection if selected else theme.band))
        painter.fillRect(row.adjusted(0, row.height() - 1, 0, 0), QColor(theme.border))
        self._draw_expand_arrow(painter, option, first, cell)

        x = cell.x() + 6
        for text, font, color in (
            (name, self.font(), theme.muted),
            (value, _semibold(self.font()), theme.text),
            (f"{count:,}", self.font(), theme.muted),
        ):
            painter.setFont(font)
            painter.setPen(QColor(color))
            text_rect = QRect(x, row.y(), max(0, row.right() - x), row.height())
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, text)
            x += QFontMetrics(font).horizontalAdvance(text) + 10
        painter.restore()

    def _draw_expand_arrow(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex, cell: QRect
    ) -> None:
        arrow = QStyleOptionViewItem(option)
        arrow.rect = QRect(cell.x() - self.indentation(), cell.y(), self.indentation(), cell.height())
        arrow.state = QStyle.StateFlag.State_Item | QStyle.StateFlag.State_Children | QStyle.StateFlag.State_Enabled
        if self.isExpanded(index):
            arrow.state |= QStyle.StateFlag.State_Open
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorBranch, arrow, painter, self)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.model() is not None and self.model().rowCount() == 0:
            painter = QPainter(self.viewport())
            painter.setPen(QColor(current_theme().muted))
            message = "This file has no rows." if self.model().filters.is_empty() else "No rows match these filters."
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, message)
