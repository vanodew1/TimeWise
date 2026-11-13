"""Checks the Interim Demo app: the demo rules and every click path through the screens.

Run from the repo root: QT_QPA_PLATFORM=offscreen python app/test_app.py
"""
import os
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))
import demo  # noqa: E402


class AutoScheduleRule(unittest.TestCase):
    deadline = datetime(2026, 10, 20, 18, 0)  # Tue 20 Oct, 6 PM: 33 hours after the demo's "now"

    def test_a_task_that_fits_before_its_deadline(self):
        self.assertTrue(demo.fits_before_deadline(timedelta(hours=4), demo.NOW, self.deadline))

    def test_a_task_exactly_as_long_as_the_time_left_still_fits(self):
        self.assertTrue(demo.fits_before_deadline(timedelta(hours=33), demo.NOW, self.deadline))

    def test_a_task_longer_than_the_time_left_has_no_room(self):
        self.assertFalse(demo.fits_before_deadline(timedelta(hours=33, minutes=1), demo.NOW, self.deadline))


from PyQt6.QtCore import QDate, QDateTime, QTime  # noqa: E402
from PyQt6.QtGui import QAction  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

import main  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)


def press(dialog, button=QDialogButtonBox.StandardButton.Ok):
    dialog.buttonBox.button(button).click()


def log_in(tw, email):
    tw.screen.emailEdit.setText(email)
    tw.screen.passwordEdit.setText("any password")
    press(tw.screen)


def menu_titles(window):
    return [a.text().replace("&", "") for a in window.menuBar().actions()]


def delegation_items(window):
    return [a.text() for a in window.delegationButton.menu().actions()]


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tw = main.TimeWise()
        self.tw.start()

    def tearDown(self):
        self.tw.close_all()


class LogIn(AppTest):
    def test_starts_on_log_in(self):
        self.assertEqual(self.tw.screen.objectName(), "Login")

    def test_general_user_lands_on_their_dashboard(self):
        log_in(self.tw, "ali@example.com")
        self.assertEqual(self.tw.screen.objectName(), "Dashboard")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Ali")
        self.assertNotIn("Admin", menu_titles(self.tw.screen))
        self.assertNotIn("Delegated calendar", delegation_items(self.tw.screen))

    def test_email_is_matched_whatever_its_case_and_spacing(self):
        log_in(self.tw, "  Ali@Example.com ")
        self.assertEqual(self.tw.screen.objectName(), "Dashboard")

    def test_power_user_also_gets_the_delegated_calendar(self):
        log_in(self.tw, "sara@example.com")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Sara")
        self.assertIn("Delegated calendar", delegation_items(self.tw.screen))
        self.assertNotIn("Admin", menu_titles(self.tw.screen))

    def test_admin_gets_the_admin_menu(self):
        log_in(self.tw, "admin@timewise.com")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Hina")
        self.assertIn("Admin", menu_titles(self.tw.screen))

    def test_unknown_email_stays_on_log_in_with_an_error(self):
        log_in(self.tw, "nobody@example.com")
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertTrue(self.tw.screen.isVisible())
        self.assertEqual(self.tw.screen.messageLabel.text(), "No account uses that email.")


def visible_dialog(name):
    """The visible dialog called `name`, or None."""
    found = [w for w in QApplication.allWidgets() if w.objectName() == name and w.isVisible()]
    return found[-1] if found else None


