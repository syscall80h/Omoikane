"""Drag & drop grouping: draggable column headers + a group box drop target.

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
levels rather than a flat list. Double-clicking a single pill removes just
that grouping level; double-clicking empty space in the GroupBox clears
grouping entirely.
"""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QHeaderView, QLabel, QSizePolicy, QWidget

from omoikane.models.timeline_model import friendly_column_name

COLUMN_MIME_TYPE = "application/x-omoikane-column"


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
    painter.setBrush(QColor(50, 50, 50, 235))
    painter.setPen(QColor(120, 170, 255))
    painter.drawRoundedRect(QRect(0, 0, width - 1, height - 1), 5, 5)
    painter.setPen(QColor(255, 255, 255))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pixmap


class DraggableHeaderView(QHeaderView):
    def __init__(self, orientation: Qt.Orientation = Qt.Orientation.Horizontal, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self._press_pos: QPoint | None = None
        self._press_section: int = -1
        self._dragging = False

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self._press_section = self.logicalIndexAt(self._press_pos)
            self._dragging = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        is_over_resize_handle = self.cursor().shape() == Qt.CursorShape.SplitHCursor
        if (
            self._press_pos is not None
            and event.buttons() & Qt.MouseButton.LeftButton
            and not self._dragging
            and self._press_section >= 0
            and not is_over_resize_handle
        ):
            distance = (event.position().toPoint() - self._press_pos).manhattanLength()
            if distance >= QApplication.startDragDistance():
                self._start_drag(self._press_section)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._press_pos = None
        self._press_section = -1
        self._dragging = False
        super().mouseReleaseEvent(event)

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
    """One pill in the group box, e.g. "Parent Path  ▲"."""

    removeRequested = Signal(str)

    def __init__(self, column: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column = column
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setToolTip("Double-click to remove this grouping level")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 6, 3)
        layout.setSpacing(4)
        layout.addWidget(QLabel(friendly_column_name(column)))
        layout.addWidget(QLabel("▲"))  # ascending sort indicator (grouping is always sorted ascending)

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
    _MARGIN = 6
    _STEP_X = 20
    _STEP_Y = 20

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._grouped_columns: list[str] = []
        self._chips: list[QWidget] = []
        self._placeholder: QLabel | None = None
        self._render_chips()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(COLUMN_MIME_TYPE):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(COLUMN_MIME_TYPE):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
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
