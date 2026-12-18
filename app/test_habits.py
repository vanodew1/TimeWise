"""Module 4, Habits: the streak rules need no database; the rest runs against a real SQL Server.

Run from the repo root: TIMEWISE_TEST_CONN="..." python app/test_habits.py   (see testdb.py)

The sample habits are logged relative to this week's Monday, so the database tests pass `today` = that Monday.
Ali (2) has Morning run (Mon, Wed, Fri, 7:00 to 7:30, 3 km), Read (daily) and Drink water (daily). Sara (3) has
Meditate (Mon to Fri). Fatima (5) has Practice Urdu, which is inactive.
"""
import os
import sys
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

import accounts  # noqa: E402
import db  # noqa: E402
import habits  # noqa: E402
import habits_screens  # noqa: E402
import items  # noqa: E402
import main  # noqa: E402
from habits import HabitError  # noqa: E402
from testdb import fresh_db, needs_db  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)
PASSWORD = "TimeWise1!"
ALL, MWF, WEEKDAYS = {1, 2, 3, 4, 5, 6, 7}, {1, 3, 5}, {1, 2, 3, 4, 5}
D = lambda n: date(2026, 10, n)  # noqa: E731   Mon 19 Oct 2026 is the 19th; the 5th and 12th are Mondays too


class StreakRules(unittest.TestCase):
    """Streaks and rates worked out from the days a habit was logged. Pure functions, no database."""

    def test_a_daily_streak_counts_consecutive_logged_days(self):
        logged = {D(15), D(16), D(17), D(18)}
        self.assertEqual(habits.streaks(ALL, logged, D(18)), (4, 4))
        self.assertEqual(habits.streaks(ALL, logged | {D(19)}, D(19)), (5, 5))

    def test_today_not_logged_yet_does_not_break_the_streak_but_yesterday_missed_does(self):
        logged = {D(15), D(16), D(17), D(18)}
        self.assertEqual(habits.streaks(ALL, logged, D(19)), (4, 4))   # today (Mon) still to do
        self.assertEqual(habits.streaks(ALL, logged, D(20)), (0, 4))   # Mon was missed: the streak is over

    def test_a_gap_starts_a_new_streak_and_best_remembers_the_longest(self):
        logged = {D(12), D(13), D(15), D(16), D(17)}
        self.assertEqual(habits.streaks(ALL, logged, D(17)), (3, 3))
        logged = {D(5), D(6), D(7), D(8), D(10), D(11)}
        self.assertEqual(habits.streaks(ALL, logged, D(11)), (2, 4))

    def test_rest_days_do_not_break_a_streak(self):
        logged = {D(5), D(7), D(9), D(12)}                          # Mon Wed Fri Mon
        self.assertEqual(habits.streaks(MWF, logged, D(12)), (4, 4))
        self.assertEqual(habits.streaks(MWF, logged, D(13)), (4, 4))  # Tuesday is a rest day
        self.assertEqual(habits.streaks(MWF, logged, D(14)), (4, 4))  # Wednesday not logged yet
        self.assertEqual(habits.streaks(MWF, logged, D(16)), (0, 4))  # Wednesday was missed

    def test_a_missed_due_day_breaks_it(self):
        self.assertEqual(habits.streaks(MWF, {D(5), D(9), D(12)}, D(12)), (2, 2))  # Wednesday 7th missed

    def test_logs_on_rest_days_and_empty_habits_are_handled(self):
        self.assertEqual(habits.streaks(WEEKDAYS, {D(16), D(17), D(19)}, D(19)), (2, 2))  # Fri, (Sat ignored), Mon
        self.assertEqual(habits.streaks(MWF, set(), D(19)), (0, 0))
        self.assertEqual(habits.streaks(set(), {D(19)}, D(19)), (0, 0))

    def test_completion_looks_at_the_last_thirty_days_from_the_first_log(self):
        self.assertEqual(habits.completion(ALL, {D(15), D(16), D(17), D(18)}, D(19)), (4, 4))  # today unlogged: skipped
        self.assertEqual(habits.completion(ALL, {D(15), D(16), D(18), D(19)}, D(19)), (4, 5))  # the 17th was missed
        self.assertEqual(habits.completion(MWF, set(), D(19)), (0, 0))
        old = {D(1)}
        self.assertEqual(habits.completion(ALL, old, D(19)), (1, 18))  # 1st to 18th, not 30 days back; today is skipped

    def test_how_a_habit_is_described(self):
        self.assertEqual(habits.repeats_text(ALL), "Daily")
        self.assertEqual(habits.repeats_text({5, 1, 3}), "Mon, Wed, Fri")


