"""Click paths through the app, with every screen reading and saving through a real SQL Server.

Run from the repo root: TIMEWISE_TEST_CONN="..." python app/test_app.py   (see testdb.py)
"""
import os
import sys
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from PyQt6.QtCore import QDateTime  # noqa: E402
from PyQt6.QtGui import QAction  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox  # noqa: E402

import items  # noqa: E402
import main  # noqa: E402
from testdb import fresh_db, needs_db  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)
PASSWORD = "TimeWise1!"
MON = date.today() - timedelta(days=date.today().weekday())
NEXT_MON = MON + timedelta(days=7)


def press(dialog, button=QDialogButtonBox.StandardButton.Ok):
    dialog.buttonBox.button(button).click()


def log_in(tw, email, password=PASSWORD):
    tw.screen.emailEdit.setText(email)
    tw.screen.passwordEdit.setText(password)
    press(tw.screen)


def menu_titles(window):
    return [a.text().replace("&", "") for a in window.menuBar().actions()]


def delegation_items(window):
    return [a.text() for a in window.delegationButton.menu().actions()]


def visible_dialog(name):
    """The visible dialog called `name`, or None."""
    found = [w for w in QApplication.allWidgets() if w.objectName() == name and w.isVisible()]
    return found[-1] if found else None


def cell_texts(dashboard):
    table = dashboard.weekTable
    return "\n".join(table.item(r, c).text() for r in range(table.rowCount()) for c in range(table.columnCount())
                     if table.item(r, c))


def find_cell(dashboard, title):
    table = dashboard.weekTable
    return next((r, c) for r in range(table.rowCount()) for c in range(table.columnCount())
                if table.item(r, c) and title in table.item(r, c).text())


class AppTest(unittest.TestCase):
    fresh_each_test = False

    @classmethod
    def setUpClass(cls):
        if not cls.fresh_each_test:
            cls.conn = fresh_db()

    def setUp(self):
        if self.fresh_each_test:
            self.conn = fresh_db()
        self.tw = main.TimeWise(self.conn)
        self.tw.start()

    def tearDown(self):
        self.tw.close_all()


@needs_db
class LogIn(AppTest):
    """Role-based access: each role logs in and sees only its own menus."""

    def test_starts_on_log_in(self):
        self.assertEqual(self.tw.screen.objectName(), "Login")

    def test_general_user_lands_on_their_dashboard(self):
        log_in(self.tw, "ali@example.com")
        self.assertEqual(self.tw.screen.objectName(), "Dashboard")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Ali")
        self.assertNotIn("Admin", menu_titles(self.tw.screen))
        self.assertNotIn("Delegated calendar", delegation_items(self.tw.screen))

    def test_power_user_also_gets_the_delegated_calendar(self):
        log_in(self.tw, " Sara@Example.com ")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Sara")
        self.assertIn("Delegated calendar", delegation_items(self.tw.screen))
        self.assertNotIn("Admin", menu_titles(self.tw.screen))

    def test_admin_gets_the_admin_menu_and_no_delegation(self):
        log_in(self.tw, "admin@timewise.com")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Hina")
        self.assertIn("Admin", menu_titles(self.tw.screen))
        self.assertFalse(self.tw.screen.delegationButton.isVisible())

    def test_a_wrong_password_stays_on_log_in_with_an_error(self):
        log_in(self.tw, "ali@example.com", "wrong password")
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertEqual(self.tw.screen.messageLabel.text(), "That email and password don't match an account.")

    def test_a_general_user_cannot_open_an_admin_screen_even_by_calling_it(self):
        log_in(self.tw, "ali@example.com")
        self.assertIsNone(self.tw.open_role_screen(self.tw.screen, "AdminUsers"))
        self.assertEqual(self.tw.screen.statusBar().currentMessage(), "Your role can't open that screen.")


