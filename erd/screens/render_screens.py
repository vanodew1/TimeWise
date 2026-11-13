"""Renders the TimeWise Qt Designer screens (app/ui/*.ui) to PNG for the report, or opens one live.

The screens are plain Designer files: open any of them with `designer app/ui/Login.ui`.
This script only adds the app's dark theme and, for the PNGs, a window title bar
(the offscreen renderer draws no window frame of its own).

  QT_QPA_PLATFORM=offscreen ../.venv/bin/python render_screens.py   # all screens -> png/
  ../.venv/bin/python render_screens.py --show Dashboard            # open one window
"""
import os
import sys
from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QLineEdit

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent.parent / "app"))
from theme import ACCENT, UI_DIR, apply_theme  # noqa: E402  (the app's own theme, so screenshots match it)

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
TITLE_BG, BORDER_C = "#202020", "#3c3c3c"
def load(name):
    return uic.loadUi(str(UI_DIR / f"{name}.ui"))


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
