"""The three Habits screens (Module 4) wired to SQL Server through habits.py.

main.py calls `wire` for the Habits window. `host` is the TimeWise object that holds the open
connection (`host.conn`) and the logged-in user (`host.user`); it opens the two pop-ups.
"""
from datetime import date, timedelta

from PyQt6.QtCore import QTime
from PyQt6.QtWidgets import QAbstractItemView, QMessageBox

import habits
from admin_screens import add_message_label, cell, header_columns, say, selected_id
from habits import HabitError

DAY_CHECKS = ["checkMon", "checkTue", "checkWed", "checkThu", "checkFri", "checkSat", "checkSun"]  # weekday 1..7
NO_TARGET = "None"


def warn(window, text):
    QMessageBox.warning(window, "TimeWise", text)


def wire(host, w):
    """Connects the Habits window's table, filters and buttons to the database."""
    table = w.habitsTable
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    columns = header_columns(table)
    shown = {}  # habit_id -> its HabitRow

    def reload():
        rows = habits.list_habits(host.conn, host.user, w.searchEdit.text(), w.showCombo.currentText())
        shown.clear()
        shown.update({r.habit_id: r for r in rows})
        table.setRowCount(0)
        for row, h in enumerate(rows):
            table.insertRow(row)
            texts = {"Habit": h.title, "Repeats": h.repeats, "Time": h.time, "Target": h.target,
                     "Streak": h.streak_text, "Today": h.today_text}
            for header, column in columns.items():
                table.setItem(row, column, cell(texts[header], h.habit_id if column == 0 else None))
        buttons()

    def chosen():
        habit_id = selected_id(table)
        return shown.get(habit_id)

    def buttons():
        h = chosen()
        for control, enabled in [
                ((w.doneButton, w.actionMarkDone), bool(h) and h.due_today and not h.done_today),
                ((w.yesterdayButton, w.actionLogYesterday), bool(h) and h.due_yesterday and not h.done_yesterday),
                ((w.undoButton, w.actionUndo), bool(h) and (h.done_today or h.done_yesterday)),
                ((w.progressButton, w.actionViewProgress), bool(h))]:
            for item in control:
                item.setEnabled(enabled)
        # A greyed-out button needs a reason, or it looks like a fault.
        if h is None:
            return
        if not h.due_today:
            host.status(w, f"'{h.title}' is a rest day today, so there is nothing to log. Streaks only count scheduled days.")
        elif h.done_today:
            host.status(w, f"'{h.title}' is already done today. Use Undo if you logged it by mistake.")

    def need_habit():
        h = chosen()
        if h is None:
            host.status(w, "Select a habit first.")
        return h

    def log(yesterday):
        h = need_habit()
        if h is None:
            return
        day = date.today() - timedelta(days=1) if yesterday else date.today()
        try:
            streak = habits.log_done(host.conn, host.user, h.habit_id, day)
        except HabitError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        host.status(w, f"'{h.title}' logged for {'yesterday' if yesterday else 'today'}. "
                       f"Streak: {streak} day{'' if streak == 1 else 's'}.")

    def undo():
        h = need_habit()
        if h is None:
            return
        try:
            day = habits.undo(host.conn, host.user, h.habit_id)
        except HabitError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        host.status(w, f"Undid the log for {'today' if day == date.today() else 'yesterday'}.")

    def show_progress():
        h = need_habit()
        if h is not None:
            open_progress(host, w, h.habit_id)

    def add_habit():
        open_create(host, w, on_saved=lambda title: (reload(), host.status(w, f"Habit '{title}' created.")))

    w.reload = reload
    w.searchEdit.textChanged.connect(lambda _: reload())
    w.showCombo.currentIndexChanged.connect(lambda _: reload())
    table.itemSelectionChanged.connect(buttons)
    table.cellDoubleClicked.connect(lambda *_: show_progress())
    w.addButton.clicked.connect(add_habit)
    w.actionAddHabit.triggered.connect(add_habit)
    w.doneButton.clicked.connect(lambda: log(False))
    w.actionMarkDone.triggered.connect(lambda: log(False))
    w.yesterdayButton.clicked.connect(lambda: log(True))
    w.actionLogYesterday.triggered.connect(lambda: log(True))
    w.undoButton.clicked.connect(undo)
    w.actionUndo.triggered.connect(undo)
    w.progressButton.clicked.connect(show_progress)
    w.actionViewProgress.triggered.connect(show_progress)
    w.actionRefresh.triggered.connect(reload)
    w.actionAbout.triggered.connect(lambda: QMessageBox.about(
        w, "About TimeWise", "TimeWise manages events, tasks, habits and delegated calendars."))
    reload()


