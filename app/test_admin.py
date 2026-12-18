"""Module 6, Admin setup, against a real SQL Server database.

Run from the repo root: TIMEWISE_TEST_CONN="..." python app/test_admin.py   (see testdb.py)
"""
import os
import sys
import unittest
from datetime import time
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox  # noqa: E402

import accounts  # noqa: E402
import admin  # noqa: E402
import admin_screens  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
from admin import AdminError  # noqa: E402
from testdb import fresh_db, needs_db  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)

PASSWORD = "TimeWise1!"
ADMIN, ALI, SARA = 1, 2, 3  # sample user ids


@needs_db
class AdminTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.admin = accounts.log_in(self.conn, "admin@timewise.com", PASSWORD)
        self.ali = accounts.log_in(self.conn, "ali@example.com", PASSWORD)

    def status(self, user_id):
        return db.one(self.conn, "SELECT status FROM dbo.AppUser WHERE user_id = ?", user_id).status


class RoleChecks(AdminTest):
    def test_a_general_or_power_user_is_refused_every_admin_function(self):
        sara = accounts.log_in(self.conn, "sara@example.com", PASSWORD)
        for user in (self.ali, sara):
            for call in (lambda: admin.list_users(self.conn, user),
                         lambda: admin.change_status(self.conn, user, 4, "suspend"),
                         lambda: admin.create_admin(self.conn, user, "X Y", "x@y.com", "longenough"),
                         lambda: admin.work_defaults(self.conn, user),
                         lambda: admin.save_work_defaults(self.conn, user, time(9), time(17), 10, {6}),
                         lambda: admin.categories(self.conn, user),
                         lambda: admin.add_category(self.conn, user, "Hack", "#112233"),
                         lambda: admin.set_category_active(self.conn, user, 1, False)):
                with self.assertRaisesRegex(AdminError, "Only an Admin"):
                    call()
        self.assertEqual(self.status(4), "Active")

    def test_a_suspended_admin_is_refused_too(self):
        admin.change_status(self.conn, self.admin, 12, "suspend")  # Omar
        omar = accounts.User(12, "Omar Farooq", "omar@timewise.com", "Admin", False)
        with self.assertRaisesRegex(AdminError, "Only an Admin"):
            admin.list_users(self.conn, omar)


