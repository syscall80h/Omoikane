"""Window showing the whole content of one cell."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout, QWidget


class CellDialog(QDialog):
    def __init__(
        self, title: str, value: str, clipboard_text: Callable[[], str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self.text = QPlainTextEdit()
        self.text.setPlainText(value)
        self.text.setReadOnly(True)
        self.text.setAccessibleName(title)
        # Paths and encoded data have no spaces to wrap at.
        self.text.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        copy_button = buttons.addButton("Copy", QDialogButtonBox.ButtonRole.ActionRole)
        # Not the text of the widget, which stores line breaks its own way.
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(clipboard_text()))
        buttons.rejected.connect(self.close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(buttons)
        self.resize(640, 360)