# ----- Create habit

def open_create(host, parent, on_saved):
    dlg = host.open_dialog("CreateHabit", parent, on_ok=lambda d: save(d))
    add_message_label(dlg)
    dlg.repeatsCombo.removeItem(dlg.repeatsCombo.findText("Every week"))  # the design stores weekdays only
    dlg.nameEdit.clear()
    dlg.repeatsCombo.setCurrentIndex(0)  # Every day; the Designer file starts on "On chosen days"
    dlg.nameEdit.setPlaceholderText("For example: Morning run")
    dlg.targetSpin.setMinimum(0)
    dlg.targetSpin.setSpecialValueText(NO_TARGET)
    dlg.targetSpin.setValue(0)
    dlg.calendarCheck.setChecked(False)
    dlg.startTimeEdit.setTime(QTime(7, 0))
    dlg.durationSpin.setValue(30)
    for check in DAY_CHECKS:
        getattr(dlg, check).setChecked(False)

    def adjust():
        chosen_days = dlg.repeatsCombo.currentText() != "Every day"
        for check in DAY_CHECKS:
            getattr(dlg, check).setEnabled(chosen_days)
        has_target = dlg.targetSpin.value() > 0
        dlg.targetUnitCombo.setEnabled(has_target)
        timed = dlg.calendarCheck.isChecked()
        dlg.startTimeEdit.setEnabled(timed)
        dlg.durationSpin.setEnabled(timed)

    def days():
        if dlg.repeatsCombo.currentText() == "Every day":
            return set(range(1, 8))
        return {n for n, check in enumerate(DAY_CHECKS, start=1) if getattr(dlg, check).isChecked()}

    def save(_):
        amount = dlg.targetSpin.value() or None
        timed = dlg.calendarCheck.isChecked()
        try:
            habits.create_habit(host.conn, host.user, dlg.nameEdit.text(), days(), amount,
                                dlg.targetUnitCombo.currentText() if amount else None,
                                dlg.startTimeEdit.time().toPyTime() if timed else None,
                                dlg.durationSpin.value() if timed else None)
        except HabitError as e:
            say(dlg.messageLabel, str(e), error=True)
            return
        title = dlg.nameEdit.text().strip()
        dlg.close()
        on_saved(title)

    dlg.repeatsCombo.currentIndexChanged.connect(lambda _: adjust())
    dlg.targetSpin.valueChanged.connect(lambda _: adjust())
    dlg.calendarCheck.toggled.connect(lambda _: adjust())
    adjust()
    return dlg


# ----- Habit progress

def open_progress(host, parent, habit_id):
    dlg = host.open_dialog("HabitProgress", parent)
    try:
        p = habits.progress(host.conn, host.user, habit_id)
    except HabitError as e:
        dlg.close()
        warn(parent, str(e))
        return None
    dlg.setWindowTitle(f"Habit progress for {p.title}")
    dlg.infoLabel.setText(f"{p.title} repeats on {p.repeats.lower() if p.repeats == 'Daily' else p.repeats}. "
                          "Rest days don't break the streak.")
    dlg.currentStreakValue.setText(str(p.current))
    dlg.bestStreakValue.setText(str(p.best))
    dlg.last30Value.setText("-" if p.rate is None else f"{p.rate}%")
    dlg.last30Group.setToolTip("" if p.rate is None else f"{p.done} of {p.due} due days in the last 30 days")
    table = dlg.historyTable
    table.setRowCount(0)
    for row, (day, name, due, done) in enumerate(p.history):
        table.insertRow(row)
        for column, text in enumerate([f"{day:%d %b}", name, "Yes" if due else "Rest day", done]):
            table.setItem(row, column, cell(text))
    if not p.history:
        dlg.historyLabel.setText("History: nothing logged yet.")
    return dlg