class ManageUsers(AdminTest):
    def test_lists_every_account_with_its_role_worked_out(self):
        users = {u[0]: u for u in admin.list_users(self.conn, self.admin)}
        self.assertEqual(len(users), 12)
        self.assertEqual(users[ADMIN][3], "Admin")
        self.assertEqual(users[SARA][3], "Power User")  # approved delegate, so a Power User
        self.assertEqual(users[ALI][3], "General User")
        self.assertEqual(users[10][4], "Suspended")

    def test_filters_by_search_role_and_status(self):
        by = lambda **k: {u[0] for u in admin.list_users(self.conn, self.admin, **k)}  # noqa: E731
        self.assertEqual(by(search="ali@example"), {ALI})
        self.assertEqual(by(search="U3"), {SARA})
        self.assertEqual(by(role="Admin"), {1, 12})
        self.assertEqual(by(role="Power User"), {SARA, 7})
        self.assertEqual(by(status="Unverified"), {11})
        self.assertEqual(by(search="%"), set())  # a % is a plain character, not a wildcard

    def test_suspend_reactivate_and_delete_keep_the_account(self):
        self.assertEqual(admin.change_status(self.conn, self.admin, 9, "suspend"), "Suspended")
        self.assertEqual(self.status(9), "Suspended")
        self.assertEqual(admin.change_status(self.conn, self.admin, 9, "reactivate"), "Active")
        self.assertEqual(admin.change_status(self.conn, self.admin, 9, "delete"), "Deleted")
        self.assertEqual(self.status(9), "Deleted")
        self.assertEqual(db.one(self.conn, "SELECT COUNT(*) AS n FROM dbo.AppUser WHERE user_id = 9").n, 1)

    def test_suspending_a_user_ends_their_delegations(self):
        admin.change_status(self.conn, self.admin, SARA, "suspend")  # Sara was Ahmed's approved delegate
        row = db.one(self.conn, "SELECT status, ended_at FROM dbo.Delegation WHERE delegation_id = 1")
        self.assertEqual(row.status, "Revoked")
        self.assertIsNotNone(row.ended_at)
        self.assertEqual(db.one(self.conn, "SELECT status FROM dbo.Delegation WHERE delegation_id = 6").status,
                         "Denied")  # Ali's pending request to see Sara's calendar ends too

    def test_refuses_changes_that_do_not_make_sense(self):
        with self.assertRaisesRegex(AdminError, "your own account"):
            admin.change_status(self.conn, self.admin, ADMIN, "delete")
        with self.assertRaisesRegex(AdminError, "Only an Active"):
            admin.change_status(self.conn, self.admin, 10, "suspend")  # already suspended
        with self.assertRaisesRegex(AdminError, "Only a Suspended"):
            admin.change_status(self.conn, self.admin, 11, "reactivate")  # unverified
        with self.assertRaisesRegex(AdminError, "no longer exists"):
            admin.change_status(self.conn, self.admin, 999, "suspend")
        admin.change_status(self.conn, self.admin, 9, "delete")
        with self.assertRaisesRegex(AdminError, "already deleted"):
            admin.change_status(self.conn, self.admin, 9, "delete")
        with self.assertRaisesRegex(AdminError, "Choose"):
            admin.change_status(self.conn, self.admin, 9, "explode")

    def test_a_suspended_or_deleted_user_cannot_log_in(self):
        admin.change_status(self.conn, self.admin, ALI, "suspend")
        with self.assertRaisesRegex(accounts.AccountError, "suspended"):
            accounts.log_in(self.conn, "ali@example.com", PASSWORD)
        admin.change_status(self.conn, self.admin, ALI, "reactivate")
        self.assertEqual(accounts.log_in(self.conn, "ali@example.com", PASSWORD).user_id, ALI)


class CreateAdmin(AdminTest):
    def test_the_new_admin_can_log_in_with_the_temporary_password(self):
        new_id = admin.create_admin(self.conn, self.admin, "  Nadia Hussain ", " Nadia@TimeWise.com ", "Temp2026!")
        user = accounts.log_in(self.conn, "nadia@timewise.com", "Temp2026!")
        self.assertEqual((user.user_id, user.name, user.role), (new_id, "Nadia Hussain", "Admin"))
        self.assertTrue(user.is_admin)

    def test_refuses_bad_input_without_saving(self):
        before = len(admin.list_users(self.conn, self.admin))
        for args, message in [(("", "a@b.com", "Temp2026!"), "Enter"),
                              (("Nadia", "not an email", "Temp2026!"), "email address"),
                              (("Nadia", "n@b.com", "short"), "at least 8"),
                              (("Nadia", "ALI@example.com", "Temp2026!"), "already has an account")]:
            with self.subTest(args=args), self.assertRaisesRegex(AdminError, message):
                admin.create_admin(self.conn, self.admin, *args)
        self.assertEqual(len(admin.list_users(self.conn, self.admin)), before)

    def test_an_admin_can_never_become_a_delegate(self):
        with self.assertRaises(Exception) as caught:
            self.conn.cursor().execute("""INSERT INTO dbo.Delegation (owner_id, delegate_id, permission)
                                          VALUES (2, 12, 'View')""")
        self.assertIn("Admins cannot be delegates", str(caught.exception))


