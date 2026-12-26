"""The timeline grid: a table with expandable, full-width group rows."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from omoikane.models.timeline_model import (
    CATEGORY_ROLE,
    GROUP_ROLE,
    ROW_ID_ROLE,
    Sort,
    TimelineModel,
    friendly_column_name,
)
from omoikane.models.visible_rows_model import VisibleRowsModel
from omoikane.ui.column_header import FUNNEL_SPACE, DraggableHeaderView
from omoikane.ui.theme import current_theme, icon

_ROW_HEIGHT = 26
_INDENT = 20
_ARROW_SIZE = 16
_CELL_PADDING = 30
_SORT_ARROW_WIDTH = 14
_MAX_FITTED_WIDTH = 340
_ROWS_MEASURED = 50
_SELECTION_LINE = 2


def _semibold(font: QFont) -> QFont:
    result = QFont(font)
    result.setWeight(QFont.Weight.DemiBold)
    return result


class _EventDelegate(QStyledItemDelegate):
    """Colors the rows of a super timeline by the category of the event."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        category = index.data(CATEGORY_ROLE)
        if category is not None:
            # Not with BackgroundRole, which the "::item" rule of the stylesheet
            # disables. The style paints the selection over it.
            painter.fillRect(option.rect, QColor(getattr(current_theme(), category)))
        super().paint(painter, option, index)
        if option.state & QStyle.StateFlag.State_Selected and self.parent().timeline_model.has_categories:
            # The background of the selection is hard to tell from that of a category.
            accent, rect = QColor(current_theme().accent), option.rect
            painter.fillRect(rect.x(), rect.y(), rect.width(), _SELECTION_LINE, accent)
            painter.fillRect(rect.x(), rect.bottom() + 1 - _SELECTION_LINE, rect.width(), _SELECTION_LINE, accent)