@needs_db
class HabitsTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.ali = accounts.log_in(self.conn, "ali@example.com", PASSWORD)
        self.sara = accounts.log_in(self.conn, "sara@example.com", PASSWORD)
        self.mon = date.today() - timedelta(days=date.today().weekday())
        self.fix_the_logs_to_this_weeks_monday()

    def fix_the_logs_to_this_weeks_monday(self):
        """The sample logs are counted back from today, so the numbers change with the weekday. These tests
        need fixed numbers, so they swap in logs counted from this Monday: Morning run (1) Mon, Wed, Fri, Mon;
        Read (2) the five days to Monday; Drink water (3) Saturday and Sunday; Meditate (4) Fri and Mon."""
        self.conn.cursor().execute("DELETE FROM dbo.HabitLog")
        self.conn.cursor().executemany(
            "INSERT INTO dbo.HabitLog (habit_id, log_date) VALUES (?, ?)",
            [(h, self.mon + timedelta(days=d)) for h, d in
             [(1, -7), (1, -5), (1, -3), (1, 0), (2, -4), (2, -3), (2, -2), (2, -1), (2, 0),
              (3, -2), (3, -1), (4, -3), (4, 0)]])

    def count(self, table, where="1 = 1"):
        return db.one(self.conn, f"SELECT COUNT(*) AS n FROM dbo.{table} WHERE {where}").n

    def by_title(self, rows):
        return {r.title: r for r in rows}


@needs_db
class SampleData(unittest.TestCase):
    """The sample data as loaded, with nothing swapped in: its streaks are alive on whatever day it is run."""

    def setUp(self):
        self.conn = fresh_db()
        self.ali = accounts.log_in(self.conn, "ali@example.com", PASSWORD)

    def test_the_streaks_are_alive_today_whatever_the_weekday(self):
        rows = {r.title: r for r in habits.list_habits(self.conn, self.ali)}
        self.assertEqual(rows["Read"].streak, 6)           # logged every day for the last six days, today included
        self.assertTrue(rows["Read"].done_today)
        self.assertEqual(rows["Drink water"].streak, 2)    # yesterday and the day before
        self.assertFalse(rows["Drink water"].done_today)
        self.assertGreaterEqual(rows["Morning run"].streak, 2)  # its last due days were all logged
        run = habits.progress(self.conn, self.ali, rows["Morning run"].habit_id)
        self.assertGreater(run.best, run.current - 1)
        self.assertIsNotNone(run.rate)

    def test_every_sample_log_is_on_a_day_the_habit_is_due(self):
        stray = db.one(self.conn, """SELECT COUNT(*) AS n FROM dbo.HabitLog AS l WHERE NOT EXISTS (
                                     SELECT 1 FROM dbo.HabitDay AS d WHERE d.habit_id = l.habit_id AND
                                     d.day_id = ((DATEPART(weekday, l.log_date) + @@DATEFIRST - 2) % 7) + 1)""").n
        self.assertEqual(stray, 0)
        self.assertGreaterEqual(db.one(self.conn, "SELECT COUNT(*) AS n FROM dbo.HabitLog").n, 15)

    def test_sample_notifications_have_their_own_times(self):
        times = {r.created_at for r in db.rows(self.conn, "SELECT created_at FROM dbo.Notification")}
        self.assertGreaterEqual(len(times), 8)