class Accounts(AppTest):
    def test_sign_up_then_verify_then_log_in_as_a_general_user(self):
        self.tw.screen.linksLabel.linkActivated.emit("register")
        self.assertEqual(self.tw.screen.objectName(), "Register")
        self.tw.screen.fullNameEdit.setText("Zara Ali")
        self.tw.screen.emailEdit.setText("zara@example.com")
        press(self.tw.screen)
        self.assertEqual(self.tw.screen.objectName(), "VerifyEmail")
        press(self.tw.screen)
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertEqual(self.tw.screen.messageLabel.text(), "Your account is ready. Log in with zara@example.com.")
        log_in(self.tw, "zara@example.com")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Zara")
        self.assertNotIn("Admin", menu_titles(self.tw.screen))
        self.assertNotIn("Delegated calendar", delegation_items(self.tw.screen))

    def test_register_needs_a_name_and_an_unused_email(self):
        self.tw.screen.linksLabel.linkActivated.emit("register")
        register = self.tw.screen
        register.fullNameEdit.setText("  ")
        press(register)
        self.assertIs(self.tw.screen, register)
        self.assertEqual(register.messageLabel.text(), "Enter your full name and email.")
        register.fullNameEdit.setText("Ali Again")
        register.emailEdit.setText("ALI@example.com")
        press(register)
        self.assertIs(self.tw.screen, register)
        self.assertEqual(register.messageLabel.text(), "That email already has an account.")

    def test_register_links_back_to_log_in(self):
        self.tw.screen.linksLabel.linkActivated.emit("register")
        self.tw.screen.loginLinkLabel.linkActivated.emit("login")
        self.assertEqual(self.tw.screen.objectName(), "Login")

    def test_forgot_password_returns_to_log_in(self):
        self.tw.screen.linksLabel.linkActivated.emit("reset")
        self.assertEqual(self.tw.screen.objectName(), "ForgotPassword")
        press(self.tw.screen)
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertEqual(self.tw.screen.messageLabel.text(), "Your password is changed. Log in with it now.")

    def test_log_out_closes_every_window_and_returns_to_log_in(self):
        log_in(self.tw, "ali@example.com")
        dashboard = self.tw.screen
        dashboard.habitsButton.click()
        habits = self.tw.screen
        self.assertEqual(habits.objectName(), "Habits")
        habits.actionLogOut.trigger()
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertFalse(dashboard.isVisible() or habits.isVisible())


class GeneralUser(AppTest):
    def setUp(self):
        super().setUp()
        log_in(self.tw, "ali@example.com")
        self.dashboard = self.tw.screen

    def test_auto_schedule_shows_the_result_when_the_task_fits(self):
        self.dashboard.addTaskButton.click()
        visible_dialog("AddTask").autoScheduleButton.click()  # 4 h, due Tue 20 Oct 6 PM
        self.assertIsNotNone(visible_dialog("SchedulingResult"))
        self.assertIsNone(visible_dialog("AddTask"))

    def test_auto_schedule_shows_no_room_when_the_task_is_too_long(self):
        self.dashboard.actionNewTask.trigger()
        add_task = visible_dialog("AddTask")
        add_task.deadlineEdit.setDateTime(QDateTime(QDate(2026, 10, 19), QTime(11, 0)))  # 2 h away, task needs 4 h
        add_task.autoScheduleButton.click()
        no_room = visible_dialog("SchedulingNoRoom")
        self.assertIsNotNone(no_room)
        no_room.changeDeadlineRadio.setChecked(True)
        press(no_room)
        self.assertIs(visible_dialog("AddTask"), add_task)  # the same form, so what the user typed is kept

    def test_double_clicking_a_calendar_item_opens_its_screen(self):
        for (row, col), screen in {(1, 1): "TaskDetails", (0, 0): "HabitProgress", (2, 0): "AddEditEvent"}.items():
            with self.subTest(screen):
                self.dashboard.weekTable.cellDoubleClicked.emit(row, col)
                dlg = visible_dialog(screen)
                self.assertIsNotNone(dlg)
                dlg.close()

    def test_buttons_without_a_screen_say_so_in_the_status_bar(self):
        self.dashboard.todayButton.click()
        self.assertEqual(self.dashboard.statusBar().currentMessage(), "Today isn't built yet.")

    def test_the_status_line_shows_in_the_window_that_was_clicked(self):
        self.dashboard.habitsButton.click()
        habits = self.tw.screen
        self.dashboard.todayButton.click()
        self.assertEqual(self.dashboard.statusBar().currentMessage(), "Today isn't built yet.")
        self.assertEqual(habits.statusBar().currentMessage(), "")

    def test_habits_opens_create_habit_and_progress(self):
        self.dashboard.habitsButton.click()
        habits = self.tw.screen
        habits.addButton.click()
        self.assertIsNotNone(visible_dialog("CreateHabit"))
        habits.progressButton.click()
        self.assertIsNotNone(visible_dialog("HabitProgress"))

    def test_settings_saves_and_closes(self):
        self.dashboard.settingsButton.click()
        settings = visible_dialog("PersonalSettings")
        press(settings, QDialogButtonBox.StandardButton.Save)
        self.assertFalse(settings.isVisible())


