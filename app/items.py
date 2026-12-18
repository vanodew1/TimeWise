"""Modules 2 and 3: Events and Tasks on a calendar, and booking a Task into free time.

`book_task` is the transaction screen's business process: it saves the CalendarItem, the Task and
its TimeBlocks as one transaction. If any block clashes with the calendar or misses the deadline,
everything rolls back and nothing is saved.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pyodbc

import accounts
import db
from scheduler import find_blocks

PRIORITIES = ("Low", "Medium", "High")
MAX_REPEAT_DAYS = 366


class ItemError(Exception):
    """A change that can't be made. The message says why; nothing was saved."""


def now():
    """The current time, rounded up to the next 5 minutes so booked times look tidy."""
    t = datetime.now().replace(second=0, microsecond=0)
    return t + timedelta(minutes=-t.minute % 5)


def can_edit(conn, user, owner_id):
    """The owner can change their calendar, and so can a Delegate they approved with Edit permission."""
    if user.user_id == owner_id:
        return True
    return db.one(conn, """SELECT 1 FROM dbo.Delegation WHERE owner_id = ? AND delegate_id = ?
                           AND status = 'Approved' AND permission = 'Edit'""", owner_id, user.user_id) is not None


def check_can_edit(conn, user, owner_id):
    if not can_edit(conn, user, owner_id):
        raise ItemError("You don't have permission to change this calendar.")


def lock_delegation(cur, user, owner_id):
    """Inside a transaction: re-checks, with the Delegation row locked, that this Delegate still has
    approved Edit access, and returns its delegation_id. Returns None when the user is the owner.
    If the access ended in the meantime, the transaction stops here and nothing is saved."""
    if user.user_id == owner_id:
        return None
    delegation_id = cur.execute("""SELECT delegation_id FROM dbo.Delegation WITH (UPDLOCK, HOLDLOCK)
                                   WHERE owner_id = ? AND delegate_id = ? AND status = 'Approved'
                                   AND permission = 'Edit'""", owner_id, user.user_id).fetchval()
    if delegation_id is None:
        raise ItemError("Your Edit access to this calendar has ended. Nothing was saved.")
    return delegation_id


def notify_owner(cur, delegation_id, owner_id, kind, item_id):
    """Tells the owner about a change their Delegate made. Part of the same transaction as the change,
    so the owner is never told about something that was rolled back. The text is made from these ids."""
    if delegation_id is not None:
        cur.execute("""INSERT INTO dbo.Notification (recipient_id, type, item_id, delegation_id)
                       VALUES (?, ?, ?, ?)""", owner_id, kind, item_id, delegation_id)


def owner_of(conn, item_id):
    row = db.one(conn, "SELECT owner_id FROM dbo.CalendarItem WHERE item_id = ?", item_id)
    if row is None:
        raise ItemError("That item no longer exists.")
    return row.owner_id


def categories(conn):
    """Active categories as (category_id, name, color), for the category drop-downs."""
    return [tuple(r) for r in db.rows(conn, "SELECT category_id, name, color FROM dbo.Category "
                                            "WHERE is_active = 1 ORDER BY name")]


# ----- Reading the calendar

@dataclass
class TimeBlock:
    item_id: int
    block_no: int
    title: str
    item_type: str  # Event or Task
    start_at: datetime
    end_at: datetime
    is_completed: bool
    color: str


def week(conn, owner_id, monday):
    """Every Time block on the owner's calendar from `monday` for 7 days, in time order."""
    rows = db.rows(conn, """SELECT b.item_id, b.block_no, b.title, b.item_type, b.start_at, b.end_at,
                                   b.is_completed, c.color
                            FROM dbo.vw_CalendarBlocks AS b
                            LEFT JOIN dbo.Category AS c ON c.category_id = b.category_id
                            WHERE b.owner_id = ? AND b.start_at >= ? AND b.start_at < ?
                            ORDER BY b.start_at, b.item_id""",
                   owner_id, monday, monday + timedelta(days=7))
    return [TimeBlock(*r) for r in rows]


def overloaded_days(conn, owner_id, monday):
    """Days this week whose booked minutes are more than the owner's working minutes, as
    (day, booked_minutes, working_minutes). A day off has no working minutes."""
    rules = accounts.work_rules(conn, owner_id)
    working = (datetime.combine(date.min, rules.work_end) - datetime.combine(date.min, rules.work_start)).seconds // 60
    rows = db.rows(conn, """SELECT [day], minutes FROM dbo.vw_BlockMinutes
                            WHERE owner_id = ? AND [day] >= ? AND [day] < ? ORDER BY [day]""",
                   owner_id, monday, monday + timedelta(days=7))
    result = []
    for r in rows:
        day_working = 0 if r.day.isoweekday() in rules.days_off else working
        if r.minutes > day_working:
            result.append((r.day, int(r.minutes), day_working))
    return result


