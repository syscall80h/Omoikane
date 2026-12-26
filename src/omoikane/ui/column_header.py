"""Column headers (click to sort, drag to group, funnel to filter) and the group box.

Dragging a header section out of DraggableHeaderView (a small pixmap with
the column name follows the cursor, via QDrag.setPixmap) and dropping it on
the GroupBox above the grid adds it as a grouping level: first drop starts a
single-level grouping, dropping again while already grouped appends the
column as the innermost level. Column headers in the grid itself are drag
*sources* only - they are not drop targets, grouping only happens through
the GroupBox.

The GroupBox renders its levels as a cascading staircase (each level offset
down and to the right of the previous one), matching Eric Zimmerman's
Timeline Explorer's own group box, to read as a small tree of nesting
levels rather than a flat list. A pill's close button (or double-clicking the
pill) removes just that grouping level; double-clicking empty space in the
GroupBox clears grouping entirely.
"""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QHeaderView, QLabel, QSizePolicy, QToolButton, QWidget

from omoikane.models.timeline_model import friendly_column_name
from omoikane.ui.theme import current_theme, icon

COLUMN_MIME_TYPE = "application/x-omoikane-column"

_SORT_ARROW_SIZE = 12
_SORT_ARROW_MARGIN = 8
_FUNNEL_SIZE = 14
_FUNNEL_MARGIN = 7
# Right padding of the sections in the stylesheet, which keeps titles clear of the funnel.
FUNNEL_SPACE = 26


def _column_drag_pixmap(text: str, font) -> QPixmap:
    metrics = QFontMetrics(font)
    padding_x, padding_y = 10, 6
    width = metrics.horizontalAdvance(text) + padding_x * 2
    height = metrics.height() + padding_y * 2

    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    theme = current_theme()
    painter.setBrush(QColor(theme.accent))
    painter.setPen(QColor(theme.accent))
    painter.drawRoundedRect(QRect(0, 0, width - 1, height - 1), 5, 5)
    painter.setPen(QColor(theme.on_accent))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pixmap


def _tinted(name: str, color: str) -> QPixmap:
    # Twice the size painted, to stay sharp on high-density screens.
    pixmap = icon(name).pixmap(_FUNNEL_SIZE * 2, _FUNNEL_SIZE * 2)
    painter = QPainter(pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(color))
    painter.end()
    return pixmap


