"""Module 5, Delegation, against a real SQL Server database.

Run from the repo root: TIMEWISE_TEST_CONN="..." python app/test_delegation.py   (see testdb.py)

Sample people: Ali (2) and Sara (3) and Ahmed (4) are General Users, Fatima (5) and Zainab (7) too, Hamza (10) is
suspended. Sara is Ahmed's approved Edit delegate (delegation 1), so she is a Power User. Zainab has View Only
access to Sara (delegation 4). Ali has a Pending View request to Ahmed (2), and Sara a Pending one from Ali (6).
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
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox  # noqa: E402

import accounts  # noqa: E402
import db  # noqa: E402
import delegation  # noqa: E402
import delegation_screens  # noqa: E402
import items  # noqa: E402
import main  # noqa: E402
from delegation import DelegationError  # noqa: E402
from items import ItemError  # noqa: E402
from testdb import fresh_db, needs_db  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)
PASSWORD = "TimeWise1!"
ALI, SARA, AHMED, FATIMA, ZAINAB = 2, 3, 4, 5, 7


def next_week_day():
    return date.today() + timedelta(days=7)


def deadline():
    """Late enough that every test has room, whatever day it runs."""
    return datetime.combine(date.today() + timedelta(days=9), time(17))


@needs_db
class DelegationTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.users = {n: accounts.log_in(self.conn, f"{n}@example.com", PASSWORD)
                      for n in ("ali", "sara", "ahmed", "fatima", "zainab")}
        self.ali, self.sara, self.ahmed = self.users["ali"], self.users["sara"], self.users["ahmed"]

    def count(self, table, where="1 = 1"):
        return db.one(self.conn, f"SELECT COUNT(*) AS n FROM dbo.{table} WHERE {where}").n

    def delegation_status(self, delegation_id):
        return db.one(self.conn, "SELECT status FROM dbo.Delegation WHERE delegation_id = ?", delegation_id).status

    def snapshot(self):
        return tuple(self.count(t) for t in ("CalendarItem", "Task", "TimeBlock", "Notification"))


class RequestAccess(DelegationTest):
    def test_a_request_is_saved_as_pending_and_the_owner_is_notified(self):
        new_id = delegation.request_access(self.conn, self.ali, " Fatima@Example.com ", "Edit", "  Can I help?  ")
        row = db.one(self.conn, "SELECT owner_id, delegate_id, permission, status, message FROM dbo.Delegation "
                                "WHERE delegation_id = ?", new_id)
        self.assertEqual((row.owner_id, row.delegate_id, row.permission, row.status, row.message),
                         (FATIMA, ALI, "Edit", "Pending", "Can I help?"))
        note = db.one(self.conn, "SELECT recipient_id, type, delegation_id FROM dbo.Notification "
                                 "WHERE delegation_id = ?", new_id)
        self.assertEqual((note.recipient_id, note.type), (FATIMA, "RequestReceived"))
        self.assertEqual(delegation.my_requests(self.conn, self.ali)[0][1:4], ("Fatima Noor", "Edit", "Pending"))
        self.assertEqual(delegation.incoming_requests(self.conn, self.users["fatima"])[0][1:3], ("Ali Raza", "Edit"))

    def test_refuses_what_makes_no_sense_and_saves_nothing(self):
        before = self.snapshot(), self.count("Delegation")
        for who, email, perm, message in [
                (self.ali, "ali@example.com", "Edit", "your own calendar"),
                (self.ali, "nobody@example.com", "Edit", "No active account"),
                (self.ali, "hamza@example.com", "Edit", "No active account"),        # suspended
                (self.ali, "maryam@example.com", "Edit", "No active account"),       # unverified
                (self.ali, "", "Edit", "Enter the owner's email"),
                (self.ali, "fatima@example.com", "Owner", "Choose View Only or Edit"),
                (self.ali, "ahmed@example.com", "View Only", "pending request"),     # delegation 2 is pending
                (self.sara, "ahmed@example.com", "Edit", "already have access"),     # delegation 1 is approved
                (self.users["zainab"], "sara@example.com", "Edit", "already have access")
                ]:
            with self.subTest(email=email, perm=perm), self.assertRaisesRegex(DelegationError, message):
                delegation.request_access(self.conn, who, email, perm)
        with self.assertRaisesRegex(DelegationError, "under 1000"):
            delegation.request_access(self.conn, self.ali, "fatima@example.com", "Edit", "x" * 1001)
        admin = accounts.log_in(self.conn, "admin@timewise.com", PASSWORD)
        with self.assertRaisesRegex(DelegationError, "Admin can't be a delegate"):
            delegation.request_access(self.conn, admin, "ali@example.com", "View Only")
        self.assertEqual((self.snapshot(), self.count("Delegation")), before)

    def test_a_denied_or_revoked_request_can_be_asked_again(self):
        delegation.request_access(self.conn, self.users["fatima"], "ali@example.com", "View Only")  # delegation 3 was denied
        self.assertEqual(delegation.my_requests(self.conn, self.users["fatima"])[0][3], "Pending")

    def test_cancel_only_your_own_pending_request(self):
        delegation.cancel_request(self.conn, self.ali, 2)
        self.assertEqual(self.delegation_status(2), "Revoked")
        with self.assertRaisesRegex(DelegationError, "Only a Pending"):
            delegation.cancel_request(self.conn, self.ali, 2)
        with self.assertRaisesRegex(DelegationError, "isn't one of your requests"):
            delegation.cancel_request(self.conn, self.ali, 1)   # Sara's
        with self.assertRaisesRegex(DelegationError, "Only a Pending"):
            delegation.cancel_request(self.conn, self.sara, 1)  # already approved


class OwnerSide(DelegationTest):
    def test_approving_makes_the_delegate_a_power_user_and_tells_them(self):
        self.assertFalse(accounts.load_user(self.conn, ALI).is_power_user)
        self.assertEqual(delegation.respond(self.conn, self.ahmed, 2, True), "Approved")
        self.assertTrue(accounts.load_user(self.conn, ALI).is_power_user)  # worked out from vw_PowerUser, not stored
        self.assertEqual(db.one(self.conn, "SELECT type FROM dbo.Notification WHERE recipient_id = ? AND "
                                           "delegation_id = 2 AND type = 'RequestApproved'", ALI).type, "RequestApproved")
        self.assertEqual([c[1] for c in delegation.calendars(self.conn, self.ali)], ["Ahmed Raza"])
        self.assertEqual(delegation.incoming_requests(self.conn, self.ahmed), [])

    def test_denying_keeps_them_a_general_user(self):
        self.assertEqual(delegation.respond(self.conn, self.ahmed, 2, False), "Denied")
        self.assertFalse(accounts.load_user(self.conn, ALI).is_power_user)
        self.assertEqual(self.count("Notification", "recipient_id = 2 AND type = 'RequestDenied' AND delegation_id = 2"), 1)

    def test_only_the_owner_can_answer_and_only_once(self):
        with self.assertRaisesRegex(DelegationError, "isn't a request for your calendar"):
            delegation.respond(self.conn, self.sara, 2, True)   # Ahmed's request, not Sara's
        with self.assertRaisesRegex(DelegationError, "isn't a request for your calendar"):
            delegation.respond(self.conn, self.ali, 2, True)    # the requester can't approve themselves
        delegation.respond(self.conn, self.ahmed, 2, True)
        with self.assertRaisesRegex(DelegationError, "already approved"):
            delegation.respond(self.conn, self.ahmed, 2, False)
        self.assertEqual(self.delegation_status(2), "Approved")

    def test_change_permission_takes_effect_at_once(self):
        self.assertTrue(items.can_edit(self.conn, self.sara, AHMED))
        delegation.change_permission(self.conn, self.ahmed, 1, "View Only")
        self.assertFalse(items.can_edit(self.conn, self.sara, AHMED))
        self.assertEqual(delegation.access_level(self.conn, self.sara, AHMED), "View")
        with self.assertRaisesRegex(DelegationError, "already have View Only"):
            delegation.change_permission(self.conn, self.ahmed, 1, "View Only")
        delegation.change_permission(self.conn, self.ahmed, 1, "Edit")
        self.assertTrue(items.can_edit(self.conn, self.sara, AHMED))
        with self.assertRaisesRegex(DelegationError, "isn't someone with access"):
            delegation.change_permission(self.conn, self.sara, 1, "View Only")  # not the owner

    def test_revoking_ends_access_and_the_power_user_status(self):
        self.assertTrue(accounts.load_user(self.conn, SARA).is_power_user)
        delegation.revoke(self.conn, self.ahmed, 1)
        self.assertEqual(self.delegation_status(1), "Revoked")
        self.assertIsNotNone(db.one(self.conn, "SELECT ended_at FROM dbo.Delegation WHERE delegation_id = 1").ended_at)
        self.assertFalse(accounts.load_user(self.conn, SARA).is_power_user)
        self.assertEqual(self.count("Notification", "recipient_id = 3 AND type = 'AccessRevoked'"), 1)
        with self.assertRaisesRegex(ItemError, "permission"):
            items.add_event(self.conn, self.sara, AHMED, "Nope", next_week_day(), time(9), time(10))
        with self.assertRaisesRegex(DelegationError, "already revoked"):
            delegation.revoke(self.conn, self.ahmed, 1)

    def test_my_delegates_lists_only_approved_access(self):
        self.assertEqual([d[1:3] for d in delegation.my_delegates(self.conn, self.ahmed)], [("Sara Khan", "Edit")])
        delegation.respond(self.conn, self.ahmed, 2, True)
        self.assertEqual(sorted(d[1:3] for d in delegation.my_delegates(self.conn, self.ahmed)),
                         [("Ali Raza", "View Only"), ("Sara Khan", "Edit")])


class DelegatedCalendar(DelegationTest):
    def test_a_delegate_sees_the_owners_week_and_others_do_not(self):
        monday = date.today() - timedelta(days=date.today().weekday())
        titles = {b.title for b in delegation.week(self.conn, self.sara, AHMED, monday)}
        self.assertIn("Board meeting", titles)
        with self.assertRaisesRegex(DelegationError, "don't have access"):
            delegation.week(self.conn, self.ali, AHMED, monday)
        zainab = self.users["zainab"]
        self.assertTrue(delegation.week(self.conn, zainab, SARA, monday))  # View Only is enough to look
        self.assertEqual(delegation.access_level(self.conn, zainab, SARA), "View")

    def test_a_view_only_delegate_cannot_plan_or_change_anything(self):
        zainab = self.users["zainab"]
        with self.assertRaisesRegex(DelegationError, "Edit access"):
            delegation.plan(self.conn, zainab, SARA, deadline(), 60)
        before = self.snapshot()
        with self.assertRaisesRegex(ItemError, "permission"):
            items.add_event(self.conn, zainab, SARA, "Nope", next_week_day(), time(9), time(10))
        with self.assertRaisesRegex(ItemError, "permission"):
            items.delete_item(self.conn, zainab, 109)
        self.assertEqual(self.snapshot(), before)


class TransactionScreen(DelegationTest):
    """Delegated scheduling: success commits everything, every failure leaves the database as it was."""

    def plan(self, minutes=90):
        blocks = delegation.plan(self.conn, self.sara, AHMED, deadline(), minutes)
        self.assertTrue(blocks)
        return blocks

    def test_success_commits_the_item_task_blocks_and_notification_together(self):
        blocks = self.plan()
        before = self.snapshot()
        item_id = delegation.schedule_task(self.conn, self.sara, AHMED, " Book venue ", deadline(), 90, "High", blocks)
        item = db.one(self.conn, "SELECT owner_id, created_by, title FROM dbo.CalendarItem WHERE item_id = ?", item_id)
        self.assertEqual((item.owner_id, item.created_by, item.title), (AHMED, SARA, "Book venue"))
        self.assertEqual(self.snapshot(), (before[0] + 1, before[1] + 1, before[2] + len(blocks), before[3] + 1))
        note = db.one(self.conn, "SELECT recipient_id, type, item_id, delegation_id FROM dbo.Notification "
                                 "WHERE item_id = ?", item_id)
        self.assertEqual((note.recipient_id, note.type, note.delegation_id), (AHMED, "ItemAdded", 1))
        text = [n for n in delegation.notifications(self.conn, self.ahmed) if n[5] == item_id][0][3]
        self.assertEqual(text, "Sara Khan added 'Book venue' to your calendar")
        self.assertEqual(items.load_task(self.conn, item_id).created_by, "Sara Khan")  # the report's "who created it"
        # The new time falls inside Ahmed's working hours (system default 09:00-17:00).
        for start, end in blocks:
            self.assertTrue(time(9) <= start.time() and end.time() <= time(17) and start.isoweekday() < 6)

    def test_rolls_back_everything_if_access_ends_before_confirm(self):
        blocks = self.plan()
        before = self.snapshot()
        delegation.revoke(self.conn, self.ahmed, 1)  # Ahmed revokes while Sara's dialog is open
        after_revoke = self.snapshot()
        with self.assertRaisesRegex(ItemError, "Nothing was saved|permission|ended"):
            delegation.schedule_task(self.conn, self.sara, AHMED, "Too late", deadline(), 90, "Low", blocks)
        self.assertEqual(self.snapshot(), after_revoke)
        self.assertEqual(after_revoke[:3], before[:3])
        self.assertEqual(self.count("CalendarItem", "title = 'Too late'"), 0)

    def test_access_lost_inside_the_transaction_still_rolls_back(self):
        """The access is re-checked after the first INSERTs too, so a half-done booking can't survive."""
        blocks = self.plan()
        original = items.lock_delegation

        def lose_access(cur, user, owner_id):
            result = original(cur, user, owner_id)
            cur.execute("UPDATE dbo.Delegation SET status = 'Revoked' WHERE delegation_id = 1")  # same transaction
            raise ItemError("Your Edit access to this calendar has ended. Nothing was saved.")

        before = self.snapshot()
        with patch.object(items, "lock_delegation", lose_access):
            with self.assertRaisesRegex(ItemError, "ended"):
                delegation.schedule_task(self.conn, self.sara, AHMED, "Half done", deadline(), 90, "Low", blocks)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.delegation_status(1), "Approved")  # even the change made inside was undone

    def test_rolls_back_everything_if_someone_takes_the_slot_first(self):
        blocks = self.plan()
        start, end = blocks[0]
        items.add_event(self.conn, self.ahmed, AHMED, "Taken", start.date(), start.time(), end.time())
        before = self.snapshot()
        with self.assertRaisesRegex(ItemError, "overlaps 'Taken'.*rolled back"):
            delegation.schedule_task(self.conn, self.sara, AHMED, "Clashing", deadline(), 90, "Low", blocks)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.count("CalendarItem", "title = 'Clashing'"), 0)

    def test_a_late_block_in_a_split_task_undoes_the_blocks_already_saved(self):
        blocks = self.plan(minutes=60)
        first_end = blocks[0][1]
        bad = [(blocks[0][0], first_end - timedelta(minutes=30)),
               (deadline() + timedelta(hours=1), deadline() + timedelta(hours=1, minutes=30))]  # after the deadline
        before = self.snapshot()
        with self.assertRaises(ItemError):
            delegation.schedule_task(self.conn, self.sara, AHMED, "Half a task", deadline(), 60, "Low", bad)
        self.assertEqual(self.snapshot(), before)

    def test_refuses_bad_input_and_changes_nothing(self):
        blocks = self.plan()
        before = self.snapshot()
        for args, error, message in [(("", 90, "High", blocks), ItemError, "title"),
                                     (("Task", 0, "High", blocks), ItemError, "duration"),
                                     (("Task", 90, "Urgent", blocks), ItemError, "priority"),
                                     (("Task", 90, "High", []), DelegationError, "no free time"),
                                     (("Task", 45, "High", blocks), ItemError, "add up")]:
            with self.subTest(args=args[:3]), self.assertRaisesRegex(error, message):
                delegation.schedule_task(self.conn, self.sara, AHMED, args[0], deadline(), args[1], args[2], args[3])
        with self.assertRaisesRegex(DelegationError, "someone else's calendar"):
            delegation.schedule_task(self.conn, self.sara, SARA, "Own", deadline(), 90, "High", blocks)
        self.assertEqual(self.snapshot(), before)

    def test_every_change_a_delegate_makes_notifies_the_owner_but_the_owners_own_do_not(self):
        base = self.count("Notification", "recipient_id = 4")
        event = items.add_event(self.conn, self.sara, AHMED, "Visit", next_week_day(), time(9), time(10))
        items.update_event(self.conn, self.sara, event, "Visit 2", next_week_day(), time(9), time(10))
        items.mark_done(self.conn, self.sara, event)
        items.delete_item(self.conn, self.sara, event)
        kinds = [r.type for r in db.rows(self.conn, "SELECT type FROM dbo.Notification WHERE recipient_id = 4 "
                                                    "ORDER BY notification_id")][base:]
        self.assertEqual(kinds, ["ItemAdded", "ItemChanged", "ItemChanged", "ItemDeleted"])
        text = delegation.notifications(self.conn, self.ahmed)[0][3]
        self.assertEqual(text, "Sara Khan deleted an item from your calendar")  # the item is gone, so is its name
        items.add_event(self.conn, self.ahmed, AHMED, "My own", next_week_day(), time(9), time(10))
        self.assertEqual(self.count("Notification", "recipient_id = 4"), base + 4)


