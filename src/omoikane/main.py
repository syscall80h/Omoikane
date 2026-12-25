"""Application entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from omoikane.ui.main_window import MainWindow
from omoikane.ui.theme import apply_theme


def main() -> None:
    app = QApplication(sys.argv)
    apply_theme(app)
    window = MainWindow()
    window.resize(1200, 800)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