class DraggableHeaderView(QHeaderView):
    sortRequested = Signal(int)  # section that was clicked

    filterRequested = Signal(int)  # section whose funnel was clicked

    def __init__(self, orientation: Qt.Orientation = Qt.Orientation.Horizontal, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._press_pos: QPoint | None = None
        self._press_section: int = -1
        self._dragging = False

    def funnel_rect(self, section: int) -> QRect:
        """Where the filter button of `section` is, in viewport coordinates."""
        right = self.sectionViewportPosition(section) + self.sectionSize(section)
        y = (self.height() - _FUNNEL_SIZE) // 2
        return QRect(right - _FUNNEL_MARGIN - _FUNNEL_SIZE, y, _FUNNEL_SIZE, _FUNNEL_SIZE)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            section = self.logicalIndexAt(position)
            if section >= 0 and self.funnel_rect(section).adjusted(-2, -4, 0, 4).contains(position):
                self.filterRequested.emit(section)
                return

            self._press_pos = event.position().toPoint()
            is_over_resize_handle = self.cursor().shape() == Qt.CursorShape.SplitHCursor
            self._press_section = -1 if is_over_resize_handle else self.logicalIndexAt(self._press_pos)
            self._dragging = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (
            self._press_pos is not None
            and event.buttons() & Qt.MouseButton.LeftButton
            and not self._dragging
            and self._press_section >= 0
        ):
            distance = (event.position().toPoint() - self._press_pos).manhattanLength()
            if distance >= QApplication.startDragDistance():
                self._start_drag(self._press_section)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        section = self._press_section
        released_on = self.logicalIndexAt(event.position().toPoint())
        is_click = section >= 0 and section == released_on and not self._dragging
        self._press_pos = None
        self._press_section = -1
        self._dragging = False
        super().mouseReleaseEvent(event)
        if is_click:
            self.sortRequested.emit(section)

    def paintSection(self, painter: QPainter, rect: QRect, section: int) -> None:
        # Qt's own indicator is always on the right, over the end of the
        # right-aligned titles: draw it on the side the title leaves free.
        painter.save()
        super().paintSection(painter, rect, section)
        painter.restore()
        filtered = self.model().timeline_model.is_filtered(self.model().column_at(section))
        if filtered:
            painter.drawPixmap(self.funnel_rect(section), _tinted("filter-active", current_theme().accent))
        else:
            icon("filter").paint(painter, self.funnel_rect(section))
        if section != self.sortIndicatorSection():
            return
        alignment = self.model().headerData(section, self.orientation(), Qt.ItemDataRole.TextAlignmentRole)
        if alignment is not None and alignment & Qt.AlignmentFlag.AlignRight:
            x = rect.left() + _SORT_ARROW_MARGIN
        else:
            x = rect.right() - FUNNEL_SPACE - _SORT_ARROW_SIZE
        y = rect.center().y() - _SORT_ARROW_SIZE // 2
        name = "arrow-up" if self.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder else "arrow-down"
        icon(name).paint(painter, QRect(x, y, _SORT_ARROW_SIZE, _SORT_ARROW_SIZE))

    def _start_drag(self, section: int) -> None:
        model = self.model()
        if model is None:
            return
        column_name = model.column_at(section)
        if not column_name:
            return

        self._dragging = True
        mime_data = QMimeData()
        mime_data.setData(COLUMN_MIME_TYPE, column_name.encode("utf-8"))
        mime_data.setText(column_name)

        pixmap = _column_drag_pixmap(friendly_column_name(column_name), self.font())

        drag = QDrag(self)
        drag.setMimeData(mime_data)
        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(pixmap.width() // 2, pixmap.height() // 2))
        drag.exec(Qt.DropAction.MoveAction)


class _GroupChip(QFrame):
    """One pill in the group box: column name, sort direction, remove button."""

    removeRequested = Signal(str)

    def __init__(self, column: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column = column
        self.setObjectName("groupChip")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 6, 3)
        layout.setSpacing(4)
        name_label = QLabel(friendly_column_name(column))
        name_label.setTextFormat(Qt.TextFormat.PlainText)  # the name comes from the CSV: never read it as HTML
        layout.addWidget(name_label)
        sort_label = QLabel()  # grouping is always sorted ascending
        sort_label.setPixmap(icon("arrow-up").pixmap(12, 12))
        sort_label.setToolTip("Sorted ascending")
        layout.addWidget(sort_label)
        remove_button = QToolButton()
        remove_button.setIcon(icon("close"))
        remove_button.setToolTip("Remove this grouping level")
        remove_button.setAccessibleName(f"Remove grouping by {friendly_column_name(column)}")
        remove_button.clicked.connect(lambda: self.removeRequested.emit(column))
        layout.addWidget(remove_button)

    def mouseDoubleClickEvent(self, event) -> None:
        # Accepting (rather than leaving unhandled) stops this from also
        # reaching GroupBox.mouseDoubleClickEvent, which clears everything.
        event.accept()
        self.removeRequested.emit(self._column)


class GroupBox(QWidget):
    """The group-by box above the grid: one pill per grouping level, laid out
    as a descending staircase (outer level top-left, each nested level
    offset down-and-right) so the nesting reads as a small tree.
    """

    groupingRequested = Signal(str)
    groupingLevelRemoved = Signal(str)
    groupingCleared = Signal()

    _PLACEHOLDER = "Drag a column header here to group by it"
    _MARGIN = 8
    _STEP_X = 12
    _STEP_Y = 14

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("groupBox")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAcceptDrops(True)
        self._grouped_columns: list[str] = []
        self._chips: list[QWidget] = []
        self._placeholder: QLabel | None = None
        self._render_chips()

    def _set_drag_active(self, active: bool) -> None:
        self.setProperty("dragActive", active)
        # Dynamic properties are only re-read by the stylesheet on polish.
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(COLUMN_MIME_TYPE):
            self._set_drag_active(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._set_drag_active(False)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(COLUMN_MIME_TYPE):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self._set_drag_active(False)
        mime_data = event.mimeData()
        if not mime_data.hasFormat(COLUMN_MIME_TYPE):
            return
        column_name = bytes(mime_data.data(COLUMN_MIME_TYPE)).decode("utf-8")
        event.acceptProposedAction()
        self.groupingRequested.emit(column_name)

    def mouseDoubleClickEvent(self, event) -> None:
        if self._grouped_columns:
            self.clear_grouping()

    def set_grouped_columns(self, columns: list[str]) -> None:
        self._grouped_columns = list(columns)
        self._render_chips()

    def clear_grouping(self) -> None:
        self.set_grouped_columns([])
        self.groupingCleared.emit()

    def _render_chips(self) -> None:
        for widget in (*self._chips, self._placeholder):
            if widget is not None:
                # deleteLater() alone leaves the widget painting at its old
                # position until the deferred deletion actually runs;
                # detaching it from its parent now makes it disappear
                # immediately.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._chips = []
        self._placeholder = None

        if not self._grouped_columns:
            self._placeholder = QLabel(self._PLACEHOLDER, self)
            self._placeholder.move(self._MARGIN, self._MARGIN)
            self._placeholder.adjustSize()
            self._placeholder.show()
            self.setMinimumHeight(self._placeholder.height() + self._MARGIN * 2)
            return

        x, y = self._MARGIN, self._MARGIN
        bottom = y
        for column in self._grouped_columns:
            chip = _GroupChip(column, self)
            chip.removeRequested.connect(self.groupingLevelRemoved.emit)
            chip.adjustSize()
            chip.move(x, y)
            chip.show()
            self._chips.append(chip)
            bottom = max(bottom, y + chip.height())
            x += chip.width() + self._STEP_X
            y += self._STEP_Y

        self.setMinimumHeight(bottom + self._MARGIN)
