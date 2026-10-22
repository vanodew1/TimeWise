"""Checks every TimeWise screen: the Qt Designer file loads, has the right window type, and renders.

Run: QT_QPA_PLATFORM=offscreen ../.venv/bin/python test_screens.py
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6 import uic
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMainWindow, QMenuBar

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import render_screens as rs  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)
rs.apply_theme(APP)


class ScreenFiles(unittest.TestCase):
    def test_every_screen_has_a_ui_file(self):
        missing = [n for n in rs.SCREENS if not (HERE / "ui" / f"{n}.ui").exists()]
        self.assertEqual(missing, [])

    def test_no_stray_ui_files(self):
        extra = sorted(p.stem for p in (HERE / "ui").glob("*.ui") if p.stem not in rs.SCREENS)
        self.assertEqual(extra, [])

    def test_window_types(self):
        for name, kind in rs.SCREENS.items():
            with self.subTest(name):
                w = uic.loadUi(str(HERE / "ui" / f"{name}.ui"))
                if kind == "main":
                    self.assertIsInstance(w, QMainWindow)
                    self.assertIsInstance(w.menuBar(), QMenuBar)
                    self.assertTrue(w.menuBar().actions(), "main windows need a menu bar")
                else:
                    self.assertIsInstance(w, QDialog)
                    self.assertTrue(w.findChildren(QDialogButtonBox), "dialogs end with a button box")
                title = w.windowTitle()
                self.assertTrue(title, "every window needs a title")
                self.assertNotRegex(title, "[\u2014\u2013]", "no dashes in window titles")
                self.assertIsNotNone(w.layout(), "use layouts, not fixed positions")

    def test_ui_files_carry_no_stylesheet(self):
        # The dark theme comes from render_screens.apply_theme, so every screen looks the same.
        for name in rs.SCREENS:
            with self.subTest(name):
                self.assertNotIn('name="styleSheet"', (HERE / "ui" / f"{name}.ui").read_text())


class Rendering(unittest.TestCase):
    def test_frame_adds_title_bar_around_window(self):
        w = uic.loadUi(str(HERE / "ui" / "Login.ui"))
        img = rs.render(w, "dialog")
        inner = w.grab().toImage()
        self.assertEqual(img.width(), inner.width() + 2 * rs.BORDER)
        self.assertEqual(img.height(), inner.height() + rs.TITLE_H + rs.BORDER)
        self.assertEqual(img.pixelColor(img.width() // 2, rs.TITLE_H // 2).name(), rs.TITLE_BG)


if __name__ == "__main__":
    unittest.main(verbosity=1)