def menu_action(menu, text):
    return next(a for a in menu.actions() if a.text().replace("&", "") == text)


def admin_menu(window):
    return next(a.menu() for a in window.menuBar().actions() if a.text().replace("&", "") == "Admin")


def open_delegation(dashboard, text):
    menu_action(dashboard.delegationButton.menu(), text).trigger()


class RoleScreens(AppTest):
    """Aiman's delegation and Admin screens, opened from the Dashboard after log in."""

    def test_every_delegation_item_opens_its_screen_beside_the_dashboard(self):
        log_in(self.tw, "sara@example.com")
        dashboard = self.tw.screen
        for text, screen in main.DELEGATION_ITEMS + main.POWER_USER_ITEMS:
            with self.subTest(screen=screen):
                open_delegation(dashboard, text)
                self.assertTrue(self.tw.role_screens.windows[screen].isVisible())
                self.assertTrue(dashboard.isVisible())

    def test_notifications_opens_for_a_general_user(self):
        log_in(self.tw, "ali@example.com")
        self.tw.screen.notificationsButton.click()
        self.assertTrue(self.tw.role_screens.windows["Notifications"].isVisible())

    def test_every_admin_item_opens_its_screen(self):
        log_in(self.tw, "admin@timewise.com")
        dashboard = self.tw.screen
        for text, screen in main.ADMIN_ITEMS:
            with self.subTest(screen=screen):
                menu_action(admin_menu(dashboard), text).trigger()
                window = self.tw.role_screens.windows[screen]
                self.assertTrue(window.isVisible())
                if hasattr(window, "buttonBox"):
                    press(window, QDialogButtonBox.StandardButton.Cancel)
                    self.assertFalse(window.isVisible())

    def test_role_screens_have_no_standalone_launcher_menus(self):
        log_in(self.tw, "admin@timewise.com")
        menu_action(admin_menu(self.tw.screen), "Manage users").trigger()
        users = self.tw.role_screens.windows["AdminUsers"]
        self.assertNotIn("Screens", menu_titles(users))
        self.assertNotIn("Demo home", menu_titles(users))

    def test_close_shuts_the_screen_and_leaves_the_dashboard(self):
        log_in(self.tw, "sara@example.com")
        dashboard = self.tw.screen
        open_delegation(dashboard, "Request access")
        request = self.tw.role_screens.windows["DelegateAccess"]
        request.actionClose.trigger()
        self.assertFalse(request.isVisible())
        self.assertTrue(dashboard.isVisible())

    def test_log_out_from_an_admin_screen_closes_everything(self):
        log_in(self.tw, "admin@timewise.com")
        dashboard = self.tw.screen
        menu_action(admin_menu(dashboard), "Manage users").trigger()
        users = self.tw.role_screens.windows["AdminUsers"]
        users.actionLogOut.trigger()
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertFalse(users.isVisible())
        self.assertFalse(dashboard.isVisible())
        self.assertIsNone(self.tw.role_screens)

    def test_next_user_gets_fresh_role_screens(self):
        log_in(self.tw, "admin@timewise.com")
        menu_action(admin_menu(self.tw.screen), "Manage users").trigger()
        first = self.tw.role_screens
        self.tw.screen.actionLogOut.trigger()
        log_in(self.tw, "sara@example.com")
        self.assertIsNot(self.tw.role_screens, first)
        self.assertEqual(self.tw.role_screens.windows, {})

    def test_delegated_calendar_add_event_opens_the_event_form(self):
        log_in(self.tw, "sara@example.com")
        open_delegation(self.tw.screen, "Delegated calendar")
        calendar = self.tw.role_screens.windows["DelegatedCalendarView"]
        calendar.findChild(QAction, "demoEdit").trigger()
        calendar.addEventButton.click()
        self.assertIsNotNone(visible_dialog("AddEditEvent"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