def clashes(conn, owner_id, start, end, ignore_item=None):
    """The owner's blocks that overlap start-end, as (title, start_at, end_at)."""
    return [tuple(r) for r in db.rows(conn, """
        SELECT ci.title, tb.start_at, tb.end_at FROM dbo.TimeBlock AS tb
        JOIN dbo.CalendarItem AS ci ON ci.item_id = tb.item_id
        WHERE ci.owner_id = ? AND tb.start_at < ? AND tb.end_at > ? AND tb.item_id <> ?
        ORDER BY tb.start_at""", owner_id, end, start, ignore_item or 0)]


# ----- Events

@dataclass
class EventData:
    item_id: int
    owner_id: int
    title: str
    day: date
    start: object  # time
    end: object
    location: str
    category_id: int
    series_id: int
    repeat_days: set  # weekday numbers of its series, empty if it doesn't repeat
    until: date


def load_event(conn, item_id):
    r = db.one(conn, """SELECT ci.item_id, ci.owner_id, ci.title, tb.start_at, tb.end_at, e.location,
                               ci.category_id, e.series_id, e.is_detached, s.end_date
                        FROM dbo.CalendarItem AS ci JOIN dbo.Event AS e ON e.item_id = ci.item_id
                        JOIN dbo.TimeBlock AS tb ON tb.item_id = ci.item_id AND tb.block_no = 1
                        LEFT JOIN dbo.EventSeries AS s ON s.series_id = e.series_id
                        WHERE ci.item_id = ?""", item_id)
    if r is None:
        raise ItemError("That event no longer exists.")
    days = ({d.day_id for d in db.rows(conn, "SELECT day_id FROM dbo.SeriesDay WHERE series_id = ?", r.series_id)}
            if r.series_id and not r.is_detached else set())
    return EventData(r.item_id, r.owner_id, r.title, r.start_at.date(), r.start_at.time(), r.end_at.time(),
                     r.location or "", r.category_id, r.series_id if days else None, days, r.end_date)


def check_event(title, start, end):
    if not title.strip():
        raise ItemError("Give the event a title.")
    if start >= end:
        raise ItemError("An event must end after it starts.")


def insert_event(cur, user, owner_id, title, day, start, end, location, category_id, series_id=None):
    item_id = cur.execute("""INSERT INTO dbo.CalendarItem (owner_id, created_by, category_id, title)
                             OUTPUT INSERTED.item_id VALUES (?, ?, ?, ?)""",
                          owner_id, user.user_id, category_id, title.strip()).fetchval()
    cur.execute("INSERT INTO dbo.Event (item_id, location, series_id) VALUES (?, ?, ?)",
                item_id, location.strip() or None, series_id)
    cur.execute("INSERT INTO dbo.TimeBlock (item_id, block_no, start_at, end_at) VALUES (?, 1, ?, ?)",
                item_id, datetime.combine(day, start), datetime.combine(day, end))
    return item_id


def add_event(conn, user, owner_id, title, day, start, end, location="", category_id=None,
              repeat_days=None, until=None):
    """Saves a new Event. With `repeat_days` (weekday numbers) it makes an EventSeries and one Event
    on each of those weekdays from `day` to `until`. Returns the first item_id."""
    check_can_edit(conn, user, owner_id)
    check_event(title, start, end)
    try:
        with db.transaction(conn) as cur:
            did = lock_delegation(cur, user, owner_id)
            if not repeat_days:
                item = insert_event(cur, user, owner_id, title, day, start, end, location, category_id)
                notify_owner(cur, did, owner_id, "ItemAdded", item)
                return item
            if until is None or until < day:
                raise ItemError("Choose an end date on or after the event's date.")
            if (until - day).days > MAX_REPEAT_DAYS:
                raise ItemError("A repeating event can run for at most a year.")
            series_id = cur.execute("""INSERT INTO dbo.EventSeries (start_date, end_date, start_time, end_time)
                                       OUTPUT INSERTED.series_id VALUES (?, ?, ?, ?)""",
                                    day, until, start, end).fetchval()
            for d in sorted(repeat_days):
                cur.execute("INSERT INTO dbo.SeriesDay (series_id, day_id) VALUES (?, ?)", series_id, d)
            first = None
            for n in range((until - day).days + 1):
                on = day + timedelta(days=n)
                if on.isoweekday() in repeat_days:
                    item = insert_event(cur, user, owner_id, title, on, start, end, location, category_id, series_id)
                    first = first or item
            if first is None:
                raise ItemError("None of the chosen weekdays falls between the date and the end date.")
            notify_owner(cur, did, owner_id, "ItemAdded", first)
            return first
    except pyodbc.Error as e:
        raise ItemError(db.friendly(e)) from e