class Reading(HabitsTest):
    def test_lists_only_the_users_own_active_habits_with_their_details(self):
        rows = habits.list_habits(self.conn, self.ali, today=self.mon)
        self.assertEqual([r.title for r in rows], ["Drink water", "Morning run", "Read"])
        run = self.by_title(rows)["Morning run"]
        self.assertEqual((run.repeats, run.time, run.target, run.streak, run.today_text),
                         ("Mon, Wed, Fri", "7:00 to 7:30", "3 km", 4, "Done"))
        water = self.by_title(rows)["Drink water"]
        self.assertEqual((water.repeats, water.time, water.target, water.streak_text, water.today_text),
                         ("Daily", "-", "8 glasses", "2 days", "Not yet"))
        self.assertEqual([r.title for r in habits.list_habits(self.conn, self.sara, today=self.mon)], ["Meditate"])
        fatima = accounts.log_in(self.conn, "fatima@example.com", PASSWORD)
        self.assertEqual(habits.list_habits(self.conn, fatima, today=self.mon), [])  # her only habit is inactive

    def test_search_and_the_show_filter(self):
        titles = lambda **k: [r.title for r in habits.list_habits(self.conn, self.ali, today=self.mon, **k)]  # noqa: E731
        self.assertEqual(titles(search="RUN"), ["Morning run"])
        self.assertEqual(titles(show="Due today"), ["Drink water", "Morning run", "Read"])
        self.assertEqual(titles(show="Done today"), ["Morning run", "Read"])
        tuesday = self.mon + timedelta(days=1)
        self.assertEqual([r.title for r in habits.list_habits(self.conn, self.ali, show="Due today", today=tuesday)],
                         ["Drink water", "Read"])  # Morning run is a rest day

    def test_progress_shows_streaks_rate_and_history(self):
        read = self.by_title(habits.list_habits(self.conn, self.ali, today=self.mon))["Read"]
        p = habits.progress(self.conn, self.ali, read.habit_id, today=self.mon)
        self.assertEqual((p.current, p.best, p.rate, p.done, p.due), (5, 5, 100, 5, 5))
        self.assertEqual(len(p.history), 5)
        self.assertEqual(p.history[0], (self.mon, "Mon", True, "Yes"))
        run = self.by_title(habits.list_habits(self.conn, self.ali, today=self.mon))["Morning run"]
        p = habits.progress(self.conn, self.ali, run.habit_id, today=self.mon + timedelta(days=2))  # Wednesday
        self.assertEqual((p.current, p.best), (4, 4))
        self.assertIn((self.mon + timedelta(days=1), "Tue", False, "-"), p.history)  # a rest day
        self.assertEqual(p.history[0][3], "-")  # Wednesday: due, not logged yet, so not a miss

    def test_nobody_else_can_read_or_change_a_habit(self):
        read = self.by_title(habits.list_habits(self.conn, self.ali, today=self.mon))["Read"]
        for call in (lambda: habits.progress(self.conn, self.sara, read.habit_id),
                     lambda: habits.log_done(self.conn, self.sara, read.habit_id),
                     lambda: habits.undo(self.conn, self.sara, read.habit_id),
                     lambda: habits.log_done(self.conn, self.ali, 5)):  # Fatima's, inactive
            with self.assertRaisesRegex(HabitError, "isn't one of your habits"):
                call()


