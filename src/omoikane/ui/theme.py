"""Application look: light and dark palettes plus the shared Qt stylesheet.

Follows the operating system's color scheme, live. The accent is ai-iro, the
traditional Japanese indigo, and is reserved for the primary action, focus and
selection; the shell is a neutral tinted slightly toward it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

_ICON_DIR = Path(__file__).parent / "icons"


@dataclass(frozen=True)
class Theme:
    shell: str  # window background, behind the panels
    surface: str  # grid and input background
    stripe: str  # alternate grid rows
    band: str  # group rows, chips and hovered controls
    border: str
    text: str
    muted: str  # secondary text
    accent: str
    accent_hover: str
    on_accent: str
    selection: str
    danger: str
    execution: str  # rows of a super timeline, named after the values of EventCategory
    opening: str
    web: str
    event_log: str
    registry: str


LIGHT = Theme(
    shell="#edf1f4",
    surface="#ffffff",
    stripe="#f7f9fb",
    band="#e2e9ee",
    border="#c9d3da",
    text="#17232c",
    muted="#53626e",
    accent="#165e83",
    accent_hover="#104a68",
    on_accent="#ffffff",
    selection="#cfe3ee",
    danger="#b23a12",
    execution="#fbdcdc",
    opening="#d9f0dc",
    web="#fde6c8",
    event_log="#d8e6fb",
    registry="#e9def8",
)

DARK = Theme(
    shell="#10171c",
    surface="#172027",
    stripe="#1b252d",
    band="#25323b",
    border="#35444f",
    text="#e3eaef",
    muted="#aab9c3",
    accent="#2b789f",
    accent_hover="#23688b",
    on_accent="#ffffff",
    selection="#1f4a61",
    danger="#ff9068",
    execution="#54282c",
    opening="#1f4429",
    web="#533a17",
    event_log="#1e3760",
    registry="#402c5c",
)

_STYLESHEET = Template("""
QMainWindow, QMenuBar, QStatusBar { background: $shell; color: $text; }
QMenuBar { padding: 4px 2px; }
QMenuBar::item { padding: 4px 10px; border-radius: 4px; background: transparent; }
QMenuBar::item:selected { background: $band; }
QMenu { background: $surface; color: $text; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: $selection; }
QStatusBar { color: $muted; padding: 2px 8px; }
QStatusBar::item { border: none; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px 6px; }

QLineEdit, QComboBox, QDateTimeEdit {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 6px;
    padding: 0 10px; min-height: 30px;
    selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit:hover, QComboBox:hover, QDateTimeEdit:hover { border-color: $muted; }
QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus { border: 2px solid $accent; padding: 0 9px; min-height: 28px; }
QLineEdit { placeholder-text-color: $muted; }
QLineEdit[invalid="true"] { border-color: $danger; }
QComboBox::drop-down, QDateTimeEdit::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right; width: 26px; border: none;
}
QComboBox::down-arrow, QDateTimeEdit::down-arrow { image: url("$icons/chevron-down.svg"); width: 16px; height: 16px; }
QComboBox QAbstractItemView {
    background: $surface; color: $text; border: 1px solid $border; outline: none;
    selection-background-color: $selection; selection-color: $text;
}

QCheckBox { color: $text; spacing: 7px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid $muted; border-radius: 4px; background: $surface;
}
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: $accent; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url("$icons/check.svg"); }

QPushButton {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 6px;
    padding: 0 14px; min-height: 30px;
}
QPushButton:hover { background: $band; }
QPushButton:focus { border-color: $accent; }
QPushButton:pressed { background: $selection; }
QPushButton#primary { background: $accent; color: $on_accent; border-color: $accent; font-weight: 600; }
QPushButton#primary:hover, QPushButton#primary:pressed { background: $accent_hover; border-color: $accent_hover; }
QPushButton#primary:focus { border: 2px solid $text; padding: 0 13px; min-height: 28px; }

QPushButton#filterChip { background: $band; border-color: $band; padding: 0 8px 0 10px; min-height: 24px; }
QPushButton#filterChip:hover, QPushButton#filterChip:focus { border-color: $accent; }

QWidget#groupBox { border: 1px dashed $muted; border-radius: 6px; }
QWidget#groupBox[dragActive="true"] { border: 1px solid $accent; background: $selection; }
QWidget#groupBox > QLabel { color: $muted; }
QFrame#groupChip { background: $band; border: 1px solid $border; border-radius: 6px; }
QFrame#groupChip QToolButton { border: none; border-radius: 4px; padding: 1px; }
QFrame#groupChip QToolButton:hover, QFrame#groupChip QToolButton:focus { background: $selection; }

QTableView {
    background: $surface; alternate-background-color: $stripe; color: $text;
    border: 1px solid $border; border-radius: 6px; outline: none;
}
QTableView::item { padding: 0 8px; border: none; }
QTableView::item:selected { background: $selection; color: $text; }
QHeaderView { background: $shell; border: none; }
QHeaderView::section {
    background: $shell; color: $muted; font-weight: 600; padding: 0 11px; min-height: 30px;
    border: none; border-right: 1px solid $border; border-bottom: 1px solid $border;
}
QHeaderView::section:hover { background: $band; color: $text; }

QAbstractScrollArea::corner { background: transparent; border: none; }
QScrollBar { background: transparent; border: none; }
QScrollBar:vertical { width: 12px; }
QScrollBar:horizontal { height: 12px; }
QScrollBar::handle { background: $border; border-radius: 4px; margin: 2px; }
QScrollBar::handle:vertical { min-height: 32px; }
QScrollBar::handle:horizontal { min-width: 32px; }
QScrollBar::handle:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QLabel#emptyTitle { font-size: 20px; font-weight: 600; }
QLabel#emptyHint { color: $muted; }
QLabel#filterError { color: $danger; }
""")


def icon(name: str) -> QIcon:
    return QIcon(str(_ICON_DIR / f"{name}.svg"))


def current_theme() -> Theme:
    is_dark = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return DARK if is_dark else LIGHT


def apply_theme(app: QApplication) -> None:
    """Style `app`, and restyle it whenever the system color scheme changes."""
    # PySide6 bundles its own Qt, which only ships the Windows/Fusion styles -
    # it can't load system style plugins (e.g. kvantum on KDE), so relying on
    # the platform's default style can silently fall back to an unstyled,
    # all-white look. Fusion is always available and fully themed.
    app.setStyle("Fusion")
    _restyle(app)
    app.styleHints().colorSchemeChanged.connect(lambda _scheme: _restyle(app))


def _restyle(app: QApplication) -> None:
    theme = current_theme()
    app.setPalette(_palette(theme))
    app.setStyleSheet(_STYLESHEET.substitute(asdict(theme), icons=_ICON_DIR.as_posix()))


def _palette(theme: Theme) -> QPalette:
    """Cover what the stylesheet doesn't reach: dialogs, calendar popup, placeholders."""
    palette = QPalette(QColor(theme.shell))
    roles = {
        QPalette.ColorRole.Window: theme.shell,
        QPalette.ColorRole.WindowText: theme.text,
        QPalette.ColorRole.Base: theme.surface,
        QPalette.ColorRole.AlternateBase: theme.stripe,
        QPalette.ColorRole.Text: theme.text,
        QPalette.ColorRole.ButtonText: theme.text,
        QPalette.ColorRole.PlaceholderText: theme.muted,
        QPalette.ColorRole.Highlight: theme.accent,
        QPalette.ColorRole.HighlightedText: theme.on_accent,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(theme.muted))
    return palette
