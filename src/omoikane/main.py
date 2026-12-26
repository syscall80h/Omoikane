"""Application entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from omoikane.core.data_loader import delete_expired_cache
from omoikane.ui.main_window import MainWindow
from omoikane.ui.theme import apply_theme, load_theme_choice


def main() -> None:
    app = QApplication(sys.argv)
    load_theme_choice()
    apply_theme(app)
    delete_expired_cache()
    window = MainWindow()
    window.resize(1200, 800)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
