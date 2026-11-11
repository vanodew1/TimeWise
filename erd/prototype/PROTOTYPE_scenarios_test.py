"""PROTOTYPE, wipe me. Acts out the tricky TimeWise cases against the throwaway schema.

Run: python3 -I erd/prototype/PROTOTYPE_scenarios_test.py
The small helper functions stand in for the stored procedures of the real build.
"""
import sqlite3
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

SCHEMA = (Path(__file__).parent / "PROTOTYPE_schema.sql").read_text()
FMT = "%Y-%m-%d %H:%M"


def connect():
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO Weekday VALUES (?,?)",
                   enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], 1))
    db.execute("INSERT INTO SystemSettings(settings_id, work_start, work_end, buffer_minutes) "
               "VALUES (1, '09:00', '18:00', 15)")
    db.executemany("INSERT INTO SystemDayOff VALUES (?)", [(6,), (7,)])
    db.execute("INSERT INTO Category(name, color) VALUES ('Work','Blue'), ('Study','Purple')")
    return db


def add_user(db, name, role="General"):
    cur = db.execute("INSERT INTO AppUser(full_name, email, password_hash, role, status) "
                     "VALUES (?,?,?,?, 'Active')", (name, name.lower() + "@x.com", "h", role))
    return cur.lastrowid


def settings_for(db, user_id):
    """Personal override wins, else the system default (COALESCE)."""
    start, end, buf, custom = db.execute(
        "SELECT COALESCE(u.work_start, s.work_start), COALESCE(u.work_end, s.work_end), "
        "COALESCE(u.buffer_minutes, s.buffer_minutes), u.custom_days_off "
        "FROM AppUser u, SystemSettings s WHERE u.user_id = ?", (user_id,)).fetchone()
    table = "UserDayOff WHERE user_id = ?" if custom else "SystemDayOff WHERE ?=?"
    args = (user_id,) if custom else (1, 1)
    off = {r[0] for r in db.execute(f"SELECT day_id FROM {table}", args)}
    return start, end, buf, off


def busy(db, user_id, day):
    rows = db.execute(
        "SELECT tb.start_at, tb.end_at FROM TimeBlock tb JOIN CalendarItem ci USING(item_id) "
        "WHERE ci.owner_id = ? AND date(tb.start_at) = ?", (user_id, day.isoformat())).fetchall()
    out = [(datetime.strptime(a, FMT), datetime.strptime(b, FMT)) for a, b in rows]
    for t, mins in db.execute(
            "SELECT h.start_time, h.duration_minutes FROM Habit h WHERE h.owner_id = ? "
            "AND h.is_active = 1 AND h.start_time IS NOT NULL AND "
            "EXISTS (SELECT 1 FROM HabitDay d WHERE d.habit_id = h.habit_id AND d.day_id = ?)",
            (user_id, day.isoweekday())):
        s = datetime.combine(day, datetime.strptime(t, "%H:%M").time())
        out.append((s, s + timedelta(minutes=mins)))
    return sorted(out)


def free_gaps(db, user_id, now, deadline):
    start, end, buf, off = settings_for(db, user_id)
    day = now.date()
    while day <= deadline.date():
        if day.isoweekday() not in off:
            lo = max(now, datetime.combine(day, datetime.strptime(start, "%H:%M").time()))
            hi = min(deadline, datetime.combine(day, datetime.strptime(end, "%H:%M").time()))
            cursor = lo
            for b_start, b_end in busy(db, user_id, day):
                if b_start - timedelta(minutes=buf) > cursor:
                    yield cursor, min(hi, b_start - timedelta(minutes=buf))
                cursor = max(cursor, b_end + timedelta(minutes=buf))
            if cursor < hi:
                yield cursor, hi
        day += timedelta(days=1)