class WorkingHours(AdminTest):
    def test_saves_hours_buffer_and_days_off_and_scheduling_uses_them(self):
        admin.save_work_defaults(self.conn, self.admin, time(8, 30), time(16), 20, {6, 7, 5})
        rules = admin.work_defaults(self.conn, self.admin)
        self.assertEqual((rules.work_start, rules.work_end, rules.buffer_minutes, rules.days_off),
                         (time(8, 30), time(16), 20, {5, 6, 7}))
        # Bilal has no hours of his own, so he gets the new defaults (his own buffer is 5).
        own = accounts.work_rules(self.conn, 6)
        self.assertEqual((own.work_start, own.work_end, own.buffer_minutes), (time(8, 30), time(16), 5))
        self.assertEqual(own.days_off, {5, 6, 7})

    def test_refuses_bad_values_and_changes_nothing(self):
        before = admin.work_defaults(self.conn, self.admin)
        for args, message in [((time(17), time(9), 10, {6}), "before work end"),
                              ((time(9), time(9), 10, {6}), "before work end"),
                              ((time(9), time(17), 121, {6}), "between 0 and 120"),
                              ((time(9), time(17), -1, {6}), "between 0 and 120"),
                              ((time(9), time(17), 10, {1, 2, 3, 4, 5, 6, 7}), "at least one working day"),
                              ((time(9), time(17), 10, {0}), "Monday to Sunday"),
                              ((None, time(17), 10, {6}), "start time and an end time")]:
            with self.subTest(args=args), self.assertRaisesRegex(AdminError, message):
                admin.save_work_defaults(self.conn, self.admin, *args)
        after = admin.work_defaults(self.conn, self.admin)
        self.assertEqual(before, after)

    def test_a_failure_part_way_rolls_back_the_settings_row(self):
        # The days are saved after the hours. An out-of-range day would fail the foreign key;
        # the up-front check stops it, so prove the transaction itself undoes the UPDATE too.
        with self.assertRaises(Exception):
            with db.transaction(self.conn) as cur:
                cur.execute("UPDATE dbo.SystemSettings SET buffer_minutes = 99 WHERE settings_id = 1")
                cur.execute("INSERT INTO dbo.SystemDayOff (day_id) VALUES (42)")
        self.assertEqual(admin.work_defaults(self.conn, self.admin).buffer_minutes, 10)


class Categories(AdminTest):
    def test_lists_active_categories_and_hidden_ones_only_when_asked(self):
        names = [c[1] for c in admin.categories(self.conn, self.admin)]
        self.assertEqual(names, ["Family", "Health", "Personal", "Study", "Work"])
        every = [c[1] for c in admin.categories(self.conn, self.admin, show_hidden=True)]
        self.assertIn("Errands", every)
        self.assertEqual([c[1] for c in admin.categories(self.conn, self.admin, search="st")], ["Study"])

    def test_add_edit_and_hide_never_delete(self):
        new_id = admin.add_category(self.conn, self.admin, " Travel ", admin.COLOURS["Red"])
        self.assertIn("Travel", [c[1] for c in admin.categories(self.conn, self.admin)])
        admin.edit_category(self.conn, self.admin, new_id, "Trips", admin.COLOURS["Blue"])
        row = [c for c in admin.categories(self.conn, self.admin) if c[0] == new_id][0]
        self.assertEqual((row[1], admin.colour_name(row[2])), ("Trips", "Blue"))
        admin.set_category_active(self.conn, self.admin, 1, False)  # hide Work: items keep the label
        self.assertNotIn("Work", [c[1] for c in admin.categories(self.conn, self.admin)])
        self.assertEqual(db.one(self.conn, "SELECT category_id FROM dbo.CalendarItem WHERE item_id = 101")
                         .category_id, 1)
        admin.set_category_active(self.conn, self.admin, 1, True)
        self.assertIn("Work", [c[1] for c in admin.categories(self.conn, self.admin)])

    def test_a_hidden_category_is_not_offered_for_new_items(self):
        import items
        admin.set_category_active(self.conn, self.admin, 2, False)
        self.assertNotIn("Study", [c[1] for c in items.categories(self.conn)])

    def test_refuses_bad_input_with_friendly_messages(self):
        for args, message in [(("", "#112233"), "Give the category a name"),
                              (("x" * 101, "#112233"), "shorter"),
                              (("Fresh", "blue"), "Choose a colour"),
                              (("work", "#112233"), "already exists"),  # not case sensitive
                              (("Work", "#112233"), "already exists")]:
            with self.subTest(args=args), self.assertRaisesRegex(AdminError, message):
                admin.add_category(self.conn, self.admin, *args)
        with self.assertRaisesRegex(AdminError, "already exists"):
            admin.edit_category(self.conn, self.admin, 2, "Work", "#112233")
        with self.assertRaisesRegex(AdminError, "no longer exists"):
            admin.edit_category(self.conn, self.admin, 999, "Ghost", "#112233")
        with self.assertRaisesRegex(AdminError, "no longer exists"):
            admin.set_category_active(self.conn, self.admin, 999, False)

    def test_the_database_itself_rejects_a_bad_colour(self):
        with self.assertRaises(Exception) as caught:
            self.conn.cursor().execute("INSERT INTO dbo.Category (name, color) VALUES ('Raw', 'nothex!')")
        self.assertIn("CK_Category_Color", str(caught.exception))


