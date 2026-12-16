"""TimeWise: the desktop app. Every screen reads and saves through SQL Server.

Run it with: python app/main.py   (set up the database first: see README.md)

Sample logins (password TimeWise1! for all): admin@timewise.com (Admin), sara@example.com
(Power User), ali@example.com (General User).

This file opens the screens and moves between them. The rules and SQL live in accounts.py
(Module 1), items.py (Modules 2 and 3) and scheduler.py (where a task fits).
"""
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import QDate, QDateTime, Qt, QTime
from PyQt6.QtGui import QAction, QColor, QCursor
from PyQt6.QtWidgets import (QApplication, QDateTimeEdit, QDialog, QDialogButtonBox, QLabel, QMenu,
                             QMessageBox, QTableWidgetItem, QVBoxLayout)

sys.path.insert(0, str(Path(__file__).parent))
import accounts  # noqa: E402
import db  # noqa: E402
import items  # noqa: E402
from accounts import AccountError  # noqa: E402
from aiman_screens import AimanScreens  # noqa: E402
from items import ItemError  # noqa: E402
from theme import UI_DIR, apply_theme  # noqa: E402

TASK_COLOUR = QColor(69, 56, 94)
ERROR_STYLE = "color: #ff99a4;"
FIRST_HOUR, LAST_HOUR = 6, 22  # the Dashboard's rows: 6:00 to 22:00
DAY_CHECKS = ["monCheck", "tueCheck", "wedCheck", "thuCheck", "friCheck", "satCheck", "sunCheck"]  # weekday 1..7

# Menu items for the Power User and Admin screens, as (menu text, screen name).
# Aiman's code (aiman_screens.py) opens the screens. These lists decide who sees which item.
DELEGATION_ITEMS = [("Request access", "DelegateAccess"), ("Manage requests", "ManageRequests"),
                    ("My delegates", "MyDelegates")]
POWER_USER_ITEMS = [("Delegated calendar", "DelegatedCalendarView")]
ADMIN_ITEMS = [("Manage users", "AdminUsers"), ("Create Admin", "AdminCreateAdmin"),
               ("Working hours", "AdminWorkingHours"), ("Categories", "AdminCategories")]


def load(name, parent=None):
    widget = uic.loadUi(str(UI_DIR / f"{name}.ui"))
    if parent is not None:
        widget.setParent(parent, widget.windowFlags())  # its own window, centred over the one that opened it
    return widget


def add_message_label(dlg, text=""):
    """Adds a line of text above the buttons, for telling the user what went wrong or what to do next."""
    dlg.messageLabel = QLabel(text)
    dlg.messageLabel.setWordWrap(True)
    dlg.layout().insertWidget(dlg.layout().indexOf(dlg.buttonBox), dlg.messageLabel)


def say(label, text, error=False):
    label.setText(text)
    label.setStyleSheet(ERROR_STYLE if error else "")
    label.setVisible(bool(text))


def monday_of(day):
    return day - timedelta(days=day.weekday())


def hm(minutes):
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes % 60 else f"{minutes // 60}h"


def nice(moment):
    """Tue, 20 Oct, 6:00 PM"""
    return f"{moment:%a}, {moment.day} {moment:%b}, {moment:%I:%M %p}".replace(", 0", ", ")


def parse_time(text):
    """'8:00', '08:00', '8:00 AM', '5 PM' -> time, '' -> None. Raises AccountError if it can't be read."""
    text = text.strip().upper()
    if not text:
        return None
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            pass
    raise AccountError(f"'{text}' isn't a time. Write it like 9:00 or 5:30 PM.")


def to_py(qdatetime):
    return qdatetime.toPyDateTime().replace(second=0, microsecond=0)