class Saving(HabitsTest):
    def test_creates_a_habit_with_its_weekdays(self):
        habit_id = habits.create_habit(self.conn, self.ali, "  Stretch ", {1, 3, 5}, 10, "minutes", time(18), 30)
        row = db.one(self.conn, "SELECT owner_id, title, target_amount, target_unit, start_time, duration_minutes, "
                                "is_active FROM dbo.Habit WHERE habit_id = ?", habit_id)
        self.assertEqual((row.owner_id, row.title, row.target_amount, row.target_unit, row.start_time,
                          row.duration_minutes, row.is_active), (2, "Stretch", 10, "minutes", time(18), 30, True))
        self.assertEqual({r.day_id for r in db.rows(self.conn, "SELECT day_id FROM dbo.HabitDay WHERE habit_id = ?",
                                                    habit_id)}, {1, 3, 5})
        stretch = self.by_title(habits.list_habits(self.conn, self.ali))["Stretch"]
        self.assertEqual((stretch.repeats, stretch.time, stretch.target), ("Mon, Wed, Fri", "18:00 to 18:30", "10 minutes"))
        plain = habits.create_habit(self.conn, self.ali, "Journal", ALL)
        self.assertEqual(self.by_title(habits.list_habits(self.conn, self.ali))["Journal"].target, "-")
        self.assertIsNotNone(plain)

    def test_refuses_bad_input_and_saves_nothing(self):
        before = self.count("Habit"), self.count("HabitDay")
        for args, message in [(("", ALL), "name"),
                              (("x" * 201, ALL), "shorter"),
                              (("Walk", set()), "at least one day"),
                              (("Walk", {8}), "at least one day"),
                              (("Walk", ALL, 5, None), "amount and a unit"),
                              (("Walk", ALL, None, "km"), "amount and a unit"),
                              (("Walk", ALL, 0, "km"), "between 1 and 999"),
                              (("Walk", ALL, None, None, time(7), None), "start time and a duration"),
                              (("Walk", ALL, None, None, None, 30), "start time and a duration"),
                              (("Walk", ALL, None, None, time(7), 0), "more than 0"),
                              (("Walk", ALL, None, None, time(23), 90), "before midnight"),
                              (("read", ALL), "already have a habit")]:  # not case sensitive
            with self.subTest(args=args), self.assertRaisesRegex(HabitError, message):
                habits.create_habit(self.conn, self.ali, *args)
        self.assertEqual((self.count("Habit"), self.count("HabitDay")), before)

    def test_logging_today_and_yesterday_and_only_once(self):
        water = self.by_title(habits.list_habits(self.conn, self.ali, today=self.mon))["Drink water"].habit_id
        self.assertEqual(habits.log_done(self.conn, self.ali, water, today=self.mon), 3)  # Sat, Sun, Mon
        with self.assertRaisesRegex(HabitError, "already logged for today"):
            habits.log_done(self.conn, self.ali, water, today=self.mon)
        with self.assertRaisesRegex(HabitError, "already logged for yesterday"):
            habits.log_done(self.conn, self.ali, water, self.mon - timedelta(days=1), today=self.mon)
        with self.assertRaisesRegex(HabitError, "today or yesterday only"):
            habits.log_done(self.conn, self.ali, water, self.mon - timedelta(days=2), today=self.mon)
        with self.assertRaisesRegex(HabitError, "today or yesterday only"):
            habits.log_done(self.conn, self.ali, water, self.mon + timedelta(days=1), today=self.mon)
        self.assertEqual(self.count("HabitLog", f"habit_id = {water}"), 3)

    def test_a_habit_can_only_be_logged_on_a_day_it_is_due(self):
        run = self.by_title(habits.list_habits(self.conn, self.ali, today=self.mon))["Morning run"].habit_id
        tuesday = self.mon + timedelta(days=1)
        with self.assertRaisesRegex(HabitError, "isn't due on Tuesday"):
            habits.log_done(self.conn, self.ali, run, today=tuesday)
        sunday_before = self.mon - timedelta(days=1)
        with self.assertRaisesRegex(HabitError, "isn't due on Sunday"):
            habits.log_done(self.conn, self.ali, run, sunday_before, today=self.mon)
        self.assertEqual(self.count("HabitLog", f"habit_id = {run}"), 4)

    def test_undo_removes_today_then_yesterday_and_never_older_logs(self):
        read = self.by_title(habits.list_habits(self.conn, self.ali, today=self.mon))["Read"].habit_id
        self.assertEqual(habits.undo(self.conn, self.ali, read, today=self.mon), self.mon)
        self.assertEqual(habits.undo(self.conn, self.ali, read, today=self.mon), self.mon - timedelta(days=1))
        with self.assertRaisesRegex(HabitError, "nothing|no log"):
            habits.undo(self.conn, self.ali, read, today=self.mon)
        self.assertEqual(self.count("HabitLog", f"habit_id = {read}"), 3)  # the older days stay as history
        p = habits.progress(self.conn, self.ali, read, today=self.mon)
        self.assertEqual((p.current, p.best), (0, 3))  # Sunday is now missing, so only the old run is left

    def test_the_database_enforces_one_log_per_habit_per_day(self):
        with self.assertRaises(Exception) as caught:
            self.conn.cursor().execute("INSERT INTO dbo.HabitLog (habit_id, log_date) VALUES (2, ?)", self.mon)
        self.assertIn("PK_HabitLog", str(caught.exception))
        self.assertIn("already logged", db.friendly(caught.exception.__cause__ or caught.exception))


class Calendar(HabitsTest):
    def test_a_timed_habit_blocks_that_time_when_a_task_is_scheduled(self):
        habits.create_habit(self.conn, self.ali, "Deep work", WEEKDAYS, None, None, time(9), 480)  # 9:00 to 17:00
        deadline = datetime.combine(date.today() + timedelta(days=10), time(18))
        blocks = items.plan_task(self.conn, 2, deadline, 60, allow_split=True)
        self.assertTrue(blocks)
        habit_times = items.habit_blocks(self.conn, 2, deadline)
        self.assertTrue(habit_times)
        for start, end in blocks:
            for h_start, h_end in habit_times:
                self.assertFalse(start < h_end and end > h_start, f"{start}-{end} overlaps habit {h_start}-{h_end}")

    def test_an_untimed_habit_takes_no_calendar_time(self):
        until = datetime.combine(date.today() + timedelta(days=7), time(18))
        self.assertEqual({(s.hour, s.minute) for s, _ in items.habit_blocks(self.conn, 2, until)}, {(7, 0)})  # only Morning run


# ----- The Habits window