class TimelineView(QTableView):
    sortRequested = Signal(str)  # raw name of the column whose header was clicked
    filterRequested = Signal(str, QPoint)  # column, and where to show its values
    cellOpened = Signal(str, str)  # column, and the content of the cell

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column_widths: dict[str, int] = {}
        self.copy_headers = True
        self.setItemDelegate(_EventDelegate(self))
        self.setHorizontalHeader(DraggableHeaderView(parent=self))
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().sortRequested.connect(
            lambda section: self.sortRequested.emit(self.model().column_at(section))
        )
        self.horizontalHeader().filterRequested.connect(self._on_filter_requested)
        self.verticalHeader().hide()
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTabKeyNavigation(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

    def _on_filter_requested(self, section: int) -> None:
        header = self.horizontalHeader()
        below = QPoint(header.sectionViewportPosition(section), header.height())
        self.filterRequested.emit(self.model().column_at(section), header.viewport().mapToGlobal(below))

    @property
    def timeline_model(self) -> TimelineModel | None:
        rows = self.model()
        return None if rows is None else rows.timeline_model

    def show_timeline(self, model: TimelineModel | None) -> None:
        """Display `model` (or nothing), disposing of the previously displayed one."""
        previous = self.model()
        if model is None:
            self.setModel(None)
        else:
            rows = VisibleRowsModel(model)
            model.setParent(rows)
            rows.setParent(self)
            self.setModel(rows)
            self._column_widths = self._fitted_widths(model)
            self._apply_column_widths()
            self._update_sort_indicator()
        if previous is not None:
            previous.deleteLater()

    def set_grouping(self, columns: list[str]) -> None:
        """Regroup the model, keeping each remaining column at its current width."""
        for section in range(self.model().columnCount()):
            self._column_widths[self.model().column_at(section)] = self.columnWidth(section)
        self.timeline_model.set_grouping(columns)
        self._apply_column_widths()
        self._update_sort_indicator()

    def set_sort(self, sort: Sort | None) -> None:
        """Sort the rows, following the selected record to its new position."""
        row_id, column = self.current_row_id(), self.currentIndex().column()
        self.timeline_model.apply_sort(sort)
        self._update_sort_indicator()
        if row_id is not None:
            self.select_record(row_id, column)

    def _update_sort_indicator(self) -> None:
        sort = self.timeline_model.sort_state
        columns = [self.model().column_at(section) for section in range(self.model().columnCount())]
        if sort is None or sort.column not in columns:
            self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        else:
            order = Qt.SortOrder.DescendingOrder if sort.descending else Qt.SortOrder.AscendingOrder
            self.horizontalHeader().setSortIndicator(columns.index(sort.column), order)

    def select_record(self, row_id: int, column: int) -> None:
        """Select and show a record, or select nothing while rows are grouped.

        Its group may be closed then, and has no known position in the grid.
        """
        row = None if self.timeline_model.is_grouped else self.timeline_model.locate_row(row_id)
        index = QModelIndex() if row is None else self.model().index(row, column)
        self.setCurrentIndex(index)
        if index.isValid():
            self.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def current_row_id(self) -> int | None:
        """Id of the selected record; None if there is none, or on a group row."""
        return self.currentIndex().data(ROW_ID_ROLE)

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
            title_width = header_metrics.horizontalAdvance(title) + _SORT_ARROW_WIDTH + FUNNEL_SPACE
            width = max(title_width, content) + _CELL_PADDING
            widths[model.column_at(column)] = min(width, _MAX_FITTED_WIDTH)
        return widths

    def _apply_column_widths(self) -> None:
        for section in range(self.model().columnCount()):
            self.setColumnWidth(section, self._column_widths[self.model().column_at(section)])

    # -- expanding groups -----------------------------------------------------

    def _group_row_at(self, event) -> int | None:
        row = self.rowAt(int(event.position().y()))
        return row if row >= 0 and self.model().is_group(row) else None

    def _toggle(self, row: int) -> None:
        self.model().set_expanded(row, not self.model().is_expanded(row))

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        row = self._group_row_at(event)
        if row is not None and event.button() == Qt.MouseButton.LeftButton:
            arrow_start = self.model().depth(row) * _INDENT
            if arrow_start <= event.position().x() < arrow_start + _INDENT:
                self._toggle(row)

    def mouseDoubleClickEvent(self, event) -> None:
        super().mouseDoubleClickEvent(event)
        row = self._group_row_at(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if row is not None:
            self._toggle(row)
        else:
            self._open_cell(self.indexAt(event.position().toPoint()))

    def _open_cell(self, index: QModelIndex) -> None:
        if index.isValid():
            self.cellOpened.emit(self.model().column_at(index.column()), index.data())

    def clipboard_text(self, column: str, value: str) -> str:
        """What copying a cell of `column` puts in the clipboard."""
        return f"{friendly_column_name(column)}\n{value}" if self.copy_headers else value

    def _copy_current_cell(self) -> None:
        index = self.currentIndex()
        if not index.isValid():
            return
        # A group row is a label, not the value of a column.
        is_group = self.model().is_group(index.row())
        value = index.data()
        text = value if is_group else self.clipboard_text(self.model().column_at(index.column()), value)
        QApplication.clipboard().setText(text)

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Copy):
            self._copy_current_cell()
            return
        row = self.currentIndex().row()
        expand = {Qt.Key.Key_Right: True, Qt.Key.Key_Left: False}.get(event.key())
        if expand is not None and row >= 0 and self.model().is_group(row):
            self.model().set_expanded(row, expand)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and row >= 0 and not self.model().is_group(row):
            self._open_cell(self.currentIndex())
        else:
            super().keyPressEvent(event)

    # -- painting -------------------------------------------------------------

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.model() is None:
            return
        painter = QPainter(self.viewport())
        if self.model().rowCount() == 0:
            painter.setPen(QColor(current_theme().muted))
            no_filters = self.timeline_model.filters.is_empty()
            message = "This file has no rows." if no_filters else "No rows match these filters."
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, message)
        elif self.timeline_model.is_grouped:
            last = self.rowAt(self.viewport().height() - 1)
            for row in range(self.rowAt(0), (last if last >= 0 else self.model().rowCount() - 1) + 1):
                self._paint_group_row(painter, row)

    def _paint_group_row(self, painter: QPainter, row: int) -> None:
        """Cover a group's cells with its label, across the whole row.

        In the first cell it would be cut off at that column's width, and
        scrolled out of sight with it.
        """
        index = self.model().index(row, 0)
        group = index.data(GROUP_ROLE)
        if group is None:
            return
        name, value, count = group
        theme = current_theme()
        selected = self.selectionModel().isSelected(index)
        rect = QRect(0, self.rowViewportPosition(row), self.viewport().width(), self.rowHeight(row))
        painter.fillRect(rect, QColor(theme.selection if selected else theme.band))
        painter.fillRect(rect.adjusted(0, rect.height() - 1, 0, 0), QColor(theme.border))

        x = self.model().depth(row) * _INDENT
        arrow = QRect(x + 2, rect.y() + (rect.height() - _ARROW_SIZE) // 2, _ARROW_SIZE, _ARROW_SIZE)
        icon("chevron-down" if self.model().is_expanded(row) else "chevron-right").paint(painter, arrow)

        x += _INDENT + 4
        for text, font, color in (
            (name, self.font(), theme.muted),
            (value, _semibold(self.font()), theme.text),
            (f"{count:,}", self.font(), theme.muted),
        ):
            painter.setFont(font)
            painter.setPen(QColor(color))
            text_rect = QRect(x, rect.y(), max(0, rect.right() - x), rect.height())
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, text)
            x += QFontMetrics(font).horizontalAdvance(text) + 10
