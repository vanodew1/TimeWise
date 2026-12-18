"""Module 4, Habits: create a habit, log it done, undo, and see streaks and progress.

Every function takes an open connection (db.connect()) and the logged-in `user`, and reads or saves
through SQL. A habit repeats on the weekdays in HabitDay (all seven for a daily one), and HabitLog
holds one row for each day it was done. Streaks and completion rates are worked out from those rows
each time, and never stored.

A problem the user can fix raises HabitError with the message to show them, and nothing is saved.
"""
from dataclasses import dataclass
from datetime import date, time, timedelta

import db

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # weekday 1..7, like the Weekday table
WINDOW_DAYS = 30   # the completion rate and the history look at the last 30 days
SHOW_FILTERS = ("All habits", "Due today", "Done today")


class HabitError(Exception):
    """A change that can't be made. The message says why; nothing was saved."""


# ----- Rules that need no database

def repeats_text(days):
    """'Daily' for all seven weekdays, otherwise 'Mon, Wed, Fri'."""
    return "Daily" if set(days) == set(range(1, 8)) else ", ".join(DAY_NAMES[d - 1] for d in sorted(days))


def due_between(days, start, end):
    """The days from `start` to `end` on which the habit is due, newest first."""
    found, day = [], end
    while day >= start:
        if day.isoweekday() in days:
            found.append(day)
        day -= timedelta(days=1)
    return found


def streaks(days, logged, today):
    """(current, best) streak: how many scheduled days in a row were logged.

    Rest days don't count and don't break it. If today is due but not logged yet, the streak still
    stands on the days before it. `best` looks at every due day from the first log up to today.
    """
    days, logged = set(days), set(logged)
    if not days or not logged:
        return 0, 0
    due = []  # due days from the first log to today, oldest first
    day = min(logged)
    while day <= today:
        if day.isoweekday() in days:
            due.append(day)
        day += timedelta(days=1)
    current = best = run = 0
    for d in due:
        run = run + 1 if d in logged else 0
        best = max(best, run)
    # the run that ends at the latest due day, ignoring today if it hasn't been logged yet
    ending = list(due)
    if ending and ending[-1] == today and today not in logged:
        ending.pop()
    for d in reversed(ending):
        if d not in logged:
            break
        current += 1
    return current, best


def completion(days, logged, today):
    """(done, due) over the last 30 days. The window starts at the first log, so a new habit isn't
    marked down for days before it began, and today only counts once it is logged."""
    days, logged = set(days), set(logged)
    if not days or not logged:
        return 0, 0
    start = max(today - timedelta(days=WINDOW_DAYS - 1), min(logged))
    due = [d for d in due_between(days, start, today) if d != today or d in logged]
    return sum(1 for d in due if d in logged), len(due)


def window_start(logged, today):
    return max(today - timedelta(days=WINDOW_DAYS - 1), min(logged)) if logged else today


# ----- Reading

@dataclass
class HabitRow:
    habit_id: int
    title: str
    repeats: str
    time: str       # '7:00 to 7:30', or '-' when it isn't on the calendar
    target: str     # '3 km', or '-'
    streak: int
    due_today: bool
    done_today: bool
    due_yesterday: bool
    done_yesterday: bool

    @property
    def streak_text(self):
        return f"{self.streak} day{'' if self.streak == 1 else 's'}"

    @property
    def today_text(self):
        return "Done" if self.done_today else ("Not yet" if self.due_today else "Rest day")


def clock(t):
    return f"{t.hour}:{t.minute:02d}"


def load_days_and_logs(conn, habit_ids):
    """({habit_id: set of weekdays}, {habit_id: set of logged dates}) for these habits."""
    days, logs = {h: set() for h in habit_ids}, {h: set() for h in habit_ids}
    if not habit_ids:
        return days, logs
    marks = ",".join("?" * len(habit_ids))
    for r in db.rows(conn, f"SELECT habit_id, day_id FROM dbo.HabitDay WHERE habit_id IN ({marks})", *habit_ids):
        days[r.habit_id].add(r.day_id)
    for r in db.rows(conn, f"SELECT habit_id, log_date FROM dbo.HabitLog WHERE habit_id IN ({marks})", *habit_ids):
        logs[r.habit_id].add(r.log_date)
    return days, logs


def list_habits(conn, user, search="", show="All habits", today=None):
    """The user's active habits, with their streak and whether each is due or done today."""
    today = today or date.today()
    yesterday = today - timedelta(days=1)
    habits = db.rows(conn, """SELECT habit_id, title, target_amount, target_unit, start_time, duration_minutes
                              FROM dbo.Habit WHERE owner_id = ? AND is_active = 1 ORDER BY title, habit_id""",
                     user.user_id)
    days, logs = load_days_and_logs(conn, [h.habit_id for h in habits])
    rows = []
    for h in habits:
        d, done = days[h.habit_id], logs[h.habit_id]
        end = (h.start_time.hour * 60 + h.start_time.minute + h.duration_minutes) if h.start_time else None
        rows.append(HabitRow(
            h.habit_id, h.title, repeats_text(d),
            f"{clock(h.start_time)} to {clock(time(end // 60 % 24, end % 60))}" if h.start_time else "-",
            f"{h.target_amount} {h.target_unit}" if h.target_amount else "-",
            streaks(d, done, today)[0], today.isoweekday() in d, today in done,
            yesterday.isoweekday() in d, yesterday in done))
    needle = search.strip().lower()
    rows = [r for r in rows if needle in r.title.lower()]
    if show == "Due today":
        rows = [r for r in rows if r.due_today]
    elif show == "Done today":
        rows = [r for r in rows if r.done_today]
    return rows