def series_items_from(cur, item_id):
    """This event and the later, not-detached events of its series."""
    return [r.item_id for r in cur.execute("""
        SELECT e2.item_id FROM dbo.Event AS e1
        JOIN dbo.TimeBlock AS t1 ON t1.item_id = e1.item_id
        JOIN dbo.Event AS e2 ON e2.series_id = e1.series_id AND e2.is_detached = 0
        JOIN dbo.TimeBlock AS t2 ON t2.item_id = e2.item_id
        WHERE e1.item_id = ? AND t2.start_at >= t1.start_at""", item_id).fetchall()]


def update_event(conn, user, item_id, title, day, start, end, location="", category_id=None, future=False):
    """Changes an Event. `future` applies the title, place, category and times to this and every later
    event of its series; otherwise only this one changes, and it leaves its series (is_detached)."""
    owner_id = owner_of(conn, item_id)
    check_can_edit(conn, user, owner_id)
    check_event(title, start, end)
    try:
        with db.transaction(conn) as cur:
            did = lock_delegation(cur, user, owner_id)
            series_id = cur.execute("SELECT series_id FROM dbo.Event WHERE item_id = ?", item_id).fetchval()
            targets = series_items_from(cur, item_id) if future and series_id else [item_id]
            for target in targets:
                cur.execute("""UPDATE dbo.CalendarItem SET title = ?, category_id = ?, last_edited_by = ?,
                               updated_at = SYSUTCDATETIME() WHERE item_id = ?""",
                            title.strip(), category_id, user.user_id, target)
                cur.execute("UPDATE dbo.Event SET location = ? WHERE item_id = ?", location.strip() or None, target)
                on = day if target == item_id else cur.execute(
                    "SELECT CONVERT(date, start_at) FROM dbo.TimeBlock WHERE item_id = ? AND block_no = 1",
                    target).fetchval()
                cur.execute("UPDATE dbo.TimeBlock SET start_at = ?, end_at = ? WHERE item_id = ? AND block_no = 1",
                            datetime.combine(on, start), datetime.combine(on, end), target)
            if series_id and not future:
                cur.execute("UPDATE dbo.Event SET is_detached = 1 WHERE item_id = ?", item_id)
            elif series_id:
                cur.execute("UPDATE dbo.EventSeries SET start_time = ?, end_time = ? WHERE series_id = ?",
                            start, end, series_id)
            notify_owner(cur, did, owner_id, "ItemChanged", item_id)
    except pyodbc.Error as e:
        raise ItemError(db.friendly(e)) from e


@db.friendly_errors(ItemError)
def delete_item(conn, user, item_id, future=False):
    """Deletes an Event or a Task with its Time blocks. `future` also deletes the later events of the
    event's series, and ends the series the day before."""
    owner_id = owner_of(conn, item_id)
    check_can_edit(conn, user, owner_id)
    with db.transaction(conn) as cur:
        did = lock_delegation(cur, user, owner_id)
        notify_owner(cur, did, owner_id, "ItemDeleted", item_id)  # its item_id is cleared when the item goes
        series_id = cur.execute("SELECT series_id FROM dbo.Event WHERE item_id = ?", item_id).fetchval()
        targets = series_items_from(cur, item_id) if future and series_id else [item_id]
        if future and series_id:
            day = cur.execute("SELECT CONVERT(date, start_at) FROM dbo.TimeBlock WHERE item_id = ? AND block_no = 1",
                              item_id).fetchval()
        for target in targets:
            cur.execute("DELETE FROM dbo.CalendarItem WHERE item_id = ?", target)  # cascades to Event/Task/TimeBlock
        if series_id:
            if not cur.execute("SELECT COUNT(*) FROM dbo.Event WHERE series_id = ?", series_id).fetchval():
                cur.execute("DELETE FROM dbo.EventSeries WHERE series_id = ?", series_id)  # its last event is gone
            elif future:
                cur.execute("UPDATE dbo.EventSeries SET end_date = DATEADD(day, -1, ?) WHERE series_id = ?",
                            day, series_id)