def plan_task(db, user_id, minutes, now, deadline, min_chunk=30):
    """Earliest single gap; otherwise chunks of >= min_chunk. None if it can't fit."""
    gaps = [(a, b) for a, b in free_gaps(db, user_id, now, deadline) if b > a]
    for a, b in gaps:
        if (b - a) >= timedelta(minutes=minutes):
            return [(a, a + timedelta(minutes=minutes))]
    plan, left = [], minutes
    for a, b in gaps:
        size = min(left, int((b - a).total_seconds() // 60))
        if size >= min_chunk:
            plan.append((a, a + timedelta(minutes=size)))
            left -= size
        if left == 0:
            return plan
    return None


def add_task(db, owner, creator, title, minutes, deadline, priority="Medium"):
    item = db.execute("INSERT INTO CalendarItem(owner_id, created_by, title) "
                      "VALUES (?,?,?)", (owner, creator, title)).lastrowid
    db.execute("INSERT INTO Task(item_id, deadline, duration_minutes, priority) VALUES (?,?,?,?)",
               (item, deadline.strftime(FMT), minutes, priority))
    return item


def book(db, item, plan):
    for n, (a, b) in enumerate(plan, 1):
        db.execute("INSERT INTO TimeBlock(item_id, block_no, start_at, end_at) VALUES (?,?,?,?)",
                   (item, n, a.strftime(FMT), b.strftime(FMT)))


def add_event(db, owner, creator, title, start, end, series=None):
    item = db.execute("INSERT INTO CalendarItem(owner_id, created_by, title) "
                      "VALUES (?,?,?)", (owner, creator, title)).lastrowid
    db.execute("INSERT INTO Event(item_id, series_id) VALUES (?,?)", (item, series))
    db.execute("INSERT INTO TimeBlock(item_id, block_no, start_at, end_at) VALUES (?,1,?,?)",
               (item, start.strftime(FMT), end.strftime(FMT)))
    return item


def clashes(db, owner, start, end, ignore_item=None):
    return db.execute(
        "SELECT ci.item_id FROM TimeBlock tb JOIN CalendarItem ci USING(item_id) "
        "WHERE ci.owner_id = ? AND tb.start_at < ? AND tb.end_at > ? AND ci.item_id IS NOT ?",
        (owner, end.strftime(FMT), start.strftime(FMT), ignore_item)).fetchall()


def task_status(db, item, now):
    """Worked out from the task's time blocks and deadline, so it is never stored."""
    blocks, done, deadline = db.execute(
        "SELECT blocks, blocks_done, deadline FROM vw_TaskProgress WHERE item_id=?", (item,)).fetchone()
    if blocks and blocks == done:
        return "Completed"
    if deadline < now.strftime(FMT):
        return "Missed"
    return "Scheduled" if blocks else "Unscheduled"


def is_power_user(db, user_id):
    return db.execute("SELECT 1 FROM vw_PowerUser WHERE user_id=?", (user_id,)).fetchone() is not None


def notification_text(db, notification_id):
    """The message is built from the rows it points at, so it is never stored."""
    kind, item_title, other = db.execute(
        "SELECT n.type, ci.title, u.full_name FROM Notification n "
        "LEFT JOIN CalendarItem ci ON ci.item_id = n.item_id "
        "LEFT JOIN Delegation d ON d.delegation_id = n.delegation_id "
        "LEFT JOIN AppUser u ON u.user_id = CASE WHEN d.owner_id = n.recipient_id "
        "     THEN d.delegate_id ELSE d.owner_id END "
        "WHERE n.notification_id = ?", (notification_id,)).fetchone()
    return {
        "ItemAdded": f"{other} added '{item_title}' to your calendar",
        "ItemDeleted": f"{other} deleted an item from your calendar",
        "RequestReceived": f"{other} asked for access to your calendar",
    }[kind]


def code_is_valid(db, user_id, code, purpose, now):
    """A code lasts CODE_MINUTES after it is made, so its expiry time is worked out, not stored."""
    return db.execute(
        "SELECT 1 FROM VerificationCode WHERE user_id=? AND code=? AND purpose=? AND used_at IS NULL "
        "AND datetime(created_at, '+' || ? || ' minutes') > ?",
        (user_id, code, purpose, CODE_MINUTES, now.strftime("%Y-%m-%d %H:%M:%S"))).fetchone() is not None


CODE_MINUTES = 15


def delegate_schedule(db, delegate, owner, title, minutes, now, deadline, chosen_plan):
    """The transaction screen's Confirm: all or nothing."""
    db.execute("BEGIN IMMEDIATE")
    try:
        ok = db.execute("SELECT delegation_id FROM Delegation WHERE owner_id=? AND delegate_id=? "
                        "AND status='Approved' AND permission='Edit'", (owner, delegate)).fetchone()
        if not ok:
            raise PermissionError("no edit access")
        for a, b in chosen_plan:
            if clashes(db, owner, a, b):
                raise ValueError("slot taken")
        item = add_task(db, owner, delegate, title, minutes, deadline)
        book(db, item, chosen_plan)
        db.execute("INSERT INTO Notification(recipient_id, type, item_id, delegation_id) "
                   "VALUES (?, 'ItemAdded', ?, ?)", (owner, item, ok[0]))
        db.execute("COMMIT")
        return item
    except Exception:
        db.execute("ROLLBACK")
        raise


def streak(db, habit_id, today):
    """Count back over the habit's own days only; today not logged yet doesn't break it."""
    days = {r[0] for r in db.execute("SELECT day_id FROM HabitDay WHERE habit_id=?", (habit_id,))}
    logs = {r[0] for r in db.execute("SELECT log_date FROM HabitLog WHERE habit_id=?", (habit_id,))}
    count, d = 0, today
    for i in range(400):
        due = d.isoweekday() in days
        if due:
            if d.isoformat() in logs:
                count += 1
            elif i > 0:
                break
        d -= timedelta(days=1)
    return count


MON = datetime(2026, 10, 19, 8, 0)  # a Monday


class Scenarios(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.ali = add_user(self.db, "Ali")
        self.sara = add_user(self.db, "Sara")
        self.admin = add_user(self.db, "Root", role="Admin")

    def test_task_goes_in_earliest_gap_after_buffer(self):
        add_event(self.db, self.ali, self.ali, "Class", MON.replace(hour=9), MON.replace(hour=11))
        plan = plan_task(self.db, self.ali, 120, MON, MON + timedelta(days=2))
        self.assertEqual(plan, [(MON.replace(hour=11, minute=15), MON.replace(hour=13, minute=15))])

    def test_personal_hours_override_system_default(self):
        self.db.execute("UPDATE AppUser SET work_start='13:00' WHERE user_id=?", (self.ali,))
        plan = plan_task(self.db, self.ali, 60, MON, MON + timedelta(days=1))
        self.assertEqual(plan[0][0], MON.replace(hour=13))

    def test_weekend_is_skipped(self):
        fri = MON + timedelta(days=4)
        for h in (9, 12, 15):  # fill Friday
            add_event(self.db, self.ali, self.ali, "x", fri.replace(hour=h), fri.replace(hour=h + 2, minute=45))
        plan = plan_task(self.db, self.ali, 60, fri, fri + timedelta(days=3, hours=4))
        self.assertEqual(plan[0][0].date(), (fri + timedelta(days=3)).date())  # Monday

    def test_long_task_splits_into_chunks_when_no_single_gap(self):
        tue = MON + timedelta(days=1)
        add_event(self.db, self.ali, self.ali, "Lunch", tue.replace(hour=12), tue.replace(hour=14))
        item = add_task(self.db, self.ali, self.ali, "Report", 240, tue.replace(hour=18))
        plan = plan_task(self.db, self.ali, 240, tue, tue.replace(hour=18))
        self.assertGreater(len(plan), 1)
        self.assertEqual(sum((b - a).seconds for a, b in plan) // 60, 240)
        book(self.db, item, plan)
        n, = self.db.execute("SELECT COUNT(*) FROM TimeBlock WHERE item_id=?", (item,)).fetchone()
        self.assertEqual(n, len(plan))

    def test_no_room_leaves_task_unscheduled(self):
        item = add_task(self.db, self.ali, self.ali, "Huge", 600, MON.replace(hour=18))
        self.assertIsNone(plan_task(self.db, self.ali, 600, MON, MON.replace(hour=18)))
        self.assertEqual(task_status(self.db, item, MON), "Unscheduled")

    def test_timed_habit_blocks_the_scheduler(self):
        h = self.db.execute("INSERT INTO Habit(owner_id, title, start_time, duration_minutes) "
                            "VALUES (?, 'Gym', '09:00', 60)", (self.ali,)).lastrowid
        self.db.executemany("INSERT INTO HabitDay VALUES (?,?)", [(h, d) for d in range(1, 8)])  # daily
        plan = plan_task(self.db, self.ali, 30, MON, MON + timedelta(days=1))
        self.assertEqual(plan[0][0], MON.replace(hour=10, minute=15))

    def test_fixed_event_clash_is_found_not_blocked(self):
        add_event(self.db, self.ali, self.ali, "Meeting", MON.replace(hour=10), MON.replace(hour=11))
        add_event(self.db, self.ali, self.ali, "Call", MON.replace(hour=10, minute=30), MON.replace(hour=12))
        self.assertEqual(len(clashes(self.db, self.ali, MON.replace(hour=10, minute=30), MON.replace(hour=12))), 2)

    def test_repeating_series_edit_one_vs_all_future(self):
        s = self.db.execute("INSERT INTO EventSeries(start_date, end_date, start_time, end_time) "
                            "VALUES ('2026-10-19', '2026-12-31', '10:00', '11:15')").lastrowid
        self.db.executemany("INSERT INTO SeriesDay VALUES (?,?)", [(s, 1), (s, 3)])
        items = []
        d = date(2026, 10, 19)
        while d <= date(2026, 12, 31):
            if d.isoweekday() in (1, 3):
                st = datetime.combine(d, datetime.min.time()).replace(hour=10)
                items.append(add_event(self.db, self.ali, self.ali, "DB Lecture", st, st.replace(minute=0, hour=11) + timedelta(minutes=15), s))
            d += timedelta(days=1)
        self.assertEqual(len(items), 22)
        # move just the second class
        self.db.execute("UPDATE TimeBlock SET start_at='2026-10-21 14:00', end_at='2026-10-21 15:15' WHERE item_id=?", (items[1],))
        self.db.execute("UPDATE Event SET is_detached=1 WHERE item_id=?", (items[1],))
        # rename this and all future ones (from the 3rd class on), leaving detached ones alone
        self.db.execute("UPDATE CalendarItem SET title='CS355' WHERE item_id IN "
                        "(SELECT e.item_id FROM Event e JOIN TimeBlock tb USING(item_id) "
                        " WHERE e.series_id=? AND e.is_detached=0 AND tb.start_at >= '2026-10-26')", (s,))
        title = lambda i: self.db.execute("SELECT title FROM CalendarItem WHERE item_id=?", (i,)).fetchone()[0]
        self.assertEqual([title(i) for i in items[:3]], ["DB Lecture", "DB Lecture", "CS355"])
        self.assertEqual({title(i) for i in items[2:]}, {"CS355"})

    def test_approval_makes_power_user_and_revoke_reverts(self):
        d = self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission) VALUES (?,?, 'Edit')",
                            (self.ali, self.sara)).lastrowid
        self.assertFalse(is_power_user(self.db, self.sara))
        self.db.execute("UPDATE Delegation SET status='Approved' WHERE delegation_id=?", (d,))
        self.assertTrue(is_power_user(self.db, self.sara))
        self.db.execute("UPDATE Delegation SET status='Revoked' WHERE delegation_id=?", (d,))
        self.assertFalse(is_power_user(self.db, self.sara))
        # the stored role is only General or Admin; Power is never stored
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE AppUser SET role='Power' WHERE user_id=?", (self.sara,))

    def test_one_live_delegation_per_pair_but_history_kept(self):
        ins = "INSERT INTO Delegation(owner_id, delegate_id, permission, status) VALUES (?,?, 'View', ?)"
        self.db.execute(ins, (self.ali, self.sara, "Denied"))
        self.db.execute(ins, (self.ali, self.sara, "Pending"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(ins, (self.ali, self.sara, "Pending"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(ins, (self.ali, self.ali, "Pending"))

    def test_admin_cannot_be_delegate(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission) VALUES (?,?, 'View')",
                            (self.ali, self.admin))

    def test_suspending_owner_ends_access_and_role(self):
        self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission, status) VALUES (?,?, 'Edit', 'Pending')",
                        (self.ali, self.sara))
        self.db.execute("UPDATE Delegation SET status='Approved'")
        self.db.execute("UPDATE AppUser SET status='Suspended' WHERE user_id=?", (self.ali,))
        self.assertEqual(self.db.execute("SELECT status FROM Delegation").fetchone()[0], "Revoked")
        self.assertFalse(is_power_user(self.db, self.sara))

    def test_transaction_commits_with_notification(self):
        self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission) VALUES (?,?, 'Edit')", (self.ali, self.sara))
        self.db.execute("UPDATE Delegation SET status='Approved'")
        plan = plan_task(self.db, self.ali, 60, MON, MON + timedelta(days=1))
        item = delegate_schedule(self.db, self.sara, self.ali, "Book venue", 60, MON, MON + timedelta(days=1), plan)
        created_by, = self.db.execute("SELECT created_by FROM CalendarItem WHERE item_id=?", (item,)).fetchone()
        self.assertEqual(created_by, self.sara)
        n, = self.db.execute("SELECT notification_id FROM Notification WHERE recipient_id=?", (self.ali,)).fetchone()
        self.assertEqual(notification_text(self.db, n), "Sara added 'Book venue' to your calendar")

    def test_transaction_rolls_back_when_access_revoked_midway(self):
        self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission) VALUES (?,?, 'Edit')", (self.ali, self.sara))
        self.db.execute("UPDATE Delegation SET status='Approved'")
        plan = plan_task(self.db, self.ali, 60, MON, MON + timedelta(days=1))  # screen shows slot
        self.db.execute("UPDATE Delegation SET status='Revoked'")              # boss revokes
        with self.assertRaises(PermissionError):
            delegate_schedule(self.db, self.sara, self.ali, "Book venue", 60, MON, MON + timedelta(days=1), plan)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM CalendarItem").fetchone()[0], 0)

    def test_transaction_rolls_back_when_slot_taken_midway(self):
        self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission) VALUES (?,?, 'Edit')", (self.ali, self.sara))
        self.db.execute("UPDATE Delegation SET status='Approved'")
        plan = plan_task(self.db, self.ali, 60, MON, MON + timedelta(days=1))
        add_event(self.db, self.ali, self.ali, "Surprise", plan[0][0], plan[0][1])
        with self.assertRaises(ValueError):
            delegate_schedule(self.db, self.sara, self.ali, "Book venue", 60, MON, MON + timedelta(days=1), plan)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM Notification").fetchone()[0], 0)

    def test_streak_ignores_rest_days_and_unlogged_today(self):
        h = self.db.execute("INSERT INTO Habit(owner_id, title) VALUES (?, 'Run')", (self.ali,)).lastrowid
        self.db.executemany("INSERT INTO HabitDay VALUES (?,?)", [(h, 1), (h, 3), (h, 5)])
        for d in ("2026-10-09", "2026-10-12", "2026-10-14", "2026-10-16"):  # Fri, Mon, Wed, Fri
            self.db.execute("INSERT INTO HabitLog(habit_id, log_date) VALUES (?,?)", (h, d))
        self.assertEqual(streak(self.db, h, date(2026, 10, 19)), 4)  # Monday, not logged yet
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO HabitLog(habit_id, log_date) VALUES (?, '2026-10-16')", (h,))

    def test_habit_time_and_target_come_in_pairs(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO Habit(owner_id, title, start_time) VALUES (?, 'x', '06:00')", (self.ali,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO Habit(owner_id, title, target_amount) VALUES (?, 'x', 20)", (self.ali,))

    def test_overload_view_sums_a_day(self):
        add_event(self.db, self.ali, self.ali, "a", MON.replace(hour=9), MON.replace(hour=14))
        add_event(self.db, self.ali, self.ali, "b", MON.replace(hour=14), MON.replace(hour=19))
        mins, = self.db.execute("SELECT minutes FROM vw_BlockMinutes WHERE owner_id=?", (self.ali,)).fetchone()
        self.assertGreater(round(mins), 9 * 60)  # more than the 09:00-18:00 day

    def test_hidden_category_keeps_old_labels(self):
        item = add_task(self.db, self.ali, self.ali, "x", 30, MON)
        self.db.execute("UPDATE CalendarItem SET category_id=1 WHERE item_id=?", (item,))
        self.db.execute("UPDATE Category SET is_active=0 WHERE category_id=1")
        name, = self.db.execute("SELECT c.name FROM CalendarItem ci JOIN Category c USING(category_id)").fetchone()
        self.assertEqual(name, "Work")

    def test_block_cannot_cross_midnight(self):
        item = add_task(self.db, self.ali, self.ali, "x", 120, MON + timedelta(days=1))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO TimeBlock VALUES (?, 1, '2026-10-19 23:00', '2026-10-20 01:00', 0)", (item,))

    def test_task_status_is_worked_out_from_its_blocks_and_deadline(self):
        tue = MON + timedelta(days=1)
        item = add_task(self.db, self.ali, self.ali, "Report", 60, tue.replace(hour=18))
        self.assertEqual(task_status(self.db, item, MON), "Unscheduled")
        book(self.db, item, [(MON.replace(hour=9), MON.replace(hour=10))])
        self.assertEqual(task_status(self.db, item, MON), "Scheduled")
        self.assertEqual(task_status(self.db, item, tue.replace(hour=19)), "Missed")
        self.db.execute("UPDATE TimeBlock SET is_completed=1 WHERE item_id=?", (item,))  # Mark task done
        self.assertEqual(task_status(self.db, item, tue.replace(hour=19)), "Completed")

    def test_item_is_an_event_or_a_task_by_which_row_it_has(self):
        task = add_task(self.db, self.ali, self.ali, "t", 30, MON + timedelta(days=1))
        event = add_event(self.db, self.ali, self.ali, "e", MON.replace(hour=9), MON.replace(hour=10))
        kind = lambda i: self.db.execute(
            "SELECT CASE WHEN EXISTS (SELECT 1 FROM Task WHERE item_id=?) THEN 'Task' ELSE 'Event' END",
            (i,)).fetchone()[0]
        self.assertEqual((kind(task), kind(event)), ("Task", "Event"))

    def test_deleted_item_notification_still_reads_without_its_title(self):
        d = self.db.execute("INSERT INTO Delegation(owner_id, delegate_id, permission, status) "
                            "VALUES (?,?, 'Edit', 'Approved')", (self.ali, self.sara)).lastrowid
        item = add_task(self.db, self.ali, self.sara, "Book venue", 30, MON + timedelta(days=1))
        n = self.db.execute("INSERT INTO Notification(recipient_id, type, item_id, delegation_id) "
                            "VALUES (?, 'ItemDeleted', ?, ?)", (self.ali, item, d)).lastrowid
        self.db.execute("DELETE FROM CalendarItem WHERE item_id=?", (item,))
        self.assertEqual(notification_text(self.db, n), "Sara deleted an item from your calendar")

    def test_code_expires_fifteen_minutes_after_it_is_made(self):
        self.db.execute("INSERT INTO VerificationCode(user_id, code, purpose, created_at) "
                        "VALUES (?, '123456', 'Verify', '2026-10-19 08:00:00')", (self.ali,))
        self.assertTrue(code_is_valid(self.db, self.ali, "123456", "Verify", MON.replace(minute=14)))
        self.assertFalse(code_is_valid(self.db, self.ali, "123456", "Verify", MON.replace(minute=15)))


if __name__ == "__main__":
    unittest.main(verbosity=1)
