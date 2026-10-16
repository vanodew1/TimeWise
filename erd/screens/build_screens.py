"""Generates every TimeWise screen as a Qt Designer .ui file, then renders each one to PNG.

Run (needs PyQt6): QT_QPA_PLATFORM=offscreen python build_screens.py
Output: ui/<Name>.ui (open in Qt Designer) and png/<Name>.png (for the report).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
W, H = 760, 500
BLUE, GREY_BG = "#4a6fa5", "#f0f0f0"

STYLE = f"""
QWidget#root {{ background: {GREY_BG}; }}
QLabel {{ color: #222; font-size: 11px; }}
QLabel[role="title"] {{ font-size: 20px; font-weight: bold; }}
QLabel[role="sub"] {{ color: #666; font-size: 10px; }}
QLabel[role="bar"] {{ background: {BLUE}; color: white; font-weight: bold; padding-left: 8px; }}
QLabel[role="ok"] {{ background: #e5f4e3; border: 1px solid #5a9a52; color: #2f6b2a; padding-left: 6px; font-weight: bold; }}
QLabel[role="bad"] {{ background: #fbe6e6; border: 1px solid #c05050; color: #a02c2c; padding-left: 6px; font-weight: bold; }}
QLabel[role="warn"] {{ background: #fff4dc; border: 1px solid #c99a2e; color: #7a5a10; padding-left: 6px; font-weight: bold; }}
QLabel[role="slot"] {{ background: white; border: 2px solid {BLUE}; color: {BLUE}; padding-left: 8px; font-weight: bold; font-size: 12px; }}
QLabel[role="link"] {{ color: {BLUE}; }}
QLabel[role="block"] {{ color: white; font-weight: bold; font-size: 10px; padding-left: 4px; }}
QLabel[role="day"] {{ background: #d9d9e8; border: 1px solid #999; font-weight: bold; padding-left: 4px; }}
QLabel[role="cell"] {{ background: white; border: 1px solid #aaa; }}
QLabel[role="stat"] {{ background: white; border: 1px solid #aaa; font-size: 18px; font-weight: bold; qproperty-alignment: AlignCenter; }}
QLineEdit, QComboBox, QPlainTextEdit {{ background: white; border: 1px solid #999; padding: 2px 4px; font-size: 11px; }}
QPushButton {{ background: #e2e2e2; border: 1px solid #999; font-size: 11px; }}
QPushButton[role="primary"] {{ background: {BLUE}; color: white; font-weight: bold; border: none; }}
QPushButton:disabled {{ color: #aaa; }}
QTableWidget {{ background: white; gridline-color: #bbb; font-size: 10px; border: 1px solid #888; }}
QHeaderView::section {{ background: #d9d9e8; font-weight: bold; font-size: 10px; border: 1px solid #aaa; padding: 2px; }}
QCheckBox, QRadioButton {{ font-size: 11px; }}
"""

# ---------- tiny .ui writer -------------------------------------------------

_counter = 0


def _name(kind):
    global _counter
    _counter += 1
    return f"{kind}_{_counter}"


def _prop(el, name, tag, value):
    p = ET.SubElement(el, "property", name=name)
    if tag == "rect":
        r = ET.SubElement(p, "rect")
        for k, v in zip("x y width height".split(), value):
            ET.SubElement(r, k).text = str(v)
    else:
        ET.SubElement(p, tag).text = str(value)


def widget(parent, cls, geom, text=None, role=None, enabled=True, extra=None):
    el = ET.SubElement(parent, "widget", attrib={"class": cls, "name": _name(cls)})
    _prop(el, "geometry", "rect", geom)
    if text is not None:
        _prop(el, "text", "string", text)
    if role:  # dynamic property, matched by the stylesheet
        ET.SubElement(ET.SubElement(el, "property", name="role", stdset="0"), "string").text = role
    if not enabled:
        _prop(el, "enabled", "bool", "false")
    for k, (tag, v) in (extra or {}).items():
        _prop(el, k, tag, v)
    return el


class Screen:
    def __init__(self, name, title, subtitle=None):
        global _counter
        _counter = 0
        self.name = name
        self.ui = ET.Element("ui", version="4.0")
        ET.SubElement(self.ui, "class").text = name
        self.root = ET.SubElement(self.ui, "widget", attrib={"class": "QWidget", "name": "root"})
        _prop(self.root, "geometry", "rect", (0, 0, W, H))
        _prop(self.root, "windowTitle", "string", name)
        _prop(self.root, "styleSheet", "string", STYLE)
        widget(self.root, "QLabel", (0, 0, W, 26), f"MainWindow - {name}.ui", "bar")
        for i, c in enumerate(("#e05a4f", "white", "white")):
            widget(self.root, "QLabel", (W - 52 + i * 15, 8, 10, 10), "",
                   extra={"styleSheet": ("string", f"background:{c}; border-radius:5px;")})
        widget(self.root, "QLabel", (20, 38, 700, 30), title, "title")
        self.y = 72
        if subtitle:
            widget(self.root, "QLabel", (20, 68, 720, 16), subtitle, "sub")
            self.y = 92

    # form helpers stack downwards from self.y
    def field(self, label, value="", kind="QLineEdit", width=300, x=150):
        widget(self.root, "QLabel", (20, self.y, 125, 24), label)
        if kind == "QComboBox":
            el = widget(self.root, "QComboBox", (x, self.y, width, 24))
            item = ET.SubElement(el, "item")
            _prop(item, "text", "string", value)
        else:
            widget(self.root, kind, (x, self.y, width, 24), value)
        self.y += 32

    def combo(self, label, value, width=180):
        self.field(label, value, "QComboBox", width)

    def checks(self, label, options, checked=(), x=150, step=56):
        if label:
            widget(self.root, "QLabel", (20, self.y, 125, 22), label)
        for i, opt in enumerate(options):
            widget(self.root, "QCheckBox", (x + i * step, self.y, step, 22), opt,
                   extra={"checked": ("bool", "true" if opt in checked else "false")})
        self.y += 28

    def radios(self, label, options, chosen, x=150, width=260):
        widget(self.root, "QLabel", (20, self.y, 125, 22), label)
        for i, opt in enumerate(options):
            widget(self.root, "QRadioButton", (x + i * width, self.y, width, 22), opt,
                   extra={"checked": ("bool", "true" if opt == chosen else "false")})
        self.y += 28

    def text(self, value, role=None, x=20, width=720, height=20, gap=4):
        widget(self.root, "QLabel", (x, self.y, width, height), value, role)
        self.y += height + gap

    def banner(self, value, role="ok", width=560):
        self.text(value, role, width=width, height=24, gap=8)

    def slot(self, value, width=560):
        self.text(value, "slot", width=width, height=28, gap=10)

    def buttons(self, *specs, x=20, gap=10):
        """specs: 'Label', '*Primary', or ('Label', width) / '-Label' for disabled."""
        self.y += 4
        for s in specs:
            label, width = (s if isinstance(s, tuple) else (s, max(96, 8 * len(s) + 24)))
            primary, disabled = label.startswith("*"), label.startswith("-")
            label = label.lstrip("*-")
            widget(self.root, "QPushButton", (x, self.y, width, 26), label,
                   "primary" if primary else None, enabled=not disabled)
            x += width + gap
        self.y += 36

    def table(self, headers, rows, widths, height=None):
        height = height or 24 + 22 * len(rows) + 2
        el = widget(self.root, "QTableWidget", (20, self.y, sum(widths) + 2, height))
        a = ET.SubElement(el, "attribute", name="verticalHeaderVisible")
        ET.SubElement(a, "bool").text = "false"
        for h in headers:
            c = ET.SubElement(el, "column")
            _prop(c, "text", "string", h)
        for _ in rows:
            r = ET.SubElement(el, "row")
            _prop(r, "text", "string", "")
        for ri, row in enumerate(rows):
            for ci, val in enumerate(row):
                it = ET.SubElement(el, "item", row=str(ri), column=str(ci))
                _prop(it, "text", "string", val)
        el.set("data-widths", ",".join(map(str, widths)))
        self.y += height + 10

    def week(self, days, blocks, top=None, height=160, x0=20, colw=144):
        """blocks: (day_index, slot_index, text, colour)."""
        top = top or self.y
        for i, d in enumerate(days):
            widget(self.root, "QLabel", (x0 + i * colw, top, colw, 22), d, "day")
            widget(self.root, "QLabel", (x0 + i * colw, top + 22, colw, height), "", "cell")
        for di, si, label, colour in blocks:
            widget(self.root, "QLabel", (x0 + di * colw + 4, top + 28 + si * 28, colw - 8, 22), label, "block",
                   extra={"styleSheet": ("string", f"background:{colour};")})
        self.y = top + 22 + height + 12

    def save(self):
        ET.indent(self.ui)
        path = HERE / "ui" / f"{self.name}.ui"
        ET.ElementTree(self.ui).write(path, encoding="UTF-8", xml_declaration=True)
        return path


EV, TK, HB, RED, GRN, ORG = "#4a6fa5", "#8e5fc4", "#2e7d32", "#b71c1c", "#2e7d32", "#c77700"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# ---------- the screens ------------------------------------------------------
SCREENS = []


def screen(fn):
    SCREENS.append(fn)
    return fn


@screen
def Login():
    s = Screen("Login", "TimeWise", "Sign in to manage your schedule")
    s.field("Email", "ali.raza@example.com")
    s.field("Password", "••••••••")
    s.buttons("*Login", "Register")
    s.text("Forgot your password? Click here to reset.", "link")
    return s


@screen
def Register():
    s = Screen("Register", "Create Your Account", "Every new account starts as a General User.")
    s.field("Full Name", "Ali Raza")
    s.field("Email", "ali.raza@example.com")
    s.field("Password", "••••••••")
    s.field("Confirm Password", "••••••••")
    s.buttons("*Register", "Back to Login")
    s.text("Admin accounts cannot be registered here. They are created by an existing admin.", "sub")
    return s


@screen
def VerifyEmail():
    s = Screen("VerifyEmail", "Verify Your Email", "We sent a 6-digit code to ali.raza@example.com")
    s.banner("Demo mode: your code is 482913 (a real system would email it).", "warn")
    s.field("Verification Code", "482913", width=160)
    s.buttons("*Verify", "Resend Code")
    return s


@screen
def ForgotPassword():
    s = Screen("ForgotPassword", "Reset Your Password", "Step 1: get a code.  Step 2: enter it with a new password.")
    s.field("Email", "ali.raza@example.com")
    s.buttons("*Send Code")
    s.banner("Demo mode: your reset code is 771204 (valid for 15 minutes).", "warn")
    s.field("Reset Code", "771204", width=160)
    s.field("New Password", "••••••••")
    s.field("Confirm Password", "••••••••")
    s.buttons("*Reset Password", "Back to Login")
    return s


@screen
def Dashboard():
    s = Screen("Dashboard", "Welcome back, Ali", "Monday, 19 October  |  Week View  |  Role: General User")
    widget(s.root, "QPushButton", (520, 40, 120, 26), "Notifications (3)")
    widget(s.root, "QComboBox", (650, 40, 90, 26))
    s.week(DAYS[:5], [
        *[(d, 0, "6:00 Workout (habit)", HB) for d in range(5)],
        (0, 1, "10:00 CS355 Lecture ↻", EV), (2, 1, "10:00 CS355 Lecture ↻", EV),
        (1, 1, "9:00 Finish Report 1/2", TK), (1, 2, "14:15 Finish Report 2/2", TK),
        (1, 4, "Overloaded day", ORG),
        (3, 1, "11:00 Book venue", TK),
        (4, 1, "14:00 Dentist", RED), (4, 2, "14:30 Client Call ⚠ clash", RED),
    ], height=170)
    s.buttons("*+ Add Event", "+ Add Task", "My Habits", "Delegation", "Settings")
    return s


@screen
def AddEditEvent():
    s = Screen("AddEditEvent", "Add / Edit Event")
    s.field("Title", "CS355 Lecture")
    s.field("Date", "Mon, 19 Oct 2026", width=160)
    widget(s.root, "QLabel", (330, s.y - 32, 40, 24), "Start")
    widget(s.root, "QLineEdit", (370, s.y - 32, 70, 24), "10:00")
    widget(s.root, "QLabel", (450, s.y - 32, 30, 24), "End")
    widget(s.root, "QLineEdit", (480, s.y - 32, 70, 24), "11:15")
    s.field("Location", "C-007")
    s.combo("Category", "Study")
    s.combo("Repeats", "Weekly on chosen days")
    s.checks("Repeat on", DAYS, checked=("Mon", "Wed"))
    s.field("Until", "Thu, 31 Dec 2026", width=160)
    s.radios("Apply changes to", ["Only this event", "This and all future events"], "Only this event")
    s.banner("Clash: overlaps 'Team Sync' 10:30 – 11:00. You can still save.", "warn")
    s.buttons("*Save", "Delete", "Cancel")
    return s


@screen
def AddTask():
    s = Screen("AddTask", "Add a Flexible Task")
    s.field("Task Title", "Finish quarterly report")
    s.field("Deadline", "Tue, 20 Oct, 6:00 PM")
    s.field("Estimated Duration", "4 hours")
    s.combo("Priority", "High")
    s.combo("Category", "Work")
    s.checks("", ["Allow splitting into chunks (at least 30 minutes each)"], checked=("Allow splitting into chunks (at least 30 minutes each)",), step=400)
    s.buttons("*Auto-Schedule Task", "Cancel")
    return s


@screen
def SchedulingResult():
    s = Screen("SchedulingResult", "Scheduling Result")
    s.banner("Conflict Check: the suggested blocks don't overlap anything.", "ok")
    s.text("No single gap fits 4 hours before the deadline, so the task was split into 2 blocks:", "sub")
    s.slot("Block 1:  Tue, 20 Oct   9:00 AM – 11:45 AM")
    s.slot("Block 2:  Tue, 20 Oct   2:15 PM – 3:30 PM")
    s.banner("Overload Warning: Tuesday would have 9h 30m booked, but only 9h of working time.", "bad")
    s.buttons("*Confirm && Schedule", "Next Free Slot", "Pick Time Myself")
    return s


@screen
def SchedulingNoRoom():
    s = Screen("SchedulingNoRoom", "Scheduling Result")
    s.banner("No room before the deadline (Tue, 20 Oct, 6:00 PM), even with splitting.", "bad")
    s.text("The task has been saved as Unscheduled. What would you like to do?", "sub")
    s.buttons("*Pick Time Myself", "Change Deadline", "Keep Unscheduled")
    return s


@screen
def TaskDetails():
    s = Screen("TaskDetails", "Finish quarterly report", "Status: Scheduled  |  Deadline: Tue, 20 Oct, 6:00 PM  |  Priority: High  |  Category: Work")
    s.text("Created by: Ali Raza      Last edited by: Sara Khan (delegate), 19 Oct 4:12 PM", "sub")
    s.table(["Block", "Date", "Start", "End", "Done"],
            [["1", "Tue, 20 Oct", "9:00 AM", "11:45 AM", "Yes"],
             ["2", "Tue, 20 Oct", "2:15 PM", "3:30 PM", "No"]], [60, 160, 110, 110, 80])
    s.banner("Clash: Block 2 now overlaps the new event 'Budget Review' (Tue, 2:30 PM).", "warn")
    s.buttons("*Mark Block Done", "Mark Task Done", "Split Block", "Reschedule", ("Edit", 70), ("Delete", 70), gap=8)
    return s


@screen
def Habits():
    s = Screen("Habits", "My Habits")
    s.table(["Habit", "Repeats", "Time", "Target", "Streak", "Today"],
            [["Morning Workout", "Daily", "6:00 – 7:00", "–", "12 days", "Done"],
             ["Read", "Daily", "–", "20 minutes", "5 days", "Not yet"],
             ["Run", "Mon, Wed, Fri", "–", "5 km", "4 days", "Done"]],
            [150, 110, 100, 100, 80, 90])
    s.buttons("*+ Add Habit", "Mark Today Done", "Log Yesterday", "Undo", "View Progress")
    return s


@screen
def CreateHabit():
    s = Screen("CreateHabit", "Create Habit")
    s.field("Habit Name", "Run")
    s.combo("Repeats", "On chosen days")
    s.checks("Days", DAYS, checked=("Mon", "Wed", "Fri"))
    s.field("Target (optional)", "5", width=60)
    widget(s.root, "QComboBox", (220, s.y - 32, 100, 24))
    s.checks("", ["Put it on my calendar (blocks this time for scheduling)"], checked=(), step=420)
    s.field("Start Time", "", width=100)
    s.field("Duration", "", width=100)
    s.buttons("*Save Habit", "Cancel")
    return s


@screen
def HabitProgress():
    s = Screen("HabitProgress", "Habit Progress: Run", "Repeats Mon, Wed, Fri. Rest days don't break the streak.")
    for i, (label, val) in enumerate([("Current streak", "4"), ("Best streak", "9"), ("Last 30 days", "83%")]):
        widget(s.root, "QLabel", (20 + i * 170, s.y, 160, 50), val, "stat")
        widget(s.root, "QLabel", (20 + i * 170, s.y + 52, 160, 18), label, "sub")
    s.y += 80
    s.table(["Date", "Day", "Due?", "Done"],
            [["16 Oct", "Fri", "Yes", "Yes"], ["15 Oct", "Thu", "Rest day", "–"],
             ["14 Oct", "Wed", "Yes", "Yes"], ["12 Oct", "Mon", "Yes", "Yes"], ["09 Oct", "Fri", "Yes", "Yes"]],
            [140, 100, 120, 100])
    s.buttons("Back")
    return s


@screen
def PersonalSettings():
    s = Screen("PersonalSettings", "My Settings", "Leave a field blank to use the admin's default (shown in grey).")
    s.field("Work Start", "8:00 AM", width=120)
    s.field("Work End", "", width=120)
    widget(s.root, "QLabel", (280, s.y - 32, 200, 24), "default: 6:00 PM", "sub")
    s.field("Buffer Between Items", "", width=120)
    widget(s.root, "QLabel", (280, s.y - 32, 200, 24), "default: 15 minutes", "sub")
    s.checks("", ["Use my own days off"], checked=("Use my own days off",), step=300)
    s.checks("Days Off", DAYS, checked=("Fri", "Sat"))
    s.buttons("*Save Settings", "Reset to Defaults")
    return s


@screen
def Notifications():
    s = Screen("Notifications", "Notifications")
    s.table(["When", "Message", "Read"],
            [["19 Oct 4:12 PM", "Sara Khan moved 'Finish quarterly report' Block 2", "No"],
             ["19 Oct 3:50 PM", "Sara Khan added 'Book venue' to your calendar", "No"],
             ["18 Oct 9:00 AM", "Bilal Ahmed requested View Only access", "No"],
             ["17 Oct 2:30 PM", "'Write essay' could not be scheduled before its deadline", "Yes"]],
            [140, 460, 80])
    s.buttons("*Open", "Mark All Read")
    return s


@screen
def DelegateAccess():
    s = Screen("DelegateAccess", "Request Delegate Access")
    s.field("Owner's Email", "ahmed.raza@example.com")
    s.combo("Permission Level", "Edit")
    s.field("Message (optional)", "Happy to help manage your calendar")
    s.buttons(("*Send Request", 120))
    s.text("My Requests", height=18)
    s.table(["Owner", "Permission", "Status", "Sent On"],
            [["Ahmed Raza", "Edit", "Pending", "15 Oct 2026"],
             ["Sara Khan", "View Only", "Approved", "10 Oct 2026"],
             ["Bilal Ahmed", "Edit", "Denied", "02 Oct 2026"]], [180, 120, 110, 120])
    return s


@screen
def ManageRequests():
    s = Screen("ManageRequests", "Requests for My Calendar", "People asking to help manage your calendar.")
    s.table(["From", "Permission", "Message", "Sent On"],
            [["Bilal Ahmed", "View Only", "Can I see your week?", "18 Oct 2026"],
             ["Zara Ali", "Edit", "I'll handle your bookings", "17 Oct 2026"]], [150, 100, 280, 110])
    s.buttons("*Approve", "Deny")
    s.text("Approving makes them a Power User for your calendar.", "sub")
    return s


@screen
def MyDelegates():
    s = Screen("MyDelegates", "My Delegates", "People who currently have access to your calendar.")
    s.table(["Delegate", "Access", "Since"],
            [["Sara Khan", "Edit", "10 Oct 2026"], ["Zara Ali", "View Only", "12 Oct 2026"]], [200, 140, 140])
    s.buttons("*Change to Edit", "Change to View Only", "Revoke Access")
    s.text("Revoking takes effect at once. They are notified, and lose Power User status if this was their only access.", "sub")
    return s


@screen
def DelegatedCalendarView():
    s = Screen("DelegatedCalendarView", "Ahmed Raza's Calendar")
    widget(s.root, "QComboBox", (520, 40, 220, 26))
    s.banner("Your access: View Only. You can see full details but can't make changes.", "warn", width=720)
    s.week(DAYS[:5], [(0, 0, "9:00 Board Meeting", EV), (1, 0, "11:00 Site Visit", EV),
                      (2, 0, "Prepare slides (auto)", TK), (3, 0, "4:00 Interview", EV)], height=130)
    s.buttons("-Schedule a Task", "-Add Event", "Back")
    return s


@screen
def DelegatedScheduling():
    s = Screen("DelegatedScheduling", "Schedule on Behalf of Ahmed Raza", "Your permission level: Edit  |  Owner's calendar and working hours")
    s.field("Task Title", "Book client venue")
    s.field("Deadline", "Thu, 22 Oct, 5:00 PM")
    s.field("Estimated Duration", "1 hour")
    s.combo("Priority", "Medium")
    s.banner("Permission verified: Edit access confirmed", "ok")
    s.banner("Conflict Check: No overlaps on owner's calendar", "ok")
    s.slot("Proposed slot on Ahmed's calendar:  Thu, 22 Oct   11:00 AM – 12:00 PM")
    s.buttons("*Confirm && Schedule", "Next Free Slot", "Cancel")
    s.text("Ahmed is notified when you confirm. If your access changes or the slot is taken first, nothing is saved.", "sub")
    return s


@screen
def AdminWorkingHours():
    s = Screen("AdminWorkingHours", "System Setup: Working Hours", "Defaults for every user. Users can override these in My Settings.")
    s.field("Default Start Time", "9:00 AM")
    s.field("Default End Time", "6:00 PM")
    s.field("Buffer Between Items", "15 minutes")
    s.checks("Default Days Off", DAYS, checked=("Sat", "Sun"))
    s.buttons(("*Save Settings", 120))
    return s


@screen
def AdminCategories():
    s = Screen("AdminCategories", "System Setup: Task Categories")
    s.table(["Category Name", "Colour Tag", "Status"],
            [["Work", "Blue", "Active"], ["Personal", "Green", "Active"], ["Health", "Orange", "Active"],
             ["Study", "Purple", "Active"], ["Errands", "Grey", "Hidden"]], [200, 120, 120])
    s.field("New Category Name", "")
    widget(s.root, "QComboBox", (460, s.y - 32, 100, 24))
    s.buttons("*Add", "Edit Selected", "Hide Selected")
    s.text("Categories in use are hidden, not deleted, so existing items keep their label.", "sub")
    return s


@screen
def AdminUsers():
    s = Screen("AdminUsers", "System Setup: User & Role Management")
    s.table(["User ID", "Name", "Email", "Role", "Status"],
            [["U1001", "Hina Siddiqui", "hina@timewise.pk", "Admin", "Active"],
             ["U1023", "Ali Raza", "ali.raza@example.com", "General User", "Active"],
             ["U1024", "Ahmed Raza", "ahmed.raza@example.com", "General User", "Active"],
             ["U1025", "Sara Khan", "sara.khan@example.com", "Power User", "Active"],
             ["U1026", "Bilal Ahmed", "bilal@example.com", "General User", "Suspended"],
             ["U1027", "Zara Ali", "zara@example.com", "General User", "Unverified"]],
            [70, 120, 190, 110, 100])
    s.buttons("Suspend", "Reactivate", "Delete Account", "*+ Create Admin")
    s.text("Power User is set automatically while someone has approved access to another calendar.", "sub")
    return s


@screen
def AdminCreateAdmin():
    s = Screen("AdminCreateAdmin", "Create Admin Account", "Only existing admins can create new admins.")
    s.field("Full Name", "Omar Farooq")
    s.field("Email", "omar@timewise.pk")
    s.field("Temporary Password", "••••••••")
    s.buttons("*Create Admin", "Cancel")
    s.text("The new admin signs in with this password and must change it on first login.", "sub")
    return s


# ---------- render -----------------------------------------------------------

def render(paths):
    from PyQt6 import uic
    from PyQt6.QtWidgets import QApplication, QTableWidget, QHeaderView, QComboBox
    app = QApplication(sys.argv)
    combos = {"Dashboard": ["Week View"], "AddTask": [], "CreateHabit": ["km"],
              "DelegatedCalendarView": ["Calendar: Ahmed Raza"], "AdminCategories": ["Grey"]}
    for path in paths:
        w = uic.loadUi(str(path))
        tree = ET.parse(path)
        widths = [el.get("data-widths") for el in tree.iter("widget") if el.get("class") == "QTableWidget"]
        for t, wd in zip(w.findChildren(QTableWidget), widths):
            for i, px in enumerate(map(int, wd.split(","))):
                t.setColumnWidth(i, px)
            t.verticalHeader().setDefaultSectionSize(22)
            t.horizontalHeader().setFixedHeight(24)
        for c in w.findChildren(QComboBox):
            if c.count() == 0:
                for txt in combos.get(path.stem, []):
                    c.addItem(txt)
        img = w.grab().toImage()
        bottom = img.height() - 1  # trim the empty grey area under the last widget
        bg = img.pixel(5, img.height() - 5)
        while bottom > 120 and all(img.pixel(x, bottom) == bg for x in range(0, img.width(), 3)):
            bottom -= 1
        img.copy(0, 0, img.width(), min(img.height(), bottom + 20)).save(str(HERE / "png" / f"{path.stem}.png"))
    print(f"rendered {len(paths)} screens")


if __name__ == "__main__":
    (HERE / "ui").mkdir(exist_ok=True)
    (HERE / "png").mkdir(exist_ok=True)
    render([fn().save() for fn in SCREENS])