@needs_db
class Accounts(AppTest):
    def test_sign_up_then_verify_then_log_in_as_a_general_user(self):
        self.tw.screen.linksLabel.linkActivated.emit("register")
        register = self.tw.screen
        register.fullNameEdit.setText("Zara Ali")
        register.emailEdit.setText("zara@example.com")
        register.passwordEdit.setText("zarapass1")
        register.confirmPasswordEdit.setText("zarapass1")
        press(register)
        verify = self.tw.screen
        self.assertEqual(verify.objectName(), "VerifyEmail")
        code = verify.demoLabel.text()[-6:]
        verify.codeEdit.setText(code)
        press(verify)
        self.assertEqual(self.tw.screen.messageLabel.text(), "Your account is ready. Log in with zara@example.com.")
        log_in(self.tw, "zara@example.com", "zarapass1")
        self.assertEqual(self.tw.screen.welcomeLabel.text(), "Welcome back, Zara")

    def test_register_shows_what_to_fix(self):
        self.tw.screen.linksLabel.linkActivated.emit("register")
        register = self.tw.screen
        register.fullNameEdit.setText("Ali Again")
        register.emailEdit.setText("ALI@example.com")
        register.passwordEdit.setText("goodpass1")
        register.confirmPasswordEdit.setText("goodpass1")
        press(register)
        self.assertIs(self.tw.screen, register)
        self.assertEqual(register.messageLabel.text(), "That email already has an account.")

    def test_a_wrong_code_does_not_verify(self):
        self.tw.screen.linksLabel.linkActivated.emit("register")
        register = self.tw.screen
        for edit, text in [(register.fullNameEdit, "Rida Khan"), (register.emailEdit, "rida@example.com"),
                           (register.passwordEdit, "ridapass1"), (register.confirmPasswordEdit, "ridapass1")]:
            edit.setText(text)
        press(register)
        verify = self.tw.screen
        verify.codeEdit.setText("12345x")
        press(verify)
        self.assertIs(self.tw.screen, verify)
        self.assertIn("code is wrong", verify.messageLabel.text())

    def test_forgot_password_then_log_in_with_the_new_one(self):
        self.tw.screen.linksLabel.linkActivated.emit("reset")
        reset = self.tw.screen
        reset.emailEdit.setText("usman@example.com")
        reset.sendCodeButton.click()
        reset.resetCodeEdit.setText(reset.demoLabel.text().split("shown here: ")[1][:6])
        reset.newPasswordEdit.setText("usmanpass9")
        reset.confirmPasswordEdit.setText("usmanpass9")
        press(reset)
        self.assertEqual(self.tw.screen.messageLabel.text(), "Your password is changed. Log in with it now.")
        log_in(self.tw, "usman@example.com", "usmanpass9")
        self.assertEqual(self.tw.screen.objectName(), "Dashboard")

    def test_log_out_closes_every_window_and_returns_to_log_in(self):
        log_in(self.tw, "ali@example.com")
        dashboard = self.tw.screen
        dashboard.habitsButton.click()
        habits = self.tw.screen
        habits.actionLogOut.trigger()
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertFalse(dashboard.isVisible() or habits.isVisible())