def visible_dialog(name):
    found = [w for w in QApplication.allWidgets() if w.objectName() == name and w.isVisible()]
    return found[-1] if found else None


def texts(table, header):
    c = next(c for c in range(table.columnCount()) if table.horizontalHeaderItem(c).text() == header)
    return [table.item(r, c).text() for r in range(table.rowCount())]


def select(table, text):
    table.selectRow(texts(table, "Habit").index(text))


@needs_db
class Screens(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.tw = main.TimeWise(self.conn)
        self.tw.start()
        self.tw.screen.emailEdit.setText("ali@example.com")
        self.tw.screen.passwordEdit.setText(PASSWORD)
        self.tw.screen.buttonBox.button(QDialogButtonBox.StandardButton.Ok).click()
        self.dashboard = self.tw.screen
        self.dashboard.habitsButton.click()
        self.w = self.tw.screen

    def tearDown(self):
        self.tw.close_all()

    def add_habit(self, name, *, days=None, target=0, unit="km", timed=False):
        self.w.addButton.click()
        dlg = visible_dialog("CreateHabit")
        dlg.nameEdit.setText(name)
        if days:
            dlg.repeatsCombo.setCurrentText("On chosen days")
            for check, on in zip(habits_screens.DAY_CHECKS, [d in days for d in range(1, 8)]):
                getattr(dlg, check).setChecked(on)
        dlg.targetSpin.setValue(target)
        dlg.targetUnitCombo.setCurrentText(unit)
        dlg.calendarCheck.setChecked(timed)
        return dlg

    def save(self, dlg):
        dlg.buttonBox.button(QDialogButtonBox.StandardButton.Save).click()

    def test_the_window_lists_the_users_habits_from_the_database(self):
        self.assertEqual(self.w.objectName(), "Habits")
        self.assertEqual(texts(self.w.habitsTable, "Habit"), ["Drink water", "Morning run", "Read"])
        self.assertEqual(texts(self.w.habitsTable, "Repeats")[1], "Mon, Wed, Fri")
        self.assertEqual(texts(self.w.habitsTable, "Time")[1], "7:00 to 7:30")
        self.assertEqual(texts(self.w.habitsTable, "Target")[1], "3 km")
        self.assertFalse(any(b.isEnabled() for b in (self.w.doneButton, self.w.undoButton, self.w.progressButton)))

    def test_create_validates_then_saves_and_shows_the_new_habit(self):
        dlg = self.add_habit("")
        self.save(dlg)
        self.assertTrue(dlg.isVisible())
        self.assertIn("name", dlg.messageLabel.text())
        dlg.nameEdit.setText("Stretch")
        dlg.repeatsCombo.setCurrentText("On chosen days")
        self.save(dlg)
        self.assertIn("at least one day", dlg.messageLabel.text())
        dlg.checkMon.setChecked(True)
        dlg.checkWed.setChecked(True)
        dlg.targetSpin.setValue(10)
        dlg.targetUnitCombo.setCurrentText("minutes")
        dlg.calendarCheck.setChecked(True)
        dlg.durationSpin.setValue(20)
        self.save(dlg)
        self.assertFalse(dlg.isVisible())
        self.assertIn("Stretch", texts(self.w.habitsTable, "Habit"))
        row = texts(self.w.habitsTable, "Habit").index("Stretch")
        self.assertEqual([texts(self.w.habitsTable, h)[row] for h in ("Repeats", "Time", "Target")],
                         ["Mon, Wed", "7:00 to 7:20", "10 minutes"])
        self.assertEqual(db.one(self.conn, "SELECT COUNT(*) AS n FROM dbo.HabitDay hd JOIN dbo.Habit h ON "
                                           "h.habit_id = hd.habit_id WHERE h.title = 'Stretch'").n, 2)

    def test_a_target_is_optional_and_the_time_fields_follow_the_checkbox(self):
        dlg = self.add_habit("Journal")
        self.assertFalse(dlg.startTimeEdit.isEnabled() or dlg.targetUnitCombo.isEnabled())
        self.assertFalse(dlg.checkMon.isEnabled())  # "Every day" needs no day picks
        dlg.calendarCheck.setChecked(True)
        self.assertTrue(dlg.startTimeEdit.isEnabled() and dlg.durationSpin.isEnabled())
        dlg.calendarCheck.setChecked(False)
        self.save(dlg)
        self.assertFalse(dlg.isVisible())
        row = texts(self.w.habitsTable, "Habit").index("Journal")
        self.assertEqual((texts(self.w.habitsTable, "Target")[row], texts(self.w.habitsTable, "Repeats")[row]),
                         ("-", "Daily"))

    def test_mark_done_log_yesterday_undo_and_the_streak(self):
        self.save(self.add_habit("Stretch"))
        select(self.w.habitsTable, "Stretch")
        row = lambda: texts(self.w.habitsTable, "Habit").index("Stretch")  # noqa: E731
        self.assertEqual(texts(self.w.habitsTable, "Today")[row()], "Not yet")
        self.assertTrue(self.w.doneButton.isEnabled() and self.w.yesterdayButton.isEnabled())
        self.assertFalse(self.w.undoButton.isEnabled())
        self.w.doneButton.click()
        select(self.w.habitsTable, "Stretch")
        self.assertEqual((texts(self.w.habitsTable, "Today")[row()], texts(self.w.habitsTable, "Streak")[row()]),
                         ("Done", "1 day"))
        self.assertFalse(self.w.doneButton.isEnabled())  # once a day only
        self.assertTrue(self.w.undoButton.isEnabled())
        self.w.yesterdayButton.click()
        select(self.w.habitsTable, "Stretch")
        self.assertEqual(texts(self.w.habitsTable, "Streak")[row()], "2 days")
        self.assertFalse(self.w.yesterdayButton.isEnabled())
        self.w.undoButton.click()  # undoes today first
        select(self.w.habitsTable, "Stretch")
        self.assertEqual((texts(self.w.habitsTable, "Today")[row()], texts(self.w.habitsTable, "Streak")[row()]),
                         ("Not yet", "1 day"))
        self.assertEqual(self.w.statusBar().currentMessage(), "Undid the log for today.")

    def test_a_greyed_out_button_says_why(self):
        self.w.habitsTable.selectRow(texts(self.w.habitsTable, "Habit").index("Read"))
        self.assertFalse(self.w.doneButton.isEnabled())
        self.assertIn("already done today", self.w.statusBar().currentMessage())

    def test_progress_dialog_shows_the_streaks_and_history(self):
        self.save(self.add_habit("Stretch"))
        select(self.w.habitsTable, "Stretch")
        self.w.doneButton.click()
        select(self.w.habitsTable, "Stretch")
        self.w.progressButton.click()
        dlg = visible_dialog("HabitProgress")
        self.assertEqual(dlg.windowTitle(), "Habit progress for Stretch")
        self.assertEqual((dlg.currentStreakValue.text(), dlg.bestStreakValue.text(), dlg.last30Value.text()),
                         ("1", "1", "100%"))
        self.assertEqual(dlg.historyTable.rowCount(), 1)
        self.assertEqual(dlg.historyTable.item(0, 3).text(), "Yes")
        self.assertIn("repeats on daily", dlg.infoLabel.text())

    def test_progress_before_any_log_has_no_rate(self):
        self.save(self.add_habit("Journal"))
        select(self.w.habitsTable, "Journal")
        self.w.progressButton.click()
        dlg = visible_dialog("HabitProgress")
        self.assertEqual((dlg.currentStreakValue.text(), dlg.last30Value.text()), ("0", "-"))
        self.assertEqual(dlg.historyTable.rowCount(), 0)

    def test_search_and_the_show_filter(self):
        self.w.searchEdit.setText("read")
        self.assertEqual(texts(self.w.habitsTable, "Habit"), ["Read"])
        self.w.searchEdit.setText("")
        self.w.showCombo.setCurrentText("Done today")
        self.assertTrue(set(texts(self.w.habitsTable, "Today")) <= {"Done"})
        self.w.showCombo.setCurrentText("Due today")
        self.assertNotIn("Rest day", texts(self.w.habitsTable, "Today"))

    def test_a_refused_log_shows_a_message_not_a_crash(self):
        self.save(self.add_habit("Stretch"))
        select(self.w.habitsTable, "Stretch")
        with patch.object(habits_screens.QMessageBox, "warning") as warning:
            with patch.object(habits, "log_done", side_effect=HabitError("'Stretch' is already logged for today.")):
                self.w.doneButton.click()
        self.assertIn("already logged", warning.call_args.args[2])

    def test_reopening_the_window_reads_the_database_again(self):
        habits.create_habit(self.conn, accounts.load_user(self.conn, 2), "Added elsewhere", ALL)
        self.assertNotIn("Added elsewhere", texts(self.w.habitsTable, "Habit"))
        self.dashboard.habitsButton.click()
        self.assertIn("Added elsewhere", texts(self.w.habitsTable, "Habit"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
