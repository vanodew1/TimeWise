"""Renders the TimeWise Qt Designer screens (ui/*.ui) to PNG for the report, or opens one live.

The screens are plain Designer files: open any of them with `designer ui/Login.ui`.
This script only adds the shared dark theme and, for the PNGs, a window title bar
(the offscreen renderer draws no window frame of its own).

  QT_QPA_PLATFORM=offscreen ../.venv/bin/python render_screens.py   # all screens -> png/
  ../.venv/bin/python render_screens.py --show Dashboard            # open one window
"""
import os
import sys
from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPen
from PyQt6.QtWidgets import QApplication, QLineEdit, QStyleFactory

HERE = Path(__file__).parent

# name -> "main" (QMainWindow with a menu bar) or "dialog" (QDialog ending in a button box)
SCREENS = {
    "Login": "dialog", "Register": "dialog", "VerifyEmail": "dialog", "ForgotPassword": "dialog",
    "PersonalSettings": "dialog",
    "Dashboard": "main", "AddEditEvent": "dialog", "AddTask": "dialog", "SchedulingResult": "dialog",
    "SchedulingNoRoom": "dialog", "TaskDetails": "dialog",
    "Habits": "main", "CreateHabit": "dialog", "HabitProgress": "dialog",
    "DelegateAccess": "main", "ManageRequests": "main", "MyDelegates": "main",
    "DelegatedCalendarView": "main", "DelegatedScheduling": "dialog", "Notifications": "main",
    "AdminUsers": "main", "AdminCreateAdmin": "dialog", "AdminWorkingHours": "dialog",
    "AdminCategories": "main",
}

TITLE_H, BORDER, SCREEN_DPI = 32, 1, 110
TITLE_BG, BORDER_C, ACCENT = "#202020", "#3c3c3c", "#4cc2ff"
ICONS = (HERE / "icons").as_posix()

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


def load(name):
    return uic.loadUi(str(HERE / "ui" / f"{name}.ui"))


def render(window, kind):
    """Grab the window and wrap it in a dark title bar like a Windows 11 screenshot."""
    window.show()
    first = window.findChild(QLineEdit)
    if first is not None:
        first.setFocus()
    QApplication.processEvents()
    inner = window.grab().toImage()

    img = QImage(inner.width() + 2 * BORDER, inner.height() + TITLE_H + BORDER, QImage.Format.Format_RGB32)
    img.fill(QColor(BORDER_C))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.fillRect(BORDER, BORDER, img.width() - 2 * BORDER, TITLE_H - BORDER, QColor(TITLE_BG))
    p.drawImage(BORDER, TITLE_H, inner)

    # app icon: a small calendar
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e8e8e8"))
    p.drawRoundedRect(QRectF(11, 9, 16, 15), 2, 2)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(11, 9, 16, 5), 2, 2)

    p.setPen(QColor("#ffffff"))
    p.setFont(QFont("Noto Sans", 9))
    p.drawText(QRectF(36, 0, img.width() - 180, TITLE_H), Qt.AlignmentFlag.AlignVCenter, window.windowTitle())

    # caption buttons: close only for dialogs, minimise/maximise/close for main windows
    p.setPen(QPen(QColor("#ffffff"), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = img.width() - 23, TITLE_H // 2
    p.drawLine(cx - 5, cy - 5, cx + 5, cy + 5)
    p.drawLine(cx - 5, cy + 5, cx + 5, cy - 5)
    if kind == "main":
        p.drawRect(cx - 46 - 5, cy - 5, 10, 10)
        p.drawLine(cx - 92 - 5, cy, cx - 92 + 5, cy)
    p.end()
    window.hide()
    dpm = round(SCREEN_DPI / 0.0254)  # so LaTeX shows the PNG at a screenshot-like size
    img.setDotsPerMeterX(dpm)
    img.setDotsPerMeterY(dpm)
    return img


def main(argv):
    app = QApplication(argv)
    apply_theme(app)
    if len(argv) > 2 and argv[1] == "--show":
        w = load(argv[2])
        w.show()
        return app.exec()
    names = argv[1:] or list(SCREENS)
    (HERE / "png").mkdir(exist_ok=True)
    for name in names:
        render(load(name), SCREENS[name]).save(str(HERE / "png" / f"{name}.png"))
    print(f"rendered {len(names)} screens")
    return 0


if __name__ == "__main__":
    os.chdir(HERE)
    sys.exit(main(sys.argv))
