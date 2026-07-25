"""Application entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from omoikane.ui.main_window import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    # PySide6 bundles its own Qt, which only ships the Windows/Fusion styles -
    # it can't load system style plugins (e.g. kvantum on KDE), so relying on
    # the platform's default style can silently fall back to an unstyled,
    # all-white look. Fusion is always available and fully themed.
    app.setStyle("Fusion")
    window = MainWindow()
    window.resize(1200, 800)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