@needs_db
class GeneralUser(AppTest):
    fresh_each_test = True

    def setUp(self):
        super().setUp()
        log_in(self.tw, "ali@example.com")
        self.dashboard = self.tw.screen

    def test_the_dashboard_shows_this_weeks_items_from_the_database(self):
        text = cell_texts(self.dashboard)
        for line in ["09:30-10:00 Team sync", "11:00-12:30 CS355 lecture", "✓ 13:00-15:00 DB project report"]:
            self.assertIn(line, text)
        self.assertEqual(self.dashboard.weekTable.horizontalHeaderItem(0).text(), f"Mon {MON.day}")
        self.assertEqual(self.dashboard.notificationsButton.text(), "Notifications (1)")

    def test_tasks_with_no_booked_time_are_listed_in_their_own_menu(self):
        menu = self.dashboard.unbookedMenu
        self.assertEqual(menu.title(), "&Unscheduled tasks (3)")
        self.assertEqual([a.text() for a in menu.actions()],
                         ["Submit expense claim (Missed)", "Read chapter 7 (Unscheduled)",
                          "Renew gym membership (Unscheduled)"])
        menu.actions()[1].trigger()
        self.assertEqual(visible_dialog("TaskDetails").taskTitleLabel.text(), "Read chapter 7")

    def test_next_week_and_today_move_the_calendar(self):
        self.dashboard.nextWeekButton.click()
        self.assertNotIn("Team sync", cell_texts(self.dashboard))
        self.assertIn("CS355 lecture", cell_texts(self.dashboard))
        self.dashboard.todayButton.click()
        self.assertIn("Team sync", cell_texts(self.dashboard))

    def test_add_event_saves_it_and_shows_it_on_the_calendar(self):
        self.dashboard.addEventButton.click()
        dlg = visible_dialog("AddEditEvent")
        dlg.titleEdit.setText("Office hours")
        dlg.dateEdit.setDate(MON + timedelta(days=4))
        dlg.startTimeEdit.setTime(time(13))
        dlg.endTimeEdit.setTime(time(14))
        dlg.categoryCombo.setCurrentText("Study")
        press(dlg, QDialogButtonBox.StandardButton.Save)
        self.assertFalse(dlg.isVisible())
        self.assertIn("13:00-14:00 Office hours", cell_texts(self.dashboard))

    def test_the_event_form_warns_about_a_clash_and_refuses_bad_times(self):
        self.dashboard.addEventButton.click()
        dlg = visible_dialog("AddEditEvent")
        dlg.titleEdit.setText("Overlap")
        dlg.dateEdit.setDate(MON)
        dlg.startTimeEdit.setTime(time(9, 45))
        dlg.endTimeEdit.setTime(time(10, 30))
        self.assertIn("overlaps 'Team sync'", dlg.clashLabel.text())
        dlg.endTimeEdit.setTime(time(9))
        press(dlg, QDialogButtonBox.StandardButton.Save)
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.messageLabel.text(), "An event must end after it starts.")

    def test_double_clicking_an_event_opens_it_for_editing(self):
        self.dashboard.weekTable.cellDoubleClicked.emit(*find_cell(self.dashboard, "Team sync"))
        dlg = visible_dialog("AddEditEvent")
        self.assertEqual(dlg.titleEdit.text(), "Team sync")
        dlg.titleEdit.setText("Team sync (moved)")
        press(dlg, QDialogButtonBox.StandardButton.Save)
        self.assertIn("Team sync (moved)", cell_texts(self.dashboard))

    def test_auto_schedule_then_confirm_commits_the_task(self):
        self.dashboard.addTaskButton.click()
        task = visible_dialog("AddTask")
        task.titleEdit.setText("Prepare viva")
        task.deadlineEdit.setDateTime(QDateTime(datetime.combine(NEXT_MON + timedelta(days=4), time(17))))
        task.hoursSpin.setValue(2)
        task.autoScheduleButton.click()
        result = visible_dialog("SchedulingResult")
        self.assertIsNone(visible_dialog("AddTask"))
        self.assertGreaterEqual(result.blocksTable.rowCount(), 1)
        first = result.blocks[0][0]
        result.confirmButton.click()
        self.assertFalse(result.isVisible())
        self.assertIn("Scheduled 'Prepare viva'", self.dashboard.statusBar().currentMessage())
        self.tw.go_to_week(first.date() - timedelta(days=first.weekday()))
        self.assertIn(f"{first:%H:%M}", cell_texts(self.dashboard))
        self.assertIn("Prepare viva", cell_texts(self.dashboard))

    def test_picking_a_clashing_time_rolls_back_and_saves_nothing(self):
        self.dashboard.addTaskButton.click()
        task = visible_dialog("AddTask")
        task.titleEdit.setText("Clash on purpose")
        task.deadlineEdit.setDateTime(QDateTime(datetime.combine(NEXT_MON + timedelta(days=4), time(17))))
        task.autoScheduleButton.click()
        result = visible_dialog("SchedulingResult")
        lecture = datetime.combine(NEXT_MON, time(11, 30))  # during next Monday's CS355 lecture
        with patch.object(self.tw, "pick_time", return_value=lecture):
            result.pickTimeButton.click()
        result.confirmButton.click()
        self.assertTrue(result.isVisible())
        self.assertIn("overlaps 'CS355 lecture'", result.conflictLabel.text())
        self.assertIn("rolled back and nothing was saved", result.conflictLabel.text())
        self.assertFalse([b for b in items.week(self.conn, 2, NEXT_MON) if b.title == "Clash on purpose"])

    def test_no_room_can_keep_the_task_unscheduled(self):
        self.dashboard.actionNewTask.trigger()
        task = visible_dialog("AddTask")
        task.titleEdit.setText("Impossible")
        task.deadlineEdit.setDateTime(QDateTime(datetime.now() + timedelta(minutes=40)))
        task.hoursSpin.setValue(5)
        task.autoScheduleButton.click()
        no_room = visible_dialog("SchedulingNoRoom")
        no_room.changeDeadlineRadio.setChecked(True)
        press(no_room)
        self.assertIs(visible_dialog("AddTask"), task)  # the same form, so what the user typed is kept
        task.autoScheduleButton.click()
        no_room = visible_dialog("SchedulingNoRoom")
        no_room.keepRadio.setChecked(True)
        press(no_room)
        self.assertEqual(self.dashboard.statusBar().currentMessage(), "Saved 'Impossible' as Unscheduled.")

    def test_task_details_mark_done_split_and_delete(self):
        self.dashboard.weekTable.cellDoubleClicked.emit(*find_cell(self.dashboard, "Finish quarterly report"))
        details = visible_dialog("TaskDetails")
        self.assertEqual((details.taskTitleLabel.text(), details.valueLabel.text()),
                         ("Finish quarterly report", "Scheduled"))
        details.blocksTable.setCurrentCell(1, 0)
        details.splitBlockButton.click()
        self.assertEqual(details.blocksTable.rowCount(), 3)
        details.markTaskDoneButton.click()
        self.assertEqual(details.valueLabel.text(), "Completed")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            details.deleteButton.click()
        self.assertNotIn("Finish quarterly report", cell_texts(self.dashboard))

    def test_settings_save_to_the_database_and_refuse_bad_input(self):
        self.dashboard.settingsButton.click()
        settings = visible_dialog("PersonalSettings")
        self.assertEqual((settings.workStartEdit.text(), settings.bufferEdit.text()), ("08:00", "15"))
        settings.workStartEdit.setText("7 PM")
        press(settings, QDialogButtonBox.StandardButton.Save)
        self.assertTrue(settings.isVisible())
        self.assertEqual(settings.messageLabel.text(), "Work start must be before work end.")
        settings.workStartEdit.setText("7:30 AM")
        press(settings, QDialogButtonBox.StandardButton.Save)
        self.assertFalse(settings.isVisible())
        self.dashboard.settingsButton.click()
        self.assertEqual(visible_dialog("PersonalSettings").workStartEdit.text(), "07:30")