class Notifications(DelegationTest):
    def test_text_is_made_from_the_type_and_the_rows_it_points_at(self):
        texts = [n[3] for n in delegation.notifications(self.conn, self.ahmed)]
        self.assertIn("Sara Khan added 'Site visit' to your calendar", texts)
        self.assertIn("Sara Khan changed 'Review contracts' on your calendar", texts)
        self.assertIn("Ali Raza asked for View Only access to your calendar", texts)
        self.assertIn("Ahmed Raza approved your request for Edit access",
                      [n[3] for n in delegation.notifications(self.conn, self.sara)])
        self.assertIn("Ali Raza denied your request for Edit access",
                      [n[3] for n in delegation.notifications(self.conn, self.users["fatima"])])
        self.assertIn("TimeWise couldn't fit 'Read chapter 7' before its deadline",
                      [n[3] for n in delegation.notifications(self.conn, self.ali)])

    def test_unread_filter_search_and_mark_read(self):
        everything = delegation.notifications(self.conn, self.ahmed)
        unread = delegation.notifications(self.conn, self.ahmed, unread_only=True)
        self.assertEqual((len(everything), len(unread), delegation.unread_count(self.conn, self.ahmed)), (4, 3, 3))
        self.assertEqual(len(delegation.notifications(self.conn, self.ahmed, search="site visit")), 1)
        delegation.mark_read(self.conn, self.ahmed, unread[0][0])
        self.assertEqual(delegation.unread_count(self.conn, self.ahmed), 2)
        delegation.mark_read(self.conn, self.sara, unread[1][0])  # somebody else's: changes nothing
        self.assertEqual(delegation.unread_count(self.conn, self.ahmed), 2)
        delegation.mark_read(self.conn, self.ahmed)
        self.assertEqual(delegation.unread_count(self.conn, self.ahmed), 0)

    def test_suspending_a_user_ends_their_access_and_the_delegate_loses_the_calendar(self):
        self.conn.cursor().execute("UPDATE dbo.AppUser SET status = 'Suspended' WHERE user_id = 4")  # Ahmed
        self.assertEqual(self.delegation_status(1), "Revoked")
        self.assertEqual(delegation.calendars(self.conn, self.sara), [])