class TimeWise:
    """Opens the screens and moves between them. `screen` is the window the user is looking at."""

    def __init__(self, conn=None):
        self.conn = conn
        self.user = None
        self.screen = None     # the login window, or the Dashboard or Habits
        self.dashboard = None
        self.monday = monday_of(date.today())
        self.windows = []      # every big window the user has open
        self.role_screens = None  # Aiman's screens, made fresh at each login

    def start(self):
        self.show_login()
        self.connected(self.screen)  # if the database can't be reached, the login screen says why

    def connected(self, dlg):
        """Opens the database connection if it isn't open yet. On failure, says why on `dlg`."""
        if self.conn is None:
            try:
                self.conn = db.connect()
            except db.DatabaseError as e:
                say(dlg.messageLabel, str(e), error=True)
                return False
        return True

    def close_all(self):
        for w in [*self.windows, self.screen]:
            if w is not None:
                for dlg in w.findChildren(QDialog):
                    dlg.close()
                w.close()
        self.windows, self.screen, self.dashboard = [], None, None

    # ----- helpers used everywhere

    def open_dialog(self, name, parent, on_ok=None):
        """Opens a pop-up over `parent`. Cancel or Close shuts it. OK or Save runs `on_ok`, or just shuts it."""
        dlg = load(name, parent)
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.buttonBox.accepted.connect(lambda: on_ok(dlg) if on_ok else dlg.close())
        dlg.open()
        return dlg

    @staticmethod
    def status(window, text):
        while not hasattr(window, "statusBar"):  # a pop-up has no bottom bar, so use the window behind it
            window = window.parentWidget()
        window.statusBar().showMessage(text, 6000)

    def not_built(self, window, what):
        self.status(window, f"{what} isn't built yet.")

    def wire_not_built(self, window, *widgets_or_actions):
        for w in widgets_or_actions:
            signal = w.triggered if isinstance(w, QAction) else w.clicked
            what = w.text().replace("&", "").replace("...", "")
            signal.connect(lambda _=False, what=what: self.not_built(window, what))

    # ----- Module 1, Accounts: Log in, Register, Verify email, Forgot password

    def show_login(self, message="", error=False):
        self.close_all()
        dlg = load("Login")
        add_message_label(dlg)
        say(dlg.messageLabel, message, error)
        dlg.emailEdit.clear()
        dlg.passwordEdit.clear()
        dlg.buttonBox.accepted.connect(lambda: self.log_in(dlg))
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.linksLabel.linkActivated.connect(lambda link: self.show_register() if link == "register" else self.show_reset())
        dlg.show()
        self.screen = dlg

    def log_in(self, dlg):
        if not self.connected(dlg):
            return
        try:
            self.user = accounts.log_in(self.conn, dlg.emailEdit.text(), dlg.passwordEdit.text())
        except AccountError as e:
            say(dlg.messageLabel, str(e), error=True)
            return
        self.role_screens = AimanScreens(host=self)
        dlg.close()
        self.monday = monday_of(date.today())
        self.show_dashboard()

    def show_register(self):
        self.screen.close()
        dlg = load("Register")
        add_message_label(dlg)
        for edit in (dlg.fullNameEdit, dlg.emailEdit, dlg.passwordEdit, dlg.confirmPasswordEdit):
            edit.clear()
        dlg.loginLinkLabel.linkActivated.connect(lambda _: self.show_login())
        dlg.buttonBox.rejected.connect(lambda: self.show_login())
        dlg.buttonBox.accepted.connect(lambda: self.register(dlg))
        dlg.show()
        self.screen = dlg

    def register(self, dlg):
        if not self.connected(dlg):
            return
        email = dlg.emailEdit.text()
        try:
            code = accounts.register(self.conn, dlg.fullNameEdit.text(), email,
                                     dlg.passwordEdit.text(), dlg.confirmPasswordEdit.text())
        except AccountError as e:
            say(dlg.messageLabel, str(e), error=True)
            return
        dlg.close()
        self.show_verify(accounts.clean_email(email), code)

    def show_verify(self, email, code):
        verify = load("VerifyEmail")
        add_message_label(verify)
        verify.introLabel.setText(f"We made a 6-digit code for {email}. It works for 15 minutes.")
        show_code = lambda c: verify.demoLabel.setText(f"TimeWise has no mail server, so your code is shown here: {c}")  # noqa: E731
        show_code(code)
        verify.codeEdit.clear()
        verify.buttonBox.rejected.connect(lambda: self.show_login())

        def resend():
            try:
                show_code(accounts.resend_code(self.conn, email))
            except AccountError as e:
                say(verify.messageLabel, str(e), error=True)

        verify.resendButton.clicked.connect(resend)

        def verified():
            try:
                accounts.verify_email(self.conn, email, verify.codeEdit.text())
            except AccountError as e:
                say(verify.messageLabel, str(e), error=True)
                return
            self.show_login(f"Your account is ready. Log in with {email}.")

        verify.buttonBox.accepted.connect(verified)
        verify.show()
        self.screen = verify

    def show_reset(self):
        self.screen.close()
        dlg = load("ForgotPassword")
        add_message_label(dlg)
        for edit in (dlg.emailEdit, dlg.resetCodeEdit, dlg.newPasswordEdit, dlg.confirmPasswordEdit):
            edit.clear()
        dlg.demoLabel.clear()

        def send_code():
            if not self.connected(dlg):
                return
            try:
                code = accounts.request_reset(self.conn, dlg.emailEdit.text())
            except AccountError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            say(dlg.messageLabel, "")
            dlg.demoLabel.setText(f"TimeWise has no mail server, so your reset code is shown here: {code}. "
                                  "It works for 15 minutes.")

        def reset():
            if not self.connected(dlg):
                return
            try:
                accounts.reset_password(self.conn, dlg.emailEdit.text(), dlg.resetCodeEdit.text(),
                                        dlg.newPasswordEdit.text(), dlg.confirmPasswordEdit.text())
            except AccountError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            self.show_login("Your password is changed. Log in with it now.")

        dlg.sendCodeButton.clicked.connect(send_code)
        dlg.buttonBox.rejected.connect(lambda: self.show_login())
        dlg.buttonBox.accepted.connect(reset)
        dlg.show()
        self.screen = dlg

    def log_out(self):
        self.user = None
        self.role_screens = None
        self.show_login()

    def add_window(self, window):
        window.actionLogOut.triggered.connect(self.log_out)
        window.actionExit.triggered.connect(self.close_all)
        self.windows.append(window)
        self.screen = window
        window.show()

    # ----- Module 2: the Dashboard's week, read from SQL Server

    def show_dashboard(self):
        w = load("Dashboard")
        self.dashboard = w
        w.welcomeLabel.setText(f"Welcome back, {self.user.first_name}")
        w.addEventButton.clicked.connect(lambda: self.open_event(w))
        w.actionNewEvent.triggered.connect(lambda: self.open_event(w))
        w.addTaskButton.clicked.connect(lambda: self.open_add_task(w))
        w.actionNewTask.triggered.connect(lambda: self.open_add_task(w))
        w.habitsButton.clicked.connect(self.show_habits)
        w.settingsButton.clicked.connect(lambda: self.open_settings(w))
        w.weekTable.cellDoubleClicked.connect(lambda row, col: self.open_cell(w, row, col))
        w.prevWeekButton.clicked.connect(lambda: self.go_to_week(self.monday - timedelta(days=7)))
        w.nextWeekButton.clicked.connect(lambda: self.go_to_week(self.monday + timedelta(days=7)))
        w.todayButton.clicked.connect(lambda: self.go_to_week(monday_of(date.today())))
        w.actionRefresh.triggered.connect(self.refresh)
        w.actionWeek.triggered.connect(self.refresh)
        w.viewCombo.setCurrentText("Week")
        self.wire_not_built(w, w.actionDay, w.actionMonth, w.actionAbout)
        w.viewCombo.activated.connect(lambda _: w.viewCombo.currentText() != "Week" and (
            self.not_built(w, f"{w.viewCombo.currentText()} view"), w.viewCombo.setCurrentText("Week")))
        self.add_role_menus(w)
        self.add_window(w)
        self.refresh()

    def go_to_week(self, monday):
        self.monday = monday
        self.refresh()

    def refresh(self):
        """Reads this week of the user's calendar from the database and draws it."""
        w = self.dashboard
        if w is None:
            return
        days = [self.monday + timedelta(days=n) for n in range(7)]
        w.weekLabel.setText(f"Week of {self.monday.day} {self.monday:%b %Y}")
        overloaded = {d: (booked, working) for d, booked, working in items.overloaded_days(self.conn, self.user.user_id, self.monday)}
        table = w.weekTable
        table.clear()
        table.setColumnCount(7)
        table.setRowCount(LAST_HOUR - FIRST_HOUR + 1)
        table.setHorizontalHeaderLabels([f"{d:%a} {d.day}" + (" (overloaded)" if d in overloaded else "") for d in days])
        table.setVerticalHeaderLabels([f"{h}:00" for h in range(FIRST_HOUR, LAST_HOUR + 1)])
        cells = {}
        for b in items.week(self.conn, self.user.user_id, self.monday):
            row = min(max(b.start_at.hour, FIRST_HOUR), LAST_HOUR) - FIRST_HOUR
            cells.setdefault((row, b.start_at.weekday()), []).append(b)
        for (row, col), blocks in cells.items():
            lines = [f"{'✓ ' if b.is_completed else ''}{b.start_at:%H:%M}-{b.end_at:%H:%M} {b.title}" for b in blocks]
            cell = QTableWidgetItem("\n".join(lines))
            first = blocks[0]
            cell.setBackground(TASK_COLOUR if first.item_type == "Task" else QColor(first.color or "#3a5a8a").darker(160))
            cell.setData(Qt.ItemDataRole.UserRole, [(b.item_id, b.item_type, b.title) for b in blocks])
            cell.setToolTip("\n".join(f"{b.item_type}: {line}" for b, line in zip(blocks, lines)))
            table.setItem(row, col, cell)
        table.resizeRowsToContents()
        if overloaded:
            d, (booked, working) = next(iter(overloaded.items()))
            say(w.overloadLabel, f"{d:%a} {d.day} {d:%b} is overloaded. It has {hm(booked)} booked "
                                 f"but only {hm(working)} of working time.", error=True)
        else:
            say(w.overloadLabel, "")
        self.fill_unbooked_menu(w)
        unread = db.one(self.conn, "SELECT COUNT(*) AS n FROM dbo.Notification WHERE recipient_id = ? AND is_read = 0",
                        self.user.user_id).n
        w.notificationsButton.setText(f"Notifications ({unread})")

    def fill_unbooked_menu(self, w):
        """A menu of tasks with no time to show on the calendar: Unscheduled or Missed."""
        if not hasattr(w, "unbookedMenu"):
            w.unbookedMenu = QMenu(w)
            w.menuBar().insertMenu(w.menuHelp.menuAction(), w.unbookedMenu)
        w.unbookedMenu.clear()
        tasks = items.unbooked_tasks(self.conn, self.user.user_id)
        w.unbookedMenu.setTitle(f"&Unscheduled tasks ({len(tasks)})")
        for item_id, title, status in tasks:
            w.unbookedMenu.addAction(f"{title} ({status})").triggered.connect(
                lambda _=False, i=item_id: self.open_task_details(w, i))
        if not tasks:
            w.unbookedMenu.addAction("Every task has its time booked.").setEnabled(False)

    def add_role_menus(self, w):
        """Everyone gets the Delegation menu. Power Users also get the Delegated calendar. Admins also get an Admin menu."""
        if self.user.is_admin:
            w.delegationButton.hide()  # an Admin can't be a Delegate (trg_NoAdminDelegate)
        delegation = QMenu(w)
        menu_items = DELEGATION_ITEMS + (POWER_USER_ITEMS if self.user.is_power_user else [])
        for text, screen in menu_items:
            delegation.addAction(text).triggered.connect(lambda _=False, s=screen: self.open_role_screen(w, s))
        w.delegationButton.setMenu(delegation)
        w.notificationsButton.clicked.connect(lambda: self.open_role_screen(w, "Notifications"))
        if self.user.is_admin:
            admin = QMenu("&Admin", w)
            for text, screen in ADMIN_ITEMS:
                admin.addAction(text).triggered.connect(lambda _=False, s=screen: self.open_role_screen(w, s))
            w.menuBar().insertMenu(w.menuHelp.menuAction(), admin)

    ADMIN_SCREENS = {screen for _, screen in ADMIN_ITEMS}
    POWER_SCREENS = {screen for _, screen in POWER_USER_ITEMS}

    def open_role_screen(self, window, screen):
        """Opens one of Aiman's screens, after checking again that this user's role allows it."""
        if (screen in self.ADMIN_SCREENS and not self.user.is_admin) or \
                (screen in self.POWER_SCREENS and not self.user.is_power_user):
            self.status(window, "Your role can't open that screen.")
            return None
        return self.role_screens.open_screen(screen, parent=window)

    def open_cell(self, w, row, col):
        cell = w.weekTable.item(row, col)
        if cell is None:
            return
        cell_items = cell.data(Qt.ItemDataRole.UserRole)
        if len(cell_items) == 1:
            self.open_item(w, *cell_items[0][:2])
            return
        menu = QMenu(w)
        for item_id, kind, title in cell_items:
            menu.addAction(f"{kind}: {title}").triggered.connect(
                lambda _=False, i=item_id, k=kind: self.open_item(w, i, k))
        menu.popup(QCursor.pos())

    def open_item(self, w, item_id, kind):
        return self.open_task_details(w, item_id) if kind == "Task" else self.open_event(w, item_id)

    def fill_categories(self, combo, selected=None):
        combo.clear()
        combo.addItem("(none)", None)
        for category_id, name, _ in items.categories(self.conn):
            combo.addItem(name, category_id)
        combo.setCurrentIndex(max(combo.findData(selected), 0))

    # ----- Module 2: Add / edit an Event

    def open_event(self, parent, item_id=None, owner_id=None):
        """Adds an event (to `owner_id`'s calendar, by default the user's own) or edits event `item_id`."""
        dlg = load("AddEditEvent", parent)
        add_message_label(dlg)
        dlg.repeatsCombo.removeItem(dlg.repeatsCombo.findText("Monthly"))  # the design stores weekdays only
        event = items.load_event(self.conn, item_id) if item_id else None
        owner_id = event.owner_id if event else owner_id or self.user.user_id
        self.fill_categories(dlg.categoryCombo, event.category_id if event else None)
        if event:
            dlg.setWindowTitle("Edit event")
            dlg.titleEdit.setText(event.title)
            dlg.dateEdit.setDate(QDate(event.day))
            dlg.startTimeEdit.setTime(QTime(event.start))
            dlg.endTimeEdit.setTime(QTime(event.end))
            dlg.locationEdit.setText(event.location)
            dlg.repeatsCombo.setCurrentIndex(2 if event.repeat_days else 0)
            for n, name in enumerate(DAY_CHECKS, start=1):
                getattr(dlg, name).setChecked(n in event.repeat_days)
            if event.until:
                dlg.untilDateEdit.setDate(QDate(event.until))
            dlg.recurrenceGroup.setEnabled(False)  # the pattern is fixed once made; edit one or all future
            dlg.applyGroup.setVisible(bool(event.repeat_days))
            dlg.onlyThisRadio.setChecked(True)
        else:
            dlg.setWindowTitle("Add event")
            dlg.titleEdit.clear()
            dlg.locationEdit.clear()
            first_day = date.today() if self.monday <= date.today() < self.monday + timedelta(7) else self.monday
            dlg.dateEdit.setDate(QDate(first_day))
            dlg.startTimeEdit.setTime(QTime(9, 0))
            dlg.endTimeEdit.setTime(QTime(10, 0))
            dlg.untilDateEdit.setDate(QDate(first_day + timedelta(days=28)))
            dlg.repeatsCombo.setCurrentIndex(0)
            for name in DAY_CHECKS:
                getattr(dlg, name).setChecked(False)
            dlg.applyGroup.hide()
            dlg.deleteButton.hide()

        def show_clashes():
            day = dlg.dateEdit.date().toPyDate()
            start = datetime.combine(day, dlg.startTimeEdit.time().toPyTime())
            end = datetime.combine(day, dlg.endTimeEdit.time().toPyTime())
            found = items.clashes(self.conn, owner_id, start, end, item_id) if start < end else []
            say(dlg.clashLabel, "" if not found else "This event overlaps " + ", ".join(
                f"'{t}' from {s:%H:%M} to {e:%H:%M}" for t, s, e in found) + ". You can still save it.")

        for signal in (dlg.dateEdit.dateChanged, dlg.startTimeEdit.timeChanged, dlg.endTimeEdit.timeChanged):
            signal.connect(show_clashes)
        show_clashes()

        def save():
            day = dlg.dateEdit.date().toPyDate()
            values = dict(title=dlg.titleEdit.text(), day=day, start=dlg.startTimeEdit.time().toPyTime(),
                          end=dlg.endTimeEdit.time().toPyTime(), location=dlg.locationEdit.text(),
                          category_id=dlg.categoryCombo.currentData())
            try:
                if event:
                    items.update_event(self.conn, self.user, item_id, future=dlg.futureRadio.isChecked(), **values)
                else:
                    repeat = dlg.repeatsCombo.currentText()
                    days = (set(range(1, 8)) if repeat == "Daily" else
                            {n for n, name in enumerate(DAY_CHECKS, 1) if getattr(dlg, name).isChecked()}
                            if repeat.startswith("Weekly") else None)
                    if days is not None and not days:
                        raise ItemError("Tick at least one weekday to repeat on.")
                    items.add_event(self.conn, self.user, owner_id, repeat_days=days,
                                    until=dlg.untilDateEdit.date().toPyDate() if days else None, **values)
            except ItemError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            dlg.close()
            self.refresh()
            self.status(parent, f"Saved '{values['title'].strip()}'.")

        def delete():
            future = dlg.applyGroup.isVisible() and dlg.futureRadio.isChecked()
            what = "this and all future events of the series" if future else f"'{event.title}'"
            if QMessageBox.question(dlg, "Delete event", f"Delete {what}?") != QMessageBox.StandardButton.Yes:
                return
            try:
                items.delete_item(self.conn, self.user, item_id, future=future)
            except ItemError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            dlg.close()
            self.refresh()

        dlg.buttonBox.accepted.connect(save)
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.deleteButton.clicked.connect(delete)
        dlg.open()
        return dlg

    # ----- Modules 2 and 3: Add a Task and auto-schedule it (the transaction screen)

    def open_add_task(self, parent, task=None):
        dlg = load("AddTask", parent)
        add_message_label(dlg)
        self.fill_categories(dlg.categoryCombo, task.category_id if task else None)
        if task:
            dlg.setWindowTitle("Edit task")
            dlg.titleEdit.setText(task.title)
            dlg.deadlineEdit.setDateTime(QDateTime(task.deadline))
            dlg.hoursSpin.setValue(task.duration_minutes // 60)
            dlg.minutesSpin.setValue(task.duration_minutes % 60)
            dlg.priorityCombo.setCurrentText(task.priority)
        else:
            dlg.setWindowTitle("Add task")
            dlg.titleEdit.clear()
            dlg.deadlineEdit.setDateTime(QDateTime(datetime.combine(date.today() + timedelta(days=2), time(17))))
            dlg.hoursSpin.setValue(1)
            dlg.minutesSpin.setValue(0)
            dlg.priorityCombo.setCurrentText("Medium")
        dlg.splitCheck.setChecked(True)
        dlg.task = task

        def request():
            return dict(title=dlg.titleEdit.text(), deadline=to_py(dlg.deadlineEdit.dateTime()),
                        duration_minutes=dlg.hoursSpin.value() * 60 + dlg.minutesSpin.value(),
                        priority=dlg.priorityCombo.currentText(), category_id=dlg.categoryCombo.currentData(),
                        item_id=task.item_id if task else None)

        def save_without_booking():
            """Save keeps an edited task's booked blocks, or saves a new task as Unscheduled."""
            r = request()
            keep = [(s, e) for _, s, e, done in task.blocks if not done] if task else []
            try:
                items.book_task(self.conn, self.user, self.owner_for(task), blocks=keep, **r)
            except ItemError as e:
                hint = " Use Auto-schedule to book it again." if task and keep else ""
                say(dlg.messageLabel, str(e) + hint, error=True)
                return
            dlg.close()
            self.refresh()
            self.status(parent, f"Saved '{r['title'].strip()}'" + ("." if keep or task else " as Unscheduled."))

        dlg.autoScheduleButton.clicked.connect(lambda: self.auto_schedule(dlg, parent, request(), dlg.splitCheck.isChecked()))
        dlg.buttonBox.accepted.connect(save_without_booking)
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.open()
        return dlg

    def owner_for(self, task):
        return task.owner_id if task else self.user.user_id

    def auto_schedule(self, task_dlg, parent, req, allow_split):
        """Plans where the task goes (nothing saved yet), then shows the result or No room."""
        owner_id = self.owner_for(task_dlg.task)
        try:
            items.check_task(req["title"], req["deadline"], req["duration_minutes"], req["priority"], items.now())
        except ItemError as e:
            say(task_dlg.messageLabel, str(e), error=True)
            return
        try:
            blocks = items.plan_task(self.conn, owner_id, req["deadline"], req["duration_minutes"], allow_split,
                                     item_id=req["item_id"])
        except ItemError as e:
            say(task_dlg.messageLabel, str(e), error=True)
            return
        task_dlg.hide()  # hidden, not closed, so "Change the deadline" brings back what the user typed
        if blocks:
            self.open_scheduling_result(parent, task_dlg, owner_id, req, allow_split, blocks)
        else:
            self.open_no_room(parent, task_dlg, owner_id, req)

    def book(self, dlg, parent, task_dlg, owner_id, req, blocks, show_error):
        """Runs the booking transaction. On failure nothing is saved and the error is shown."""
        try:
            items.book_task(self.conn, self.user, owner_id, blocks=blocks, **req)
        except ItemError as e:
            show_error(str(e))
            return False
        dlg.close()
        task_dlg.close()
        self.refresh()
        self.status(parent, f"Scheduled '{req['title'].strip()}' in {len(blocks)} time block"
                            f"{'s' if len(blocks) != 1 else ''}." if blocks else
                            f"Saved '{req['title'].strip()}' as Unscheduled.")
        return True

    def open_scheduling_result(self, parent, task_dlg, owner_id, req, allow_split, blocks):
        dlg = load("SchedulingResult", parent)
        dlg.blocks = blocks

        def show(blocks):
            dlg.blocks = blocks
            table = dlg.blocksTable
            table.setRowCount(len(blocks))
            for row, (s, e) in enumerate(blocks):
                for col, text in enumerate([str(row + 1), f"{s:%a} {s.day} {s:%b}", f"{s:%H:%M}", f"{e:%H:%M}",
                                            hm(int((e - s).total_seconds() // 60))]):
                    table.setItem(row, col, QTableWidgetItem(text))
            hours = hm(req["duration_minutes"])
            dlg.explainLabel.setText(f"TimeWise found one free gap of {hours} before the deadline." if len(blocks) == 1 else
                                     f"No single gap before the deadline fits {hours}, so TimeWise split the "
                                     f"task into {len(blocks)} time blocks.")
            say(dlg.conflictLabel, "The suggested time blocks don't overlap anything on your calendar. "
                                   "Nothing is saved until you confirm.")
            say(dlg.overloadLabel, "")

        def next_slot():
            later = items.plan_task(self.conn, owner_id, req["deadline"], req["duration_minutes"], allow_split,
                                    start=dlg.blocks[0][0] + timedelta(minutes=15), item_id=req["item_id"])
            if later:
                show(later)
            else:
                say(dlg.conflictLabel, "There is no later free time before the deadline.", error=True)

        def pick():
            chosen = self.pick_time(dlg, dlg.blocks[0][0])
            if chosen:
                left = items.remaining_minutes(self.conn, req["item_id"], req["duration_minutes"])
                show([(chosen, chosen + timedelta(minutes=left))])
                say(dlg.conflictLabel, "You picked this time. Confirm to save it: TimeWise checks for clashes "
                                       "inside the transaction.")

        show(blocks)
        dlg.nextSlotButton.clicked.connect(next_slot)
        dlg.pickTimeButton.clicked.connect(pick)
        dlg.confirmButton.clicked.connect(lambda: self.book(
            dlg, parent, task_dlg, owner_id, req, dlg.blocks, lambda m: say(dlg.conflictLabel, m, error=True)))
        dlg.buttonBox.rejected.connect(lambda: (dlg.close(), task_dlg.close()))
        dlg.open()
        return dlg

    def pick_time(self, parent, suggested):
        """A small pop-up for choosing a start time. Returns the datetime, or None if cancelled."""
        dlg = QDialog(parent)
        dlg.setObjectName("PickTime")
        dlg.setWindowTitle("Pick a time")
        layout = QVBoxLayout(dlg)
        layout.addWidget(QLabel("Start the task at:"))
        dlg.whenEdit = QDateTimeEdit(QDateTime(suggested))
        dlg.whenEdit.setDisplayFormat("ddd, d MMM yyyy HH:mm")
        dlg.whenEdit.setCalendarPopup(True)
        layout.addWidget(dlg.whenEdit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        dlg.buttonBox = buttons
        return to_py(dlg.whenEdit.dateTime()) if dlg.exec() == QDialog.DialogCode.Accepted else None

    def open_no_room(self, parent, task_dlg, owner_id, req):
        dlg = load("SchedulingNoRoom", parent)
        add_message_label(dlg)
        dlg.noRoomLabel.setText(f"'{req['title'].strip()}' doesn't fit before its deadline of {nice(req['deadline'])}, "
                                "even split into time blocks.")
        dlg.savedLabel.setText("Nothing is saved yet.")

        def chosen(_):
            if dlg.changeDeadlineRadio.isChecked():
                dlg.close()
                task_dlg.open()
                return
            blocks = []
            if dlg.pickTimeRadio.isChecked():
                start = self.pick_time(dlg, datetime.combine(date.today() + timedelta(days=1), time(9)))
                if start is None:
                    return
                left = items.remaining_minutes(self.conn, req["item_id"], req["duration_minutes"])
                blocks = [(start, start + timedelta(minutes=left))]
            self.book(dlg, parent, task_dlg, owner_id, req, blocks, lambda m: say(dlg.messageLabel, m, error=True))

        dlg.buttonBox.accepted.connect(lambda: chosen(dlg))
        dlg.buttonBox.rejected.connect(lambda: (dlg.close(), task_dlg.close()))
        dlg.open()
        return dlg

    # ----- Module 2: Task details

    def open_task_details(self, parent, item_id):
        dlg = load("TaskDetails", parent)
        add_message_label(dlg)

        def fill():
            task = dlg.task = items.load_task(self.conn, item_id)
            dlg.taskTitleLabel.setText(task.title)
            dlg.valueLabel.setText(task.status)
            dlg.valueLabel_2.setText(nice(task.deadline))
            dlg.valueLabel_3.setText(f"{task.priority}, {hm(task.duration_minutes)}")
            dlg.valueLabel_4.setText(task.category or "(none)")
            dlg.valueLabel_5.setText(task.created_by)
            dlg.valueLabel_6.setText(f"{task.last_edited_by} on {task.updated_at:%d %b at %H:%M} (UTC)"
                                     if task.last_edited_by else "Not edited")
            table = dlg.blocksTable
            table.setRowCount(len(task.blocks))
            for row, (no, s, e, done) in enumerate(task.blocks):
                for col, text in enumerate([str(no), f"{s:%a} {s.day} {s:%b}", f"{s:%H:%M}", f"{e:%H:%M}",
                                            "Yes" if done else "No"]):
                    table.setItem(row, col, QTableWidgetItem(text))
            clash = next((f"Block {no} now overlaps '{c[0]}' on {c[1]:%a} at {c[1]:%H:%M}."
                          for no, s, e, done in task.blocks if not done
                          for c in items.clashes(self.conn, task.owner_id, s, e, item_id)), "")
            say(dlg.clashLabel, clash, error=True)

        def act(change, done_text):
            try:
                change()
            except ItemError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            fill()
            say(dlg.messageLabel, done_text)
            self.refresh()

        def selected_block():
            row = dlg.blocksTable.currentRow()
            if row < 0:
                say(dlg.messageLabel, "Select a time block first.", error=True)
                return None
            return dlg.task.blocks[row][0]

        def on_block(change, done_text):
            no = selected_block()
            if no is not None:
                act(lambda: change(self.conn, self.user, item_id, no), done_text)

        def reschedule():
            """Books the unfinished part again: the task's own form goes straight to auto-schedule."""
            dlg.close()
            self.open_add_task(parent, dlg.task).autoScheduleButton.click()

        def delete():
            if QMessageBox.question(dlg, "Delete task", f"Delete '{dlg.task.title}' and its time blocks?") \
                    != QMessageBox.StandardButton.Yes:
                return
            try:
                items.delete_item(self.conn, self.user, item_id)
            except ItemError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            dlg.close()
            self.refresh()

        fill()
        dlg.markBlockDoneButton.clicked.connect(lambda: on_block(items.mark_done, "Block marked done."))
        dlg.splitBlockButton.clicked.connect(lambda: on_block(items.split_block, "Block split in two."))
        dlg.markTaskDoneButton.clicked.connect(lambda: act(lambda: items.mark_done(self.conn, self.user, item_id),
                                                           "Task marked done."))
        dlg.rescheduleButton.clicked.connect(reschedule)
        dlg.editButton.clicked.connect(lambda: (dlg.close(), self.open_add_task(parent, dlg.task)))
        dlg.deleteButton.clicked.connect(delete)
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.buttonBox.accepted.connect(dlg.close)
        dlg.open()
        return dlg

    # ----- Module 1: Personal settings

    def open_settings(self, parent):
        dlg = load("PersonalSettings", parent)
        add_message_label(dlg)
        own, default = accounts.own_settings(self.conn, self.user.user_id), accounts.defaults(self.conn)
        fields = [(dlg.workStartEdit, own.work_start, f"{default.work_start:%H:%M}"),
                  (dlg.workEndEdit, own.work_end, f"{default.work_end:%H:%M}")]
        for edit, value, placeholder in fields:
            edit.setText(f"{value:%H:%M}" if value else "")
            edit.setPlaceholderText(placeholder)
        dlg.bufferEdit.setText("" if own.buffer_minutes is None else str(own.buffer_minutes))
        dlg.bufferEdit.setPlaceholderText(f"{default.buffer_minutes} minutes")
        shown_days = default.days_off if own.days_off is None else own.days_off
        dlg.daysOffGroup.setChecked(own.days_off is not None)
        for n, name in enumerate(DAY_CHECKS, start=1):
            getattr(dlg, name).setChecked(n in shown_days)

        def reset():
            for edit in (dlg.workStartEdit, dlg.workEndEdit, dlg.bufferEdit):
                edit.clear()
            dlg.daysOffGroup.setChecked(False)
            for n, name in enumerate(DAY_CHECKS, start=1):
                getattr(dlg, name).setChecked(n in default.days_off)

        def save(_):
            try:
                text = dlg.bufferEdit.text().replace("minutes", "").replace("min", "").strip()
                if text and not text.isdigit():
                    raise AccountError("Write the buffer as a number of minutes, like 10.")
                days = ({n for n, name in enumerate(DAY_CHECKS, 1) if getattr(dlg, name).isChecked()}
                        if dlg.daysOffGroup.isChecked() else None)
                accounts.save_settings(self.conn, self.user.user_id, parse_time(dlg.workStartEdit.text()),
                                       parse_time(dlg.workEndEdit.text()), int(text) if text else None, days)
            except AccountError as e:
                say(dlg.messageLabel, str(e), error=True)
                return
            dlg.close()
            self.refresh()
            self.status(parent, "Settings saved. Auto-schedule uses them from now on.")

        dlg.resetButton.clicked.connect(reset)
        dlg.buttonBox.accepted.connect(lambda: save(dlg))
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.open()
        return dlg

    # ----- Module 4 (Aiman): Habits. Still the interim mock-up until her module lands.

    def show_habits(self):
        existing = next((w for w in self.windows if w.objectName() == "Habits"), None)
        if existing is not None:
            existing.raise_()
            existing.activateWindow()
            self.screen = existing
            return
        w = load("Habits")
        for trigger in (w.addButton.clicked, w.actionAddHabit.triggered):
            trigger.connect(lambda: self.open_dialog("CreateHabit", w))
        for trigger in (w.progressButton.clicked, w.actionViewProgress.triggered):
            trigger.connect(lambda: self.open_dialog("HabitProgress", w))
        self.wire_not_built(w, w.doneButton, w.yesterdayButton, w.undoButton, w.actionMarkDone,
                            w.actionLogYesterday, w.actionUndo, w.actionRefresh, w.actionAbout)
        w.showCombo.activated.connect(lambda _: self.not_built(w, "Filtering habits"))
        self.add_window(w)


def show_unexpected_error(kind, error, trace):
    """PyQt6 closes the app when a button's code raises an error nobody caught. This shows it instead."""
    sys.__excepthook__(kind, error, trace)
    text = db.friendly(error) if isinstance(error, db.pyodbc.Error) else str(error)
    QMessageBox.warning(QApplication.activeWindow(), "TimeWise", f"That didn't work: {text}")


def main():
    sys.excepthook = show_unexpected_error
    app = QApplication(sys.argv)
    app.setApplicationName("TimeWise")
    apply_theme(app)
    tw = TimeWise()
    tw.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