def own_habit(cur, user, habit_id):
    """The user's own active habit row, or an error. A habit can't be read or changed by anyone else."""
    row = cur.execute("SELECT habit_id, title, owner_id, is_active FROM dbo.Habit WHERE habit_id = ?",
                      habit_id).fetchone()
    if row is None or row.owner_id != user.user_id or not row.is_active:
        raise HabitError("That isn't one of your habits.")
    return row


@dataclass
class Progress:
    title: str
    repeats: str
    current: int
    best: int
    rate: object          # whole percent over the last 30 days, or None before the first log
    done: int
    due: int
    history: list         # (date, 'Mon', due?, 'Yes' | 'No' | '-'), newest first


def progress(conn, user, habit_id, today=None):
    """Current and best streak, the last-30-days completion rate and a day-by-day history."""
    today = today or date.today()
    habit = own_habit(conn.cursor(), user, habit_id)
    days, logs = load_days_and_logs(conn, [habit_id])
    days, logged = days[habit_id], logs[habit_id]
    current, best = streaks(days, logged, today)
    done, due = completion(days, logged, today)
    history = []
    if logged:
        day = today
        while day >= window_start(logged, today):
            is_due = day.isoweekday() in days
            history.append((day, DAY_NAMES[day.isoweekday() - 1], is_due,
                            "Yes" if day in logged else ("No" if is_due and day != today else "-")))
            day -= timedelta(days=1)
    return Progress(habit.title, repeats_text(days), current, best, round(100 * done / due) if due else None,
                    done, due, history)


# ----- Saving

def check_habit(title, days, target_amount, target_unit, start_time, duration_minutes):
    if not title.strip():
        raise HabitError("Give the habit a name.")
    if len(title.strip()) > 200:
        raise HabitError("Use a shorter habit name (up to 200 characters).")
    if not days or not set(days) <= set(range(1, 8)):
        raise HabitError("Choose at least one day for the habit.")
    if (target_amount is None) != (not target_unit):
        raise HabitError("Give the target both an amount and a unit, or leave both blank.")
    if target_amount is not None and not 0 < target_amount <= 999:
        raise HabitError("The target must be between 1 and 999.")
    if target_unit and len(target_unit.strip()) > 50:
        raise HabitError("Use a shorter unit (up to 50 characters).")
    if (start_time is None) != (duration_minutes is None):
        raise HabitError("Give the habit both a start time and a duration, or neither.")
    if duration_minutes is not None:
        if duration_minutes <= 0:
            raise HabitError("The duration must be more than 0 minutes.")
        if start_time.hour * 60 + start_time.minute + duration_minutes > 24 * 60:
            raise HabitError("The habit must finish before midnight.")


@db.friendly_errors(HabitError)
def create_habit(conn, user, title, days, target_amount=None, target_unit=None, start_time=None,
                 duration_minutes=None):
    """Saves a habit and the weekdays it repeats on, together or not at all. Returns its habit_id."""
    target_unit = (target_unit or "").strip() or None
    check_habit(title, days, target_amount, target_unit, start_time, duration_minutes)
    with db.transaction(conn) as cur:
        if cur.execute("""SELECT 1 FROM dbo.Habit WITH (UPDLOCK, HOLDLOCK)
                          WHERE owner_id = ? AND is_active = 1 AND title = ?""", user.user_id, title.strip()).fetchone():
            raise HabitError(f"You already have a habit called '{title.strip()}'.")
        habit_id = cur.execute("""INSERT INTO dbo.Habit (owner_id, title, target_amount, target_unit, start_time,
                                                         duration_minutes)
                                  OUTPUT INSERTED.habit_id VALUES (?, ?, ?, ?, ?, ?)""",
                               user.user_id, title.strip(), target_amount, target_unit, start_time,
                               duration_minutes).fetchval()
        for day in sorted(set(days)):
            cur.execute("INSERT INTO dbo.HabitDay (habit_id, day_id) VALUES (?, ?)", habit_id, day)
        return habit_id


@db.friendly_errors(HabitError)
def log_done(conn, user, habit_id, day=None, today=None):
    """Logs the habit as done today (the default) or yesterday. Only a day it is due can be logged,
    and only once. Returns the new current streak."""
    today = today or date.today()
    day = day or today
    if day not in (today, today - timedelta(days=1)):
        raise HabitError("You can log today or yesterday only.")
    with db.transaction(conn) as cur:
        habit = own_habit(cur, user, habit_id)
        due = {r.day_id for r in cur.execute("SELECT day_id FROM dbo.HabitDay WHERE habit_id = ?", habit_id).fetchall()}
        if day.isoweekday() not in due:
            raise HabitError(f"'{habit.title}' isn't due on {day:%A} ({repeats_text(due)}), so there is nothing to log.")
        if cur.execute("SELECT 1 FROM dbo.HabitLog WITH (UPDLOCK, HOLDLOCK) WHERE habit_id = ? AND log_date = ?",
                       habit_id, day).fetchone():
            raise HabitError(f"'{habit.title}' is already logged for {'today' if day == today else 'yesterday'}.")
        cur.execute("INSERT INTO dbo.HabitLog (habit_id, log_date) VALUES (?, ?)", habit_id, day)
    return progress(conn, user, habit_id, today).current


@db.friendly_errors(HabitError)
def undo(conn, user, habit_id, today=None):
    """Removes today's log, or yesterday's if today has none. Older logs are history and stay.
    Returns the day that was undone."""
    today = today or date.today()
    with db.transaction(conn) as cur:
        habit = own_habit(cur, user, habit_id)
        for day in (today, today - timedelta(days=1)):
            if cur.execute("DELETE FROM dbo.HabitLog WHERE habit_id = ? AND log_date = ?", habit_id, day).rowcount:
                return day
    raise HabitError(f"'{habit.title}' has no log from today or yesterday to undo.")