def menu_action(menu, text):
    return next(a for a in menu.actions() if a.text().replace("&", "") == text)


def admin_menu(window):
    return next(a.menu() for a in window.menuBar().actions() if a.text().replace("&", "") == "Admin")


def open_delegation(dashboard, text):
    menu_action(dashboard.delegationButton.menu(), text).trigger()


@needs_db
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

    def test_log_out_from_an_admin_screen_closes_everything(self):
        log_in(self.tw, "admin@timewise.com")
        dashboard = self.tw.screen
        menu_action(admin_menu(dashboard), "Manage users").trigger()
        users = self.tw.role_screens.windows["AdminUsers"]
        users.actionLogOut.trigger()
        self.assertEqual(self.tw.screen.objectName(), "Login")
        self.assertFalse(users.isVisible() or dashboard.isVisible())
        self.assertIsNone(self.tw.role_screens)

    def test_delegated_calendar_add_event_opens_the_event_form(self):
        log_in(self.tw, "sara@example.com")
        open_delegation(self.tw.screen, "Delegated calendar")
        calendar = self.tw.role_screens.windows["DelegatedCalendarView"]
        self.assertTrue(calendar.addEventButton.isEnabled())  # Sara has approved Edit access to Ahmed's calendar
        calendar.addEventButton.click()
        self.assertIsNotNone(visible_dialog("AddEditEvent"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
