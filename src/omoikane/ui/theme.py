"""Application look: light and dark palettes plus the shared Qt stylesheet.

Two palettes, each light and dark: Omoikane's own and Catppuccin. By default it
follows the operating system's color scheme, live. Omoikane's accent is ai-iro,
the traditional Japanese indigo, and is reserved for the primary action, focus
and selection; the shell is a neutral tinted slightly toward it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from omoikane.ui.settings import settings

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
    check: str = "check"  # icon of a ticked box, visible on the accent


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

# https://catppuccin.com/palette, with mauve as the accent. The row colors are
# the palette's hues blended into its background.
LATTE = Theme(
    shell="#e6e9ef",
    surface="#eff1f5",
    stripe="#e9ebf1",
    band="#dce0e8",
    border="#bcc0cc",
    text="#4c4f69",
    muted="#55586f",
    accent="#8839ef",
    accent_hover="#7528d9",
    on_accent="#ffffff",
    selection="#dccdf6",
    danger="#b80d32",
    execution="#ecccd6",
    opening="#d3e6d5",
    web="#f2ddcf",
    event_log="#ccd9f5",
    registry="#dfd0f6",
)

MOCHA = Theme(
    shell="#181825",
    surface="#1e1e2e",
    stripe="#232334",
    band="#313244",
    border="#45475a",
    text="#cdd6f4",
    muted="#a6adc8",
    accent="#cba6f7",
    accent_hover="#b98ef0",
    on_accent="#11111b",
    selection="#413c58",
    danger="#f38ba8",
    execution="#4e3143",
    opening="#304239",
    web="#51382f",
    event_log="#2e3a5a",
    registry="#3f355a",
    check="check-dark",
)

# Name in the settings -> (label, light theme, dark theme).
PALETTES = {
    "omoikane": ("Omoikane", LIGHT, DARK),
    "catppuccin": ("Catppuccin", LATTE, MOCHA),
}
# Name in the settings -> label.
APPEARANCES = {"system": "Follow System", "light": "Light", "dark": "Dark"}

_choice = {"palette": "omoikane", "appearance": "system"}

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
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url("$icons/$check.svg"); }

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
    background: $shell; color: $muted; font-weight: 600; padding: 0 26px 0 11px; min-height: 30px;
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
QFrame#valuePopup { background: $shell; border: 1px solid $border; }
QListWidget { background: $surface; color: $text; border: 1px solid $border; border-radius: 6px; }
QLabel#valueNote { color: $muted; }
QPlainTextEdit {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 6px;
    selection-background-color: $accent; selection-color: $on_accent;
}
""")


def icon(name: str) -> QIcon:
    return QIcon(str(_ICON_DIR / f"{name}.svg"))


def current_theme() -> Theme:
    _label, light, dark = PALETTES[_choice["palette"]]
    appearance = _choice["appearance"]
    if appearance == "system":
        appearance = "dark" if QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    return dark if appearance == "dark" else light


def theme_choice() -> tuple[str, str]:
    """The palette and appearance in use, as keys of PALETTES and APPEARANCES."""
    return _choice["palette"], _choice["appearance"]


def set_theme(palette: str, appearance: str) -> None:
    """Change the look of the application and remember it for next time."""
    _select(palette, appearance)
    store = settings()
    store.setValue("theme/palette", _choice["palette"])
    store.setValue("theme/appearance", _choice["appearance"])
    _restyle(QApplication.instance())


def load_theme_choice() -> None:
    store = settings()
    _select(store.value("theme/palette"), store.value("theme/appearance"))


def _select(palette: object, appearance: object) -> None:
    # Unknown names, say from another version, give the default.
    _choice["palette"] = palette if palette in PALETTES else "omoikane"
    _choice["appearance"] = appearance if appearance in APPEARANCES else "system"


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
