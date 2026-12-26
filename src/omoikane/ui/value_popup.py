"""Drop-down list of the values of a column, to tick the ones to keep."""

from __future__ import annotations

from html import escape

import polars as pl
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from omoikane.core.data_loader import GROUP_COUNT_COLUMN

# A column can have millions of values: only this many become list items.
MAX_LISTED = 1000
_LISTED_LENGTH = 100
_TOOLTIP_LENGTH = 2000


def shorten(value: str, length: int) -> str:
    """`value` on one line of at most `length` characters, for display."""
    line = " ".join(value[: length * 2].split())
    return line if len(value) <= length else f"{line[: length - 1]}…"


class ValuePopup(QFrame):
    """Nothing is ticked at first: ticked values are kept, none means no filter."""

    applied = Signal(object)  # tuple of the ticked values

    def __init__(self, values: pl.DataFrame, selected: tuple[str, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("valuePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        column = values.columns[0]
        self._values = values.rename({column: "value", GROUP_COUNT_COLUMN: "count"})
        # Ticked values come first, so that they are all in sight, including
        # those that other filters currently hide.
        if selected:
            ticked = pl.DataFrame({"value": list(selected)}, schema={"value": pl.String}).join(
                self._values, on="value", how="left", maintain_order="left"
            )
            unticked = self._values.filter(~pl.col("value").is_in(list(selected)))
            self._values = pl.concat([ticked.with_columns(pl.col("count").fill_null(0).cast(unticked["count"].dtype)), unticked])
        self._checked = set(selected)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search values...")
        self.search_edit.setAccessibleName("Search values")
        self.search_edit.textChanged.connect(self._fill)

        self.list = QListWidget()
        self.list.setAccessibleName("Values")
        self.list.setUniformItemSizes(True)
        self.list.itemChanged.connect(self._on_item_changed)
        # Clicking the text ticks the value too, not only clicking its box.
        self.list.itemPressed.connect(self._on_item_pressed)
        self.list.itemClicked.connect(self._on_item_clicked)

        self.note = QLabel()
        self.note.setObjectName("valueNote")

        clear_button = QPushButton("Clear")
        clear_button.clicked.connect(lambda: self._finish(()))
        apply_button = QPushButton("Apply")
        apply_button.setObjectName("primary")
        apply_button.clicked.connect(self._apply)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(clear_button)
        buttons.addWidget(apply_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search_edit)
        layout.addWidget(self.list)
        layout.addWidget(self.note)
        layout.addLayout(buttons)
        self.resize(320, 380)
        self._fill("")

    def popup(self, position: QPoint) -> None:
        screen = self.screen().availableGeometry()
        x = max(screen.left(), min(position.x(), screen.right() - self.width()))
        self.move(x, max(screen.top(), min(position.y(), screen.bottom() - self.height())))
        self.show()
        self.search_edit.setFocus()

    def _fill(self, text: str) -> None:
        matches = self._values
        if text:
            matches = matches.filter(pl.col("value").str.to_lowercase().str.contains(text.lower(), literal=True))
        self.list.blockSignals(True)
        self.list.clear()
        for value, count in matches.head(MAX_LISTED).iter_rows():
            item = QListWidgetItem(f"{shorten(value, _LISTED_LENGTH) or '(blank)'}  ({count:,})", self.list)
            # Qt reads tooltips as HTML when they look like it: a hostile value
            # could make it load a file, even from the network on Windows.
            item.setToolTip(f'<p style="white-space: pre-wrap">{escape(value[:_TOOLTIP_LENGTH])}</p>')
            item.setData(Qt.ItemDataRole.UserRole, value)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if value in self._checked else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)
        if matches.height > MAX_LISTED:
            self.note.setText(f"First {MAX_LISTED:,} of {matches.height:,} values: search to find the others.")
        else:
            self.note.setText(f"{matches.height:,} values")

    def _on_item_pressed(self, item: QListWidgetItem) -> None:
        self._state_when_pressed = item.checkState()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        # A click on the box has already toggled it by now.
        if item.checkState() == self._state_when_pressed:
            checked = item.checkState() == Qt.CheckState.Checked
            item.setCheckState(Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        value = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            self._checked.add(value)
        else:
            self._checked.discard(value)

    def _apply(self) -> None:
        self._finish(tuple(sorted(self._checked)))

    def _finish(self, values: tuple[str, ...]) -> None:
        self.close()
        self.applied.emit(values)
