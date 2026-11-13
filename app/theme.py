"""The TimeWise dark theme (Windows 11 style), shared by the app and the report screenshots."""
from pathlib import Path

from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QStyleFactory

UI_DIR = Path(__file__).parent / "ui"
ACCENT = "#4cc2ff"
ICONS = (Path(__file__).parent / "icons").as_posix()

STYLE = f"""
QMainWindow, QDialog {{ background: #202020; }}
QMenuBar {{ background: #202020; padding: 2px; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QLineEdit, QComboBox, QSpinBox, QTimeEdit, QDateEdit, QDateTimeEdit, QPlainTextEdit, QTextEdit {{
    background: #2d2d2d; border: 1px solid #3a3a3a; border-bottom: 1px solid #8a8a8a;
    border-radius: 4px; padding: 3px 6px; min-height: 18px; }}
QLineEdit:focus {{ border-bottom: 2px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none; background: transparent; width: 16px; }}
QComboBox::down-arrow, QAbstractSpinBox::down-arrow {{ image: url({ICONS}/down.svg); width: 8px; height: 5px; }}
QAbstractSpinBox::up-arrow {{ image: url({ICONS}/up.svg); width: 8px; height: 5px; }}
QPushButton {{ background: #2d2d2d; border: 1px solid #3a3a3a; border-radius: 4px;
    padding: 4px 14px; min-width: 60px; min-height: 18px; }}
QPushButton:default {{ border: 1px solid {ACCENT}; }}
QPushButton:disabled {{ color: #6e6e6e; }}
QTableWidget, QListWidget {{ background: #272727; border: 1px solid #3a3a3a; gridline-color: #3a3a3a; }}
QHeaderView::section {{ background: #2b2b2b; color: #ffffff; border: none; padding: 4px 6px;
    border-right: 1px solid #3a3a3a; border-bottom: 1px solid #3a3a3a; }}
QGroupBox {{ border: 1px solid #5a5a5a; margin-top: 10px; padding-top: 6px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 4px; padding: 0 2px; }}
QTabWidget::pane {{ border: 1px solid #3a3a3a; }}
QTabBar::tab {{ background: #2b2b2b; padding: 5px 12px; border: 1px solid #3a3a3a; }}
QTabBar::tab:selected {{ background: #202020; border-bottom: 2px solid {ACCENT}; }}
"""


def apply_theme(app):
    """Windows-11-style dark theme shared by every screen."""
    app.setStyle(QStyleFactory.create("Fusion"))
    p = QPalette()
    for role, colour in [
        (QPalette.ColorRole.Window, "#202020"), (QPalette.ColorRole.WindowText, "#ffffff"),
        (QPalette.ColorRole.Base, "#2d2d2d"), (QPalette.ColorRole.AlternateBase, "#2b2b2b"),
        (QPalette.ColorRole.Text, "#ffffff"), (QPalette.ColorRole.Button, "#2d2d2d"),
        (QPalette.ColorRole.ButtonText, "#ffffff"), (QPalette.ColorRole.Highlight, ACCENT),
        (QPalette.ColorRole.HighlightedText, "#000000"), (QPalette.ColorRole.ToolTipBase, "#2d2d2d"),
        (QPalette.ColorRole.ToolTipText, "#ffffff"), (QPalette.ColorRole.PlaceholderText, "#9a9a9a"),
        (QPalette.ColorRole.Link, ACCENT),
    ]:
        p.setColor(role, QColor(colour))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6e6e6e"))
    app.setPalette(p)
    app.setFont(QFont("Noto Sans", 9))
    app.setStyleSheet(STYLE)
