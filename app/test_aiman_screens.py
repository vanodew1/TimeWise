"""Run from the repo root: python app/test_aiman_screens.py."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QPushButton
import aiman_demo

APP = QApplication.instance() or QApplication([])


class AimanNavigation(unittest.TestCase):
    def setUp(self):
        self.controller = aiman_demo.AimanScreens(APP)
        self.controller.show_home()

    def tearDown(self):
        for window in self.controller.windows.values():
            window.removeEventFilter(self.controller)
            window.close()
            window.deleteLater()
        self.controller.home.close()
        self.controller.home.deleteLater()
        APP.processEvents()

    def test_all_ten_launcher_buttons_open_their_screen(self):
        for name in {**aiman_demo.POWER_SCREENS, **aiman_demo.ADMIN_SCREENS}:
            with self.subTest(screen=name):
                button = self.controller.home.findChild(QPushButton, 'open' + name)
                self.assertIsNotNone(button)
                button.click()
                window = self.controller.windows[name]
                self.assertTrue(window.isVisible())
                if isinstance(window, QDialog):
                    window.buttonBox.button(QDialogButtonBox.StandardButton.Cancel).click()
                    self.assertFalse(window.isVisible())
                self.controller.show_home()

    def test_admin_menu_and_create_admin_return_to_manage_users(self):
        users = self.controller.open_screen('AdminUsers')
        users.createAdminButton.click()
        create = self.controller.windows['AdminCreateAdmin']
        self.assertTrue(create.isVisible())
        create.buttonBox.button(QDialogButtonBox.StandardButton.Cancel).click()
        self.assertTrue(users.isVisible())
        users.actionCategories.trigger()
        self.assertEqual(self.controller.current_main.objectName(), 'AdminCategories')
        self.controller.current_main.actionUsers.trigger()
        self.assertIs(self.controller.current_main, users)

    def test_view_only_disables_editing_and_edit_opens_scheduling(self):
        calendar = self.controller.open_screen('DelegatedCalendarView')
        self.assertFalse(calendar.scheduleTaskButton.isEnabled())
        self.assertFalse(calendar.addEventButton.isEnabled())
        calendar.findChild(QAction, 'demoEdit').trigger()
        self.assertTrue(calendar.scheduleTaskButton.isEnabled())
        calendar.scheduleTaskButton.click()
        scheduling = self.controller.windows['DelegatedScheduling']
        self.assertTrue(scheduling.isVisible())
        scheduling.buttonBox.button(QDialogButtonBox.StandardButton.Cancel).click()
        self.assertTrue(calendar.isVisible())
        calendar.findChild(QAction, 'demoViewOnly').trigger()
        self.assertFalse(calendar.scheduleTaskButton.isEnabled())

    def test_admin_confirmation_identifies_mockup_and_closes_dialog(self):
        users = self.controller.open_screen('AdminUsers')
        dialog = self.controller.open_screen('AdminCreateAdmin')
        with patch.object(aiman_demo.QMessageBox, 'information') as notice:
            dialog.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.assertIn('No database changes', notice.call_args.args[2])
        self.assertFalse(dialog.isVisible())
        self.assertTrue(users.isVisible())

    def test_closing_main_screen_returns_to_launcher(self):
        window = self.controller.open_screen('Notifications')
        window.close()
        self.assertTrue(self.controller.home.isVisible())
        self.assertIsNone(self.controller.current_main)


if __name__ == '__main__':
    unittest.main()