# ----- Tasks

def habit_blocks(conn, owner_id, until):
    """The times the owner's active habits that have a set time take up, from today to `until`, as (start, end).
    A habit repeats on the weekdays in HabitDay, so each day it is due gets one block."""
    rows = db.rows(conn, """SELECT h.start_time, h.duration_minutes, d.day_id
                            FROM dbo.Habit AS h JOIN dbo.HabitDay AS d ON d.habit_id = h.habit_id
                            WHERE h.owner_id = ? AND h.is_active = 1 AND h.start_time IS NOT NULL""", owner_id)
    blocks, last = [], min(until.date(), date.today() + timedelta(days=MAX_REPEAT_DAYS))
    day = date.today()
    while day <= last:
        for r in rows:
            if r.day_id == day.isoweekday():
                start = datetime.combine(day, r.start_time)
                blocks.append((start, start + timedelta(minutes=r.duration_minutes)))
        day += timedelta(days=1)
    return blocks


def busy_blocks(conn, owner_id, ignore_item=None, until=None):
    """Every booked (start, end) on the owner's calendar, leaving out one item's unfinished blocks.
    With `until`, the owner's timed habits are included too, so a task is never booked over one."""
    habits = habit_blocks(conn, owner_id, until) if until else []
    return habits + [(r.start_at, r.end_at) for r in db.rows(conn, """
        SELECT tb.start_at, tb.end_at FROM dbo.TimeBlock AS tb
        JOIN dbo.CalendarItem AS ci ON ci.item_id = tb.item_id
        WHERE ci.owner_id = ? AND (tb.item_id <> ? OR tb.is_completed = 1)""", owner_id, ignore_item or 0)]


def check_task(title, deadline, duration_minutes, priority, start, booking=True):
    if not title.strip():
        raise ItemError("Give the task a title.")
    if duration_minutes <= 0:
        raise ItemError("A task needs a duration of more than 0 minutes.")
    if priority not in PRIORITIES:
        raise ItemError("Choose Low, Medium or High priority.")
    if booking and deadline <= start:
        raise ItemError("The deadline has already passed. Choose a later one.")


def remaining_minutes(conn, item_id, duration_minutes):
    """How much of a task still needs booking: its duration minus its finished blocks."""
    if item_id is None:
        return duration_minutes
    done = db.one(conn, """SELECT COALESCE(SUM(DATEDIFF(minute, start_at, end_at)), 0) AS m
                           FROM dbo.TimeBlock WHERE item_id = ? AND is_completed = 1""", item_id).m
    return duration_minutes - done


def plan_task(conn, owner_id, deadline, duration_minutes, allow_split, start=None, item_id=None):
    """Auto-schedule: where the Task would go on the owner's calendar, or None if it doesn't fit.
    Nothing is saved. `item_id` re-plans an existing task, keeping its finished blocks."""
    left = remaining_minutes(conn, item_id, duration_minutes)
    if left <= 0:
        raise ItemError("The finished time blocks already cover this task's duration. Nothing is left to book.")
    rules = accounts.work_rules(conn, owner_id)
    return find_blocks(now=start or now(), deadline=deadline, duration_minutes=left,
                       busy=busy_blocks(conn, owner_id, item_id, until=deadline),
                       work_hours=(rules.work_start, rules.work_end), days_off=rules.days_off,
                       buffer_minutes=rules.buffer_minutes, allow_split=allow_split)