# ----- The six screens, opened from the Dashboard's Delegation menu

def menu_action(menu, text):
    return next(a for a in menu.actions() if a.text().replace("&", "") == text)


def texts(table, header):
    c = next(c for c in range(table.columnCount()) if table.horizontalHeaderItem(c).text() == header)
    return [table.item(r, c).text() for r in range(table.rowCount())]


def select(table, header, text):
    table.selectRow(texts(table, header).index(text))


@needs_db
class Screens(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.tw = main.TimeWise(self.conn)
        self.tw.start()

    def tearDown(self):
        self.tw.close_all()

    def log_in(self, name):
        self.tw.screen.emailEdit.setText(f"{name}@example.com")
        self.tw.screen.passwordEdit.setText(PASSWORD)
        self.tw.screen.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.dashboard = self.tw.screen
        return self.dashboard

    def open(self, text):
        menu_action(self.dashboard.delegationButton.menu(), text).trigger()
        name = dict((t, s) for t, s in main.DELEGATION_ITEMS + main.POWER_USER_ITEMS)[text]
        return self.tw.role_screens.windows[name]

    def one(self, sql, *params):
        return db.one(self.conn, sql, *params)

    def test_request_access_sends_lists_and_cancels(self):
        self.log_in("ali")
        w = self.open("Request access")
        self.assertEqual(texts(w.requestsTable, "Owner"), ["Sara Khan", "Ahmed Raza"])  # two pending, newest first
        self.assertFalse(w.cancelRequestButton.isEnabled())
        w.ownerEmailEdit.setText("fatima@example.com")
        w.permissionCombo.setCurrentText("Edit")
        w.messageEdit.setText("Happy to help")
        w.sendButton.click()
        self.assertEqual(texts(w.requestsTable, "Owner"), ["Fatima Noor", "Sara Khan", "Ahmed Raza"])
        self.assertEqual(texts(w.requestsTable, "Status")[0], "Pending")
        self.assertEqual(w.ownerEmailEdit.text(), "")
        with patch.object(delegation_screens.QMessageBox, "warning") as warning:
            w.ownerEmailEdit.setText("fatima@example.com")
            w.sendButton.click()  # a second request to the same person
            w.ownerEmailEdit.setText("ali@example.com")
            w.sendButton.click()  # and one to yourself
        self.assertIn("pending request", warning.call_args_list[0].args[2])
        self.assertIn("your own calendar", warning.call_args_list[1].args[2])
        select(w.requestsTable, "Owner", "Fatima Noor")
        self.assertTrue(w.cancelRequestButton.isEnabled())
        w.cancelRequestButton.click()
        self.assertEqual(texts(w.requestsTable, "Status")[0], "Revoked")

    def test_manage_requests_approves_and_the_delegate_becomes_a_power_user(self):
        self.log_in("ahmed")
        w = self.open("Manage requests")
        self.assertEqual(texts(w.requestsTable, "From"), ["Ali Raza"])
        self.assertFalse(w.approveButton.isEnabled())
        select(w.requestsTable, "From", "Ali Raza")
        w.approveButton.click()
        self.assertEqual(self.one("SELECT status FROM dbo.Delegation WHERE delegation_id = 2").status, "Approved")
        self.assertEqual(w.requestsTable.rowCount(), 0)
        self.assertTrue(accounts.load_user(self.conn, ALI).is_power_user)

    def test_manage_requests_denies(self):
        self.log_in("ahmed")
        w = self.open("Manage requests")
        select(w.requestsTable, "From", "Ali Raza")
        w.denyButton.click()
        self.assertEqual(self.one("SELECT status FROM dbo.Delegation WHERE delegation_id = 2").status, "Denied")

    def test_my_delegates_changes_permission_and_revokes_after_confirming(self):
        self.log_in("ahmed")
        w = self.open("My delegates")
        self.assertEqual(texts(w.delegatesTable, "Delegate"), ["Sara Khan"])
        select(w.delegatesTable, "Delegate", "Sara Khan")
        self.assertTrue(w.changeToViewButton.isEnabled())
        self.assertFalse(w.changeToEditButton.isEnabled())
        w.changeToViewButton.click()
        self.assertEqual(texts(w.delegatesTable, "Access"), ["View Only"])
        self.assertEqual(self.one("SELECT permission FROM dbo.Delegation WHERE delegation_id = 1").permission, "View")
        select(w.delegatesTable, "Delegate", "Sara Khan")
        with patch.object(delegation_screens.QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            w.revokeButton.click()
        self.assertEqual(self.one("SELECT status FROM dbo.Delegation WHERE delegation_id = 1").status, "Approved")
        with patch.object(delegation_screens.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            w.revokeButton.click()
        self.assertEqual(self.one("SELECT status FROM dbo.Delegation WHERE delegation_id = 1").status, "Revoked")
        self.assertEqual(w.delegatesTable.rowCount(), 0)

    def test_the_delegated_calendar_shows_the_owner_and_follows_the_permission(self):
        self.log_in("sara")
        w = self.open("Delegated calendar")
        self.assertEqual(w.calendarCombo.count(), 1)
        self.assertEqual(w.calendarCombo.currentText(), "Ahmed Raza")
        shown = "\n".join(w.weekTable.item(r, c).text() for r in range(w.weekTable.rowCount())
                          for c in range(7) if w.weekTable.item(r, c))
        self.assertIn("Board meeting", shown)
        self.assertTrue(w.scheduleTaskButton.isEnabled() and w.addEventButton.isEnabled())
        self.assertIn("Edit access", w.accessLabel.text())
        # Ahmed changes her to View Only; the next read of the window disables editing.
        delegation.change_permission(self.conn, accounts.load_user(self.conn, AHMED), 1, "View Only")
        w.reload()
        self.assertFalse(w.scheduleTaskButton.isEnabled() or w.addEventButton.isEnabled())
        self.assertIn("View Only access", w.accessLabel.text())

    def test_a_view_only_delegate_cannot_edit(self):
        self.log_in("zainab")
        w = self.open("Delegated calendar")
        self.assertEqual(w.calendarCombo.currentText(), "Sara Khan")
        self.assertFalse(w.scheduleTaskButton.isEnabled() or w.addEventButton.isEnabled())

    def test_delegated_scheduling_commits_and_notifies_the_owner(self):
        self.log_in("sara")
        calendar = self.open("Delegated calendar")
        calendar.scheduleTaskButton.click()
        dlg = self.tw.role_screens.windows["DelegatedScheduling"]
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.ownerLabel.text(), "Scheduling on behalf of Ahmed Raza")
        dlg.deadlineEdit.setDateTime(QDateTime(deadline()))
        self.assertIn("Access check passed", dlg.permissionCheckLabel.text())
        self.assertIn("Clash check passed", dlg.clashCheckLabel.text())
        self.assertTrue(dlg.confirmButton.isEnabled())
        first = dlg.slotLabel.text()
        dlg.nextSlotButton.click()
        self.assertNotEqual(dlg.slotLabel.text(), first)  # a later free slot
        dlg.confirmButton.click()  # no title yet
        self.assertIn("title", dlg.messageLabel.text())
        dlg.titleEdit.setText("Book client venue")
        dlg.priorityCombo.setCurrentText("High")
        before = self.one("SELECT COUNT(*) AS n FROM dbo.Notification WHERE recipient_id = 4").n
        dlg.confirmButton.click()
        self.assertFalse(dlg.isVisible())
        row = self.one("SELECT owner_id, created_by FROM dbo.CalendarItem WHERE title = 'Book client venue'")
        self.assertEqual((row.owner_id, row.created_by), (AHMED, SARA))
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM dbo.Notification WHERE recipient_id = 4").n, before + 1)
        self.assertIn("Ahmed Raza has been notified", calendar.statusBar().currentMessage())

    def test_delegated_scheduling_saves_nothing_when_access_ends_first(self):
        self.log_in("sara")
        calendar = self.open("Delegated calendar")
        calendar.scheduleTaskButton.click()
        dlg = self.tw.role_screens.windows["DelegatedScheduling"]
        dlg.deadlineEdit.setDateTime(QDateTime(deadline()))
        dlg.titleEdit.setText("Too late")
        delegation.revoke(self.conn, accounts.load_user(self.conn, AHMED), 1)  # Ahmed revokes before she confirms
        items_before = self.one("SELECT COUNT(*) AS n FROM dbo.CalendarItem").n
        notes_before = self.one("SELECT COUNT(*) AS n FROM dbo.Notification").n
        dlg.confirmButton.click()
        self.assertTrue(dlg.isVisible())
        self.assertIn("Nothing was saved", dlg.messageLabel.text())
        self.assertIn("Access check failed", dlg.permissionCheckLabel.text())
        self.assertFalse(dlg.confirmButton.isEnabled())
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM dbo.CalendarItem").n, items_before)
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM dbo.Notification").n, notes_before)

    def test_notifications_list_filter_open_and_mark_all_read(self):
        dashboard = self.log_in("ahmed")
        self.assertEqual(dashboard.notificationsButton.text(), "Notifications (3)")
        w = self.tw.open_role_screen(dashboard, "Notifications")
        self.assertEqual(w.notificationsTable.rowCount(), 4)
        w.unreadCheck.setChecked(True)
        self.assertEqual(w.notificationsTable.rowCount(), 3)
        select(w.notificationsTable, "Message", "Ali Raza asked for View Only access to your calendar")
        w.openButton.click()
        self.assertTrue(self.tw.role_screens.windows["ManageRequests"].isVisible())
        self.assertEqual(w.notificationsTable.rowCount(), 2)
        self.assertEqual(dashboard.notificationsButton.text(), "Notifications (2)")
        w.markAllButton.click()
        self.assertEqual(w.notificationsTable.rowCount(), 0)
        self.assertEqual(dashboard.notificationsButton.text(), "Notifications (0)")
        w.searchEdit.setText("site")
        w.unreadCheck.setChecked(False)
        self.assertEqual(texts(w.notificationsTable, "Message"), ["Sara Khan added 'Site visit' to your calendar"])

    def test_opening_a_request_notification_after_it_was_answered_says_so_instead_of_an_empty_screen(self):
        owner = self.log_in("ahmed")
        w = self.tw.open_role_screen(owner, "Notifications")
        manage = self.tw.open_role_screen(owner, "ManageRequests")
        manage.requestsTable.selectRow(0)
        manage.approveButton.click()                       # Ali's request is now Approved
        manage.close()
        self.assertEqual(manage.requestsTable.rowCount(), 0)
        select(w.notificationsTable, "Message", "Ali Raza asked for View Only access to your calendar")
        w.openButton.click()
        self.assertIn("already approved", self.tw.status_text(w) if hasattr(self.tw, "status_text") else
                      w.statusBar().currentMessage())
        self.assertTrue(self.tw.role_screens.windows["MyDelegates"].isVisible())

    def test_a_request_notification_opens_manage_requests_while_it_is_still_waiting(self):
        owner = self.log_in("ahmed")
        w = self.tw.open_role_screen(owner, "Notifications")
        select(w.notificationsTable, "Message", "Ali Raza asked for View Only access to your calendar")
        w.openButton.click()
        manage = self.tw.role_screens.windows["ManageRequests"]
        self.assertTrue(manage.isVisible())
        self.assertEqual(manage.requestsTable.rowCount(), 1)

    def test_a_general_user_cannot_open_the_delegated_calendar(self):
        self.log_in("ali")
        self.assertIsNone(self.tw.open_role_screen(self.dashboard, "DelegatedCalendarView"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
