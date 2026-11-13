"""TimeWise for the interim demo: all 24 screens joined into one app you can click through.

Run it with: python app/main.py

Log in as ali@example.com (General User), sara@example.com (Power User) or admin@timewise.com
(Admin). Any password works. Everything shown is sample data, and nothing gets saved.
"""
import sys
from datetime import timedelta
from pathlib import Path

from PyQt6 import uic
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QMenu

sys.path.insert(0, str(Path(__file__).parent))
import demo  # noqa: E402
from aiman_screens import AimanScreens  # noqa: E402
from theme import UI_DIR, apply_theme  # noqa: E402

# The Dashboard colours each cell by what it holds: a task, a habit or an event.
TASK_COLOUR, HABIT_COLOUR = QColor(69, 56, 94), QColor(47, 74, 54)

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


class TimeWise:
    """Opens the screens and moves between them. `screen` is the window the user is looking at."""

    def __init__(self):
        self.accounts = list(demo.ACCOUNTS)
        self.user = None
        self.screen = None   # the login window, or the Dashboard or Habits
        self.windows = []    # every big window the user has open
        self.role_screens = None  # Aiman's screens, made fresh at each login

    def start(self):
        self.show_login()

    def close_all(self):
        for w in [*self.windows, self.screen]:
            if w is not None:
                for dlg in w.findChildren(QDialog):
                    dlg.close()
                w.close()
        self.windows, self.screen = [], None

    # ----- helpers used everywhere

    def open_dialog(self, name, parent, on_ok=None):
        """Opens a pop-up over `parent`. Cancel or Close shuts it. OK or Save runs `on_ok`, or just shuts it."""
        dlg = load(name, parent)
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.buttonBox.accepted.connect(lambda: on_ok(dlg) if on_ok else dlg.close())
        dlg.open()
        return dlg

    @staticmethod
    def not_built(window, what):
        """For buttons that do nothing yet: shows "isn't built yet" at the bottom of their window."""
        while not hasattr(window, "statusBar"):  # a pop-up has no bottom bar, so use the window behind it
            window = window.parentWidget()
        window.statusBar().showMessage(f"{what} isn't built yet.", 5000)

    def wire_not_built(self, window, *widgets_or_actions):
        for w in widgets_or_actions:
            signal = w.triggered if isinstance(w, QAction) else w.clicked
            what = w.text().replace("&", "").replace("...", "")
            signal.connect(lambda _=False, what=what: self.not_built(window, what))

    # ----- accounts: Log in, Register, Verify email, Forgot password

    def show_login(self, message=""):
        self.close_all()
        dlg = load("Login")
        add_message_label(dlg, message)
        dlg.buttonBox.accepted.connect(lambda: self.log_in(dlg))
        dlg.buttonBox.rejected.connect(dlg.close)
        dlg.linksLabel.linkActivated.connect(lambda link: self.show_register() if link == "register" else self.show_reset())
        dlg.show()
        self.screen = dlg

    def log_in(self, dlg):
        account = demo.find_account(self.accounts, dlg.emailEdit.text())
        if account is None:
            dlg.messageLabel.setText("No account uses that email.")
            return
        self.user = account
        self.role_screens = AimanScreens(host=self)
        dlg.close()
        self.show_dashboard()

    def show_register(self):
        self.screen.close()
        dlg = load("Register")
        add_message_label(dlg)
        dlg.loginLinkLabel.linkActivated.connect(lambda _: (dlg.close(), self.show_login()))
        dlg.buttonBox.rejected.connect(lambda: (dlg.close(), self.show_login()))
        dlg.buttonBox.accepted.connect(lambda: self.register(dlg))
        dlg.show()
        self.screen = dlg

    def register(self, dlg):
        name, email = dlg.fullNameEdit.text().strip(), dlg.emailEdit.text().strip().lower()
        if not name or not email:
            dlg.messageLabel.setText("Enter your full name and email.")
            return
        if demo.find_account(self.accounts, email) is not None:
            dlg.messageLabel.setText("That email already has an account.")
            return
        dlg.close()
        verify = load("VerifyEmail")
        verify.buttonBox.rejected.connect(lambda: (verify.close(), self.show_login()))
        verify.resendButton.clicked.connect(lambda: verify.resendButton.setText("Code sent again"))

        def verified():
            # Signing up always makes a General User.
            self.accounts.append(demo.Account(name, email, demo.GENERAL))
            verify.close()
            self.show_login(f"Your account is ready. Log in with {email}.")

        verify.buttonBox.accepted.connect(verified)
        verify.show()
        self.screen = verify

    def show_reset(self):
        self.screen.close()
        dlg = load("ForgotPassword")
        dlg.sendCodeButton.clicked.connect(lambda: dlg.sendCodeButton.setText("Code sent"))
        dlg.buttonBox.rejected.connect(lambda: (dlg.close(), self.show_login()))
        dlg.buttonBox.accepted.connect(lambda: (dlg.close(), self.show_login("Your password is changed. Log in with it now.")))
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

    # ----- General User: Dashboard and what it opens

    def show_dashboard(self):
        w = load("Dashboard")
        w.welcomeLabel.setText(f"Welcome back, {self.user.first_name}")
        w.addEventButton.clicked.connect(lambda: self.open_event(w))
        w.actionNewEvent.triggered.connect(lambda: self.open_event(w))
        w.addTaskButton.clicked.connect(lambda: self.open_add_task(w))
        w.actionNewTask.triggered.connect(lambda: self.open_add_task(w))
        w.habitsButton.clicked.connect(self.show_habits)
        w.settingsButton.clicked.connect(lambda: self.open_settings(w))
        w.weekTable.cellDoubleClicked.connect(lambda row, col: self.open_cell(w, row, col))
        self.wire_not_built(w, w.prevWeekButton, w.nextWeekButton, w.todayButton, w.actionDay, w.actionWeek,
                            w.actionMonth, w.actionRefresh, w.actionAbout)
        w.viewCombo.activated.connect(lambda _: self.not_built(w, f"{w.viewCombo.currentText()} view"))
        self.add_role_menus(w)
        self.add_window(w)

    def add_role_menus(self, w):
        """Everyone gets the Delegation menu. Power Users also get the Delegated calendar. Admins also get an Admin menu."""
        delegation = QMenu(w)
        items = DELEGATION_ITEMS + (POWER_USER_ITEMS if self.user.is_power_user else [])
        for text, screen in items:
            delegation.addAction(text).triggered.connect(lambda _=False, s=screen: self.open_role_screen(w, s))
        w.delegationButton.setMenu(delegation)
        w.notificationsButton.clicked.connect(lambda: self.open_role_screen(w, "Notifications"))
        if self.user.role == demo.ADMIN:
            admin = QMenu("&Admin", w)
            for text, screen in ADMIN_ITEMS:
                admin.addAction(text).triggered.connect(lambda _=False, s=screen: self.open_role_screen(w, s))
            w.menuBar().insertMenu(w.menuHelp.menuAction(), admin)

    def open_role_screen(self, window, screen):
        return self.role_screens.open_screen(screen, parent=window)

    def open_event(self, parent):
        dlg = self.open_dialog("AddEditEvent", parent)
        dlg.deleteButton.clicked.connect(dlg.close)
        return dlg

    def open_add_task(self, parent):
        dlg = self.open_dialog("AddTask", parent)
        dlg.autoScheduleButton.clicked.connect(lambda: self.auto_schedule(dlg, parent))
        return dlg

    def auto_schedule(self, task_dlg, parent):
        duration = timedelta(hours=task_dlg.hoursSpin.value(), minutes=task_dlg.minutesSpin.value())
        deadline = task_dlg.deadlineEdit.dateTime().toPyDateTime()
        if demo.fits_before_deadline(duration, demo.NOW, deadline):
            task_dlg.close()
            self.open_scheduling_result(parent)
        else:
            task_dlg.hide()  # hidden, not closed, so "Change the deadline" brings back what the user typed
            self.open_no_room(parent, task_dlg)

    def open_scheduling_result(self, parent):
        dlg = self.open_dialog("SchedulingResult", parent)
        dlg.confirmButton.clicked.connect(dlg.close)
        self.wire_not_built(dlg, dlg.nextSlotButton, dlg.pickTimeButton)
        return dlg

    def open_no_room(self, parent, task_dlg):
        def chosen(dlg):
            dlg.close()
            if dlg.changeDeadlineRadio.isChecked():
                task_dlg.open()
                return
            task_dlg.close()
            if dlg.pickTimeRadio.isChecked():
                self.not_built(parent, "Pick a time myself")
        dlg = self.open_dialog("SchedulingNoRoom", parent, on_ok=chosen)
        dlg.buttonBox.rejected.connect(task_dlg.close)
        return dlg

    def open_cell(self, w, row, col):
        item = w.weekTable.item(row, col)
        if item is None:
            return
        colour = item.background().color()
        if colour == TASK_COLOUR:
            self.open_task_details(w)
        elif colour == HABIT_COLOUR:
            self.open_dialog("HabitProgress", w)
        else:
            self.open_event(w)

    def open_task_details(self, parent):
        dlg = self.open_dialog("TaskDetails", parent)
        dlg.editButton.clicked.connect(lambda: (dlg.close(), self.open_add_task(parent)))
        dlg.rescheduleButton.clicked.connect(lambda: (dlg.close(), self.open_scheduling_result(parent)))
        dlg.deleteButton.clicked.connect(dlg.close)
        self.wire_not_built(dlg, dlg.markBlockDoneButton, dlg.splitBlockButton, dlg.markTaskDoneButton)
        return dlg

    def open_settings(self, parent):
        dlg = self.open_dialog("PersonalSettings", parent)
        self.wire_not_built(dlg, dlg.resetButton)
        return dlg

    # ----- General User: Habits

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


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("TimeWise")
    apply_theme(app)
    tw = TimeWise()
    tw.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