def book_task(conn, user, owner_id, title, deadline, duration_minutes, priority, category_id, blocks,
              item_id=None):
    """THE TRANSACTION. Saves a Task and its Time blocks as one unit and returns its item_id.

    1. BEGIN TRANSACTION. When a Delegate books it, re-check their Edit access, with the Delegation locked
    2. INSERT CalendarItem and Task (or UPDATE them, and DELETE the unfinished blocks, when re-booking)
    3. For each block: check, with the calendar locked, that it ends by the deadline and overlaps
       nothing else of the owner's; then INSERT the TimeBlock
    4. When a Delegate booked it, INSERT a Notification for the owner
    5. COMMIT. If any step fails: ROLLBACK, and the calendar is exactly as it was.

    `blocks` is a list of (start, end); empty saves the task as Unscheduled.
    """
    check_can_edit(conn, user, owner_id)
    started = now() - timedelta(minutes=5)
    check_task(title, deadline, duration_minutes, priority, started, booking=bool(blocks) or item_id is None)
    booked = sum((end - start for start, end in blocks), timedelta())
    if blocks and booked != timedelta(minutes=remaining_minutes(conn, item_id, duration_minutes)):
        raise ItemError("The time blocks don't add up to the task's duration. Nothing was saved.")
    if any(start < started for start, _ in blocks):
        raise ItemError("A time block can't start in the past. Nothing was saved.")
    try:
        with db.transaction(conn) as cur:
            did = lock_delegation(cur, user, owner_id)  # a Delegate's Edit access is checked again, inside the transaction
            adding = item_id is None
            if item_id is None:
                item_id = cur.execute("""INSERT INTO dbo.CalendarItem (owner_id, created_by, category_id, title)
                                         OUTPUT INSERTED.item_id VALUES (?, ?, ?, ?)""",
                                      owner_id, user.user_id, category_id, title.strip()).fetchval()
                cur.execute("""INSERT INTO dbo.Task (item_id, deadline, duration_minutes, priority)
                               VALUES (?, ?, ?, ?)""", item_id, deadline, duration_minutes, priority)
            else:
                cur.execute("""UPDATE dbo.CalendarItem SET title = ?, category_id = ?, last_edited_by = ?,
                               updated_at = SYSUTCDATETIME() WHERE item_id = ?""",
                            title.strip(), category_id, user.user_id, item_id)
                cur.execute("UPDATE dbo.Task SET deadline = ?, duration_minutes = ?, priority = ? WHERE item_id = ?",
                            deadline, duration_minutes, priority, item_id)
                cur.execute("DELETE FROM dbo.TimeBlock WHERE item_id = ? AND is_completed = 0", item_id)
            next_no = cur.execute("SELECT COALESCE(MAX(block_no), 0) FROM dbo.TimeBlock WHERE item_id = ?",
                                  item_id).fetchval()
            for n, (start, end) in enumerate(sorted(blocks), start=next_no + 1):
                if end > deadline:
                    raise ItemError(f"Block {n} ends after the deadline. Nothing was saved.")
                clash = cur.execute("""
                    SELECT TOP 1 ci.title, tb.start_at FROM dbo.TimeBlock AS tb WITH (UPDLOCK, HOLDLOCK)
                    JOIN dbo.CalendarItem AS ci ON ci.item_id = tb.item_id
                    WHERE ci.owner_id = ? AND tb.start_at < ? AND tb.end_at > ?""",
                                    owner_id, end, start).fetchone()
                if clash:  # this task's unfinished blocks were deleted above, so any overlap is a real clash
                    raise ItemError(f"Block {n} overlaps '{clash.title}' at {clash.start_at:%a %H:%M}. "
                                    "The transaction was rolled back and nothing was saved.")
                cur.execute("INSERT INTO dbo.TimeBlock (item_id, block_no, start_at, end_at) VALUES (?, ?, ?, ?)",
                            item_id, n, start, end)
            notify_owner(cur, did, owner_id, "ItemAdded" if adding else "ItemChanged", item_id)
            return item_id
    except pyodbc.Error as e:
        raise ItemError(db.friendly(e) + " The transaction was rolled back.") from e


def unbooked_tasks(conn, owner_id):
    """Tasks with no Time blocks left to do: Unscheduled ones, and Missed ones that never finished.
    The week view can't show them, so the Dashboard lists them in a menu. Returns (item_id, title, status)."""
    rows = db.rows(conn, """SELECT ci.item_id, ci.title, p.deadline, p.blocks, p.blocks_done
                            FROM dbo.CalendarItem AS ci JOIN dbo.vw_TaskProgress AS p ON p.item_id = ci.item_id
                            WHERE ci.owner_id = ? AND (p.blocks = 0 OR (p.blocks_done < p.blocks AND p.deadline < ?))
                            ORDER BY p.deadline""", owner_id, datetime.now())
    return [(r.item_id, r.title, task_status(r.blocks, r.blocks_done, r.deadline, datetime.now())) for r in rows]


@dataclass
class TaskData:
    item_id: int
    owner_id: int
    title: str
    status: str
    deadline: datetime
    duration_minutes: int
    priority: str
    category_id: int
    category: str
    created_by: str
    last_edited_by: str
    updated_at: datetime
    blocks: list  # (block_no, start_at, end_at, is_completed)