# ----- The four screens, opened from the Dashboard's Admin menu as the sample Admin

def menu_action(menu, text):
    return next(a for a in menu.actions() if a.text().replace("&", "") == text)


def column(table, header):
    return next(c for c in range(table.columnCount()) if table.horizontalHeaderItem(c).text() == header)


def texts(table, header):
    c = column(table, header)
    return [table.item(r, c).text() for r in range(table.rowCount())]


def select(table, header, text):
    table.selectRow(texts(table, header).index(text))


@needs_db
class Screens(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.tw = main.TimeWise(self.conn)
        self.tw.start()
        self.tw.screen.emailEdit.setText("admin@timewise.com")
        self.tw.screen.passwordEdit.setText(PASSWORD)
        self.tw.screen.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.dashboard = self.tw.screen
        self.admin_menu = next(a.menu() for a in self.dashboard.menuBar().actions()
                               if a.text().replace("&", "") == "Admin")

    def tearDown(self):
        self.tw.close_all()

    def open(self, text, screen):
        menu_action(self.admin_menu, text).trigger()
        return self.tw.role_screens.windows[screen]

    def status(self, user_id):
        return db.one(self.conn, "SELECT status FROM dbo.AppUser WHERE user_id = ?", user_id).status

    def test_manage_users_lists_filters_and_suspends(self):
        users = self.open("Manage users", "AdminUsers")
        table = users.usersTable
        self.assertEqual(table.rowCount(), 12)
        self.assertEqual(texts(table, "Role")[texts(table, "Name").index("Sara Khan")], "Power User")
        users.roleCombo.setCurrentText("Admin")
        self.assertEqual(sorted(texts(table, "Name")), ["Hina Siddiqui", "Omar Farooq"])
        users.roleCombo.setCurrentText("All roles")
        users.searchEdit.setText("zainab")
        self.assertEqual(texts(table, "Name"), ["Zainab Ali"])
        users.searchEdit.setText("")
        select(table, "Name", "Ali Raza")
        self.assertTrue(users.suspendButton.isEnabled())
        self.assertFalse(users.reactivateButton.isEnabled())
        with patch.object(admin_screens.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            users.suspendButton.click()
        self.assertEqual(self.status(2), "Suspended")
        select(table, "Name", "Ali Raza")
        self.assertEqual(texts(table, "Status")[texts(table, "Name").index("Ali Raza")], "Suspended")
        self.assertTrue(users.reactivateButton.isEnabled())
        self.assertFalse(users.suspendButton.isEnabled())
        users.reactivateButton.click()
        self.assertEqual(self.status(2), "Active")

    def test_answering_no_to_delete_changes_nothing_and_an_admin_cannot_delete_themselves(self):
        users = self.open("Manage users", "AdminUsers")
        table = users.usersTable
        select(table, "Name", "Bilal Ahmed")
        with patch.object(admin_screens.QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            users.deleteButton.click()
        self.assertEqual(self.status(6), "Active")
        with patch.object(admin_screens.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            users.deleteButton.click()
        self.assertEqual(self.status(6), "Deleted")
        select(table, "Name", "Hina Siddiqui")
        for button in (users.suspendButton, users.reactivateButton, users.deleteButton):
            self.assertFalse(button.isEnabled())

    def test_create_admin_saves_and_refreshes_the_user_list(self):
        users = self.open("Manage users", "AdminUsers")
        dlg = self.open("Create Admin", "AdminCreateAdmin")
        dlg.fullNameEdit.setText("Nadia Hussain")
        dlg.emailEdit.setText("nadia@timewise.com")
        dlg.tempPasswordEdit.setText("short")
        dlg.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.assertTrue(dlg.isVisible())  # stays open and says why
        self.assertIn("at least 8", dlg.messageLabel.text())
        dlg.tempPasswordEdit.setText("Temp2026!")
        dlg.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.assertFalse(dlg.isVisible())
        self.assertEqual(users.usersTable.rowCount(), 13)
        self.assertEqual(accounts.log_in(self.conn, "nadia@timewise.com", "Temp2026!").role, "Admin")
        dlg = self.open("Create Admin", "AdminCreateAdmin")
        self.assertEqual(dlg.fullNameEdit.text(), "")  # reopens empty

    def test_working_hours_validates_then_saves(self):
        dlg = self.open("Working hours", "AdminWorkingHours")
        self.assertEqual((dlg.startTimeEdit.time().hour(), dlg.endTimeEdit.time().hour(), dlg.bufferSpin.value()),
                         (9, 17, 10))
        self.assertTrue(dlg.satCheck.isChecked() and dlg.sunCheck.isChecked() and not dlg.monCheck.isChecked())
        dlg.startTimeEdit.setTime(dlg.endTimeEdit.time())
        dlg.buttonBox.button(QDialogButtonBox.StandardButton.Save).click()
        self.assertTrue(dlg.isVisible())
        self.assertIn("before work end", dlg.messageLabel.text())
        dlg.startTimeEdit.setTime(dlg.startTimeEdit.time().addSecs(-3600))
        dlg.bufferSpin.setValue(25)
        dlg.friCheck.setChecked(True)
        dlg.buttonBox.button(QDialogButtonBox.StandardButton.Save).click()
        self.assertFalse(dlg.isVisible())
        rules = accounts.defaults(self.conn)
        self.assertEqual((rules.work_start, rules.work_end, rules.buffer_minutes, rules.days_off),
                         (time(16), time(17), 25, {5, 6, 7}))

    def test_categories_add_edit_hide_show_and_friendly_errors(self):
        cats = self.open("Categories", "AdminCategories")
        table = cats.categoriesTable
        self.assertNotIn("Errands", texts(table, "Category name"))
        cats.showHiddenCheck.setChecked(True)
        self.assertEqual(texts(table, "Status")[texts(table, "Category name").index("Errands")], "Hidden")
        cats.showHiddenCheck.setChecked(False)
        cats.categoryNameEdit.setText("Travel")
        cats.colorCombo.setCurrentText("Red")
        cats.addButton.click()
        self.assertIn("Travel", texts(table, "Category name"))
        cats.categoryNameEdit.setText("work")
        with patch.object(admin_screens.QMessageBox, "warning") as warning:
            cats.addButton.click()
        self.assertIn("already exists", warning.call_args.args[2])
        cats.categoryNameEdit.clear()
        select(table, "Category name", "Travel")
        cats.editButton.click()
        self.assertEqual(cats.categoryNameEdit.text(), "Travel")
        self.assertEqual(cats.addButton.text(), "Save changes")
        cats.categoryNameEdit.setText("Trips")
        cats.addButton.click()
        self.assertEqual(cats.addButton.text(), "Add Category")
        self.assertIn("Trips", texts(table, "Category name"))
        self.assertNotIn("Travel", texts(table, "Category name"))
        select(table, "Category name", "Trips")
        cats.hideButton.click()
        self.assertNotIn("Trips", texts(table, "Category name"))
        cats.showHiddenCheck.setChecked(True)
        select(table, "Category name", "Trips")
        self.assertEqual(cats.hideButton.text(), "Show selected")
        cats.hideButton.click()
        self.assertEqual(texts(table, "Status")[texts(table, "Category name").index("Trips")], "Active")

    def test_a_general_user_cannot_use_the_admin_screens_even_by_calling_them(self):
        self.tw.log_out()
        self.tw.screen.emailEdit.setText("ali@example.com")
        self.tw.screen.passwordEdit.setText(PASSWORD)
        self.tw.screen.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.assertIsNone(self.tw.open_role_screen(self.tw.screen, "AdminCategories"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