def task_status(blocks, blocks_done, deadline, at):
    """Unscheduled, Scheduled, Completed or Missed: worked out, never stored (see vw_TaskProgress)."""
    if blocks and blocks == blocks_done:
        return "Completed"
    if deadline < at:
        return "Missed"
    return "Scheduled" if blocks else "Unscheduled"


def load_task(conn, item_id):
    r = db.one(conn, """SELECT ci.item_id, ci.owner_id, ci.title, t.deadline, t.duration_minutes, t.priority,
                               ci.category_id, c.name AS category, cb.full_name AS created_by,
                               eb.full_name AS edited_by, ci.updated_at, p.blocks, p.blocks_done
                        FROM dbo.CalendarItem AS ci JOIN dbo.Task AS t ON t.item_id = ci.item_id
                        JOIN dbo.vw_TaskProgress AS p ON p.item_id = ci.item_id
                        JOIN dbo.AppUser AS cb ON cb.user_id = ci.created_by
                        LEFT JOIN dbo.AppUser AS eb ON eb.user_id = ci.last_edited_by
                        LEFT JOIN dbo.Category AS c ON c.category_id = ci.category_id
                        WHERE ci.item_id = ?""", item_id)
    if r is None:
        raise ItemError("That task no longer exists.")
    blocks = [tuple(b) for b in db.rows(conn, """SELECT block_no, start_at, end_at, is_completed
                                                FROM dbo.TimeBlock WHERE item_id = ? ORDER BY start_at""", item_id)]
    return TaskData(r.item_id, r.owner_id, r.title, task_status(r.blocks, r.blocks_done, r.deadline, datetime.now()),
                    r.deadline, r.duration_minutes, r.priority, r.category_id, r.category, r.created_by,
                    r.edited_by, r.updated_at, blocks)


@db.friendly_errors(ItemError)
def mark_done(conn, user, item_id, block_no=None):
    """Marks one Time block done, or every block of the task when block_no is None."""
    check_can_edit(conn, user, owner_of(conn, item_id))
    if block_no is None and not db.one(conn, "SELECT 1 FROM dbo.TimeBlock WHERE item_id = ?", item_id):
        raise ItemError("Book the task into time blocks before marking it done.")
    owner_id = owner_of(conn, item_id)
    with db.transaction(conn) as cur:
        did = lock_delegation(cur, user, owner_id)
        cur.execute("UPDATE dbo.TimeBlock SET is_completed = 1 WHERE item_id = ? AND (? IS NULL OR block_no = ?)",
                    item_id, block_no, block_no)
        cur.execute("UPDATE dbo.CalendarItem SET last_edited_by = ?, updated_at = SYSUTCDATETIME() WHERE item_id = ?",
                    user.user_id, item_id)
        notify_owner(cur, did, owner_id, "ItemChanged", item_id)


@db.friendly_errors(ItemError)
def split_block(conn, user, item_id, block_no):
    """Splits a Time block into two halves, each at least 30 minutes long."""
    owner_id = owner_of(conn, item_id)
    check_can_edit(conn, user, owner_id)
    with db.transaction(conn) as cur:
        did = lock_delegation(cur, user, owner_id)
        b = cur.execute("SELECT start_at, end_at, is_completed FROM dbo.TimeBlock WITH (UPDLOCK) "
                        "WHERE item_id = ? AND block_no = ?", item_id, block_no).fetchone()
        if b is None:
            raise ItemError("That time block no longer exists.")
        half = (b.end_at - b.start_at) / 2
        half -= timedelta(minutes=half.seconds // 60 % 5, seconds=half.seconds % 60)
        if half < timedelta(minutes=30):
            raise ItemError("A block must be at least an hour long to split it into two 30-minute blocks.")
        middle = b.start_at + half
        cur.execute("UPDATE dbo.TimeBlock SET end_at = ? WHERE item_id = ? AND block_no = ?", middle, item_id, block_no)
        next_no = cur.execute("SELECT MAX(block_no) + 1 FROM dbo.TimeBlock WHERE item_id = ?", item_id).fetchval()
        cur.execute("INSERT INTO dbo.TimeBlock (item_id, block_no, start_at, end_at, is_completed) VALUES (?, ?, ?, ?, ?)",
                    item_id, next_no, middle, b.end_at, b.is_completed)
        notify_owner(cur, did, owner_id, "ItemChanged", item_id)
