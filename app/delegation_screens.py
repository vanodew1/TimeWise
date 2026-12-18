"""The six Delegation screens (Module 5) wired to SQL Server through delegation.py.

aiman_screens.py calls `wire` for each one when it runs inside the main app, where `host` is the
TimeWise object that holds the open connection (`host.conn`) and the logged-in user (`host.user`).
Each window gets a `reload` function that reads its data again; it runs every time the window opens.
"""
from datetime import date, datetime, time, timedelta

from PyQt6.QtCore import QDateTime, QEvent, QObject, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QAbstractItemView, QMessageBox, QTableWidgetItem

import delegation
from admin_screens import (add_message_label, cell, conn_user, header_columns, say, selected_id, tell, warn)
from delegation import DelegationError
from items import ItemError

ERRORS = (DelegationError, ItemError)
FIRST_HOUR, LAST_HOUR = 6, 22  # the calendar's rows: 6:00 to 22:00, like the Dashboard
TASK_COLOUR = QColor(69, 56, 94)
MUTED = QColor("#9a9a9a")


def wire(controller, window, name):
    {"DelegateAccess": wire_request_access, "ManageRequests": wire_manage_requests,
     "MyDelegates": wire_my_delegates, "DelegatedCalendarView": wire_calendar,
     "DelegatedScheduling": wire_scheduling, "Notifications": wire_notifications}[name](controller, window)
    if hasattr(window, "actionAbout"):
        window.actionAbout.triggered.connect(lambda: QMessageBox.about(
            window, "About TimeWise", "TimeWise manages events, tasks, habits and delegated calendars."))


class ReloadOnActivate(QObject):
    """Reads a window's data again whenever it comes back to the front, for example after the event
    form that was open over it is closed."""

    def __init__(self, window):
        super().__init__(window)
        window.installEventFilter(self)
        self.window = window

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.WindowActivate and watched is self.window:
            self.window.reload()
        return False


def list_table(table):
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    return header_columns(table)


def fill(table, columns, entries, muted=lambda texts: False):
    """Shows `entries`, a list of (id, {header: text}). The id is kept on the first cell of each row."""
    table.setRowCount(0)
    for row, (entry_id, texts) in enumerate(entries):
        table.insertRow(row)
        for header, column in columns.items():
            table.setItem(row, column, cell(texts[header], entry_id if column == 0 else None))
        if muted(texts):
            for column in range(table.columnCount()):
                table.item(row, column).setForeground(MUTED)


def selected_text(table, columns, header):
    rows = table.selectionModel().selectedRows()
    return table.item(rows[0].row(), columns[header]).text() if rows else None


def day(moment):
    return f"{moment:%d %b %Y}" if moment else ""


def connect_all(signal_owners, handler):
    """Connects one handler to a button's clicked or a menu action's triggered signal."""
    for control in signal_owners:
        (control.triggered if hasattr(control, "triggered") else control.clicked).connect(
            lambda _=False: handler())


# ----- Request access (the Delegate's side)

def wire_request_access(controller, w):
    table = w.requestsTable
    columns = list_table(table)
    w.ownerEmailEdit.setPlaceholderText("owner@example.com")
    w.messageEdit.setPlaceholderText("Optional: why you would like access")
    w.ownerEmailEdit.clear()
    w.messageEdit.clear()

    def reload():
        conn, user = conn_user(controller)
        fill(table, columns, [(i, {"Owner": owner, "Permission": perm, "Status": status, "Sent on": day(sent)})
                              for i, owner, perm, status, sent in delegation.my_requests(conn, user)],
             muted=lambda t: t["Status"] in ("Denied", "Revoked"))
        buttons()

    def buttons():
        w.cancelRequestButton.setEnabled(selected_text(table, columns, "Status") == "Pending")

    def send():
        conn, user = conn_user(controller)
        email = w.ownerEmailEdit.text()
        try:
            delegation.request_access(conn, user, email, w.permissionCombo.currentText(), w.messageEdit.text())
        except DelegationError as e:
            warn(w, str(e))
            return
        w.ownerEmailEdit.clear()
        w.messageEdit.clear()
        reload()
        tell(controller, w, f"Request sent to {email.strip().lower()}. They will see it under Manage requests.")

    def cancel():
        request_id = selected_id(table)
        if request_id is None:
            tell(controller, w, "Select a request first.")
            return
        conn, user = conn_user(controller)
        try:
            delegation.cancel_request(conn, user, request_id)
        except DelegationError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        tell(controller, w, "Request cancelled.")

    w.reload = reload
    table.itemSelectionChanged.connect(buttons)
    w.sendButton.clicked.connect(send)
    w.ownerEmailEdit.returnPressed.connect(send)
    w.cancelRequestButton.clicked.connect(cancel)
    connect_all([w.actionRefresh], reload)
    reload()


# ----- Manage requests (the owner's side)

def wire_manage_requests(controller, w):
    table = w.requestsTable
    columns = list_table(table)

    def reload():
        conn, user = conn_user(controller)
        fill(table, columns, [(i, {"From": sender, "Permission": perm, "Sent on": day(sent), "Message": msg})
                              for i, sender, perm, sent, msg in delegation.incoming_requests(conn, user)])
        buttons()
        if table.rowCount() == 0:
            tell(controller, w, "No one is waiting for your approval.")

    def buttons():
        picked = selected_id(table) is not None
        w.approveButton.setEnabled(picked)
        w.denyButton.setEnabled(picked)

    def answer(approve):
        request_id = selected_id(table)
        if request_id is None:
            tell(controller, w, "Select a request first.")
            return
        sender = selected_text(table, columns, "From")
        perm = selected_text(table, columns, "Permission")
        conn, user = conn_user(controller)
        try:
            delegation.respond(conn, user, request_id, approve)
        except DelegationError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        controller.host.refresh()
        tell(controller, w, f"{sender} now has {perm} access to your calendar and has been notified." if approve
             else f"Request from {sender} denied. They have been notified.")

    w.reload = reload
    table.itemSelectionChanged.connect(buttons)
    w.approveButton.clicked.connect(lambda: answer(True))
    w.denyButton.clicked.connect(lambda: answer(False))
    connect_all([w.actionRefresh], reload)
    reload()


# ----- My delegates (the owner's side)

def wire_my_delegates(controller, w):
    table = w.delegatesTable
    columns = list_table(table)

    def reload():
        conn, user = conn_user(controller)
        fill(table, columns, [(i, {"Delegate": name, "Access": perm, "Since": day(since)})
                              for i, name, perm, since in delegation.my_delegates(conn, user)])
        buttons()

    def buttons():
        access = selected_text(table, columns, "Access")
        w.changeToEditButton.setEnabled(access == "View Only")
        w.changeToViewButton.setEnabled(access == "Edit")
        w.revokeButton.setEnabled(access is not None)

    def change(permission):
        delegation_id = selected_id(table)
        if delegation_id is None:
            tell(controller, w, "Select a delegate first.")
            return
        name = selected_text(table, columns, "Delegate")
        conn, user = conn_user(controller)
        try:
            delegation.change_permission(conn, user, delegation_id, permission)
        except DelegationError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        tell(controller, w, f"{name} now has {permission} access.")

    def revoke():
        delegation_id = selected_id(table)
        if delegation_id is None:
            tell(controller, w, "Select a delegate first.")
            return
        name = selected_text(table, columns, "Delegate")
        if QMessageBox.question(w, "TimeWise", f"Revoke {name}'s access to your calendar?\n\n"
                                "It ends at once and they are notified.") != QMessageBox.StandardButton.Yes:
            return
        conn, user = conn_user(controller)
        try:
            delegation.revoke(conn, user, delegation_id)
        except DelegationError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        tell(controller, w, f"{name}'s access has been revoked and they were notified.")

    w.reload = reload
    table.itemSelectionChanged.connect(buttons)
    w.changeToEditButton.clicked.connect(lambda: change("Edit"))
    w.changeToViewButton.clicked.connect(lambda: change("View Only"))
    w.revokeButton.clicked.connect(revoke)
    connect_all([w.actionRefresh], reload)
    reload()


# ----- Delegated calendar

def monday_of(a_day):
    return a_day - timedelta(days=a_day.weekday())


def wire_calendar(controller, w):
    state = {"monday": monday_of(date.today())}
    table = w.weekTable
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def current():
        """(owner_id, owner name, 'View' or 'Edit') of the calendar picked in the drop-down, or None."""
        return w.calendarCombo.currentData()

    def reload():
        conn, user = conn_user(controller)
        found = delegation.calendars(conn, user)
        previous = current()
        w.calendarCombo.blockSignals(True)
        w.calendarCombo.clear()
        for owner_id, name, permission in found:
            w.calendarCombo.addItem(name, (owner_id, name, permission))
        if previous:
            index = w.calendarCombo.findText(previous[1])
            w.calendarCombo.setCurrentIndex(max(index, 0))
        w.calendarCombo.blockSignals(False)
        draw()

    def draw():
        conn, user = conn_user(controller)
        monday = state["monday"]
        w.weekLabel.setText(f"Week of {monday.day} {monday:%b %Y}")
        table.clear()
        table.setColumnCount(7)
        table.setRowCount(LAST_HOUR - FIRST_HOUR + 1)
        table.setHorizontalHeaderLabels([f"{monday + timedelta(days=n):%a} {(monday + timedelta(days=n)).day}"
                                         for n in range(7)])
        table.setVerticalHeaderLabels([f"{h}:00" for h in range(FIRST_HOUR, LAST_HOUR + 1)])
        picked = current()
        can_edit = picked is not None and picked[2] == "Edit"
        w.scheduleTaskButton.setEnabled(can_edit)
        w.addEventButton.setEnabled(can_edit)
        if picked is None:
            w.accessLabel.setText("Nobody has given you access to their calendar yet. Use Request access first.")
            return
        owner_id, name, permission = picked
        try:
            blocks = delegation.week(conn, user, owner_id, monday)
        except DelegationError as e:  # the access ended while this window was open
            w.accessLabel.setText(str(e))
            w.scheduleTaskButton.setEnabled(False)
            w.addEventButton.setEnabled(False)
            return
        w.accessLabel.setText(
            f"You have Edit access to {name}'s calendar. You can add events and schedule tasks, and {name} is told."
            if can_edit else
            f"You have View Only access to {name}'s calendar. You can see every detail but can't make changes.")
        cells = {}
        for b in blocks:
            row = min(max(b.start_at.hour, FIRST_HOUR), LAST_HOUR) - FIRST_HOUR
            cells.setdefault((row, b.start_at.weekday()), []).append(b)
        for (row, col), here in cells.items():
            lines = [f"{'✓ ' if b.is_completed else ''}{b.start_at:%H:%M}-{b.end_at:%H:%M} {b.title}" for b in here]
            item = QTableWidgetItem("\n".join(lines))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            first = here[0]
            item.setBackground(TASK_COLOUR if first.item_type == "Task"
                               else QColor(first.color or "#3a5a8a").darker(160))
            item.setData(Qt.ItemDataRole.UserRole, [(b.item_id, b.item_type, b.title) for b in here])
            item.setToolTip("\n".join(f"{b.item_type}: {line}" for b, line in zip(here, lines)))
            table.setItem(row, col, item)
        table.resizeRowsToContents()

    def go(weeks=None):
        state["monday"] = monday_of(date.today()) if weeks is None else state["monday"] + timedelta(weeks=weeks)
        draw()

    def open_cell(row, col):
        picked = current()
        if picked is None or table.item(row, col) is None:
            return
        if picked[2] != "Edit":
            tell(controller, w, "You have View Only access, so items can't be opened for editing.")
            return
        controller.host.open_cell(w, row, col)

    def schedule():
        picked = current()
        if picked is not None:
            controller.open_screen("DelegatedScheduling", parent=w, context=picked)

    def add_event():
        picked = current()
        if picked is not None:
            controller.host.open_event(w, owner_id=picked[0])

    w.reload = reload
    w.calendarCombo.currentIndexChanged.connect(lambda _: draw())
    table.cellDoubleClicked.connect(open_cell)
    w.scheduleTaskButton.clicked.connect(schedule)
    w.addEventButton.clicked.connect(add_event)
    connect_all([w.actionPrevWeek], lambda: go(-1))
    connect_all([w.actionNextWeek], lambda: go(1))
    connect_all([w.actionToday], lambda: go())
    connect_all([w.actionRefresh], reload)
    ReloadOnActivate(w)
    reload()


# ----- Delegated scheduling (the transaction screen)

def to_py(qdatetime):
    return qdatetime.toPyDateTime().replace(second=0, microsecond=0)


def wire_scheduling(controller, dlg):
    add_message_label(dlg)
    dlg.context = None  # (owner_id, owner name, permission), set by the calendar before this opens
    dlg.blocks = []
    dlg.durationSpin.setSuffix(" min")
    dlg.durationSpin.setRange(15, 24 * 60)
    dlg.durationSpin.setSingleStep(15)

    def reload():
        if dlg.context is None:
            return
        owner_id, name, permission = dlg.context
        dlg.titleEdit.clear()
        dlg.deadlineEdit.setDateTime(QDateTime(datetime.combine(date.today() + timedelta(days=2), time(17))))
        dlg.durationSpin.setValue(60)
        dlg.priorityCombo.setCurrentText("Medium")
        say(dlg.messageLabel, "")
        dlg.ownerLabel.setText(f"Scheduling on behalf of {name}")
        dlg.noteLabel.setText(f"When you confirm, TimeWise notifies {name}. If your access changes or someone "
                              "takes the slot first, TimeWise saves nothing.")
        propose()

    def check_access():
        """Reads the delegation again and shows what it says. Returns True if the user can still schedule."""
        conn, user = conn_user(controller)
        owner_id, name, _ = dlg.context
        level = delegation.access_level(conn, user, owner_id)
        if level == "Edit":
            dlg.permissionLabel.setText(f"You have Edit access. TimeWise uses {name}'s calendar and working hours.")
            say(dlg.permissionCheckLabel, "Access check passed. You have Edit access.")
            return True
        dlg.permissionLabel.setText("You don't have Edit access to this calendar.")
        say(dlg.permissionCheckLabel, "Access check failed: " + (
            "you only have View Only access." if level == "View" else "your access to this calendar has ended."),
            error=True)
        return False

    def propose(start=None):
        """Finds where the task would go on the owner's calendar. Nothing is saved."""
        conn, user = conn_user(controller)
        owner_id, name, _ = dlg.context
        dlg.blocks = []
        dlg.confirmButton.setEnabled(False)
        dlg.nextSlotButton.setEnabled(False)
        if not check_access():
            dlg.slotLabel.setText("No slot: you can't schedule on this calendar.")
            say(dlg.clashCheckLabel, "Clash check skipped.")
            return
        try:
            blocks = delegation.plan(conn, user, owner_id, to_py(dlg.deadlineEdit.dateTime()),
                                     dlg.durationSpin.value(), start=start)
        except ERRORS as e:
            blocks = []
            say(dlg.messageLabel, str(e), error=True)
        if not blocks:
            dlg.slotLabel.setText("No free time before the deadline, even split into time blocks.")
            say(dlg.clashCheckLabel, f"No room: {name}'s calendar has nothing free before the deadline.", error=True)
            return
        say(dlg.messageLabel, "")
        dlg.blocks = blocks
        dlg.slotLabel.setText("\n".join(f"{s:%a, %d %b %Y, %I:%M %p} to {e:%I:%M %p}" for s, e in blocks))
        say(dlg.clashCheckLabel, f"Clash check passed. Nothing on {name}'s calendar overlaps.")
        dlg.confirmButton.setEnabled(True)
        dlg.nextSlotButton.setEnabled(True)

    def next_slot():
        if dlg.blocks:
            first = dlg.blocks[0][0]
            propose(start=first + timedelta(minutes=15))
            if not dlg.blocks:
                propose(start=first - timedelta(minutes=15))  # nothing later: show the earlier slot again
                say(dlg.messageLabel, "There is no later free time before the deadline.", error=True)

    def confirm():
        conn, user = conn_user(controller)
        owner_id, name, _ = dlg.context
        title = dlg.titleEdit.text().strip()
        if not title:
            say(dlg.messageLabel, "Give the task a title.", error=True)
            return
        try:
            delegation.schedule_task(conn, user, owner_id, title, to_py(dlg.deadlineEdit.dateTime()),
                                     dlg.durationSpin.value(), dlg.priorityCombo.currentText(), dlg.blocks)
        except ERRORS as e:
            say(dlg.messageLabel, f"{e} Nothing was saved.", error=True)
            propose()  # show what is true now: access changes and taken slots appear in the checks
            return
        parent = dlg.parentWidget()
        dlg.close()
        if parent is not None and hasattr(parent, "reload"):
            parent.reload()
        tell(controller, parent or dlg, f"Scheduled '{title}' on {name}'s calendar. {name} has been notified.")

    dlg.reload = reload
    dlg.deadlineEdit.dateTimeChanged.connect(lambda _: dlg.context and propose())
    dlg.durationSpin.valueChanged.connect(lambda _: dlg.context and propose())
    dlg.nextSlotButton.clicked.connect(next_slot)
    dlg.confirmButton.clicked.connect(confirm)
    dlg.buttonBox.rejected.connect(dlg.close)


# ----- Notifications

def wire_notifications(controller, w):
    table = w.notificationsTable
    columns = list_table(table)
    found = {}  # notification_id -> its row from delegation.notifications

    def reload():
        conn, user = conn_user(controller)
        rows = delegation.notifications(conn, user, w.searchEdit.text(), w.unreadCheck.isChecked())
        found.clear()
        found.update({r[0]: r for r in rows})
        fill(table, columns, [(i, {"When": f"{when:%d %b %I:%M %p}", "Read": "Yes" if read else "No", "Message": text})
                              for i, when, read, text, *_ in rows], muted=lambda t: t["Read"] == "Yes")
        buttons()
        tell(controller, w, f"{sum(1 for r in rows if not r[2])} unread of {len(rows)} shown.")

    def buttons():
        w.openButton.setEnabled(selected_id(table) is not None)

    def refresh_count():
        controller.host.refresh()

    def open_selected():
        notification_id = selected_id(table)
        if notification_id is None:
            tell(controller, w, "Select a notification first.")
            return
        _, _, _, _, kind, item_id, item_kind = found[notification_id]
        conn, user = conn_user(controller)
        delegation.mark_read(conn, user, notification_id)
        reload()
        refresh_count()
        if kind == "RequestReceived":
            request = delegation.request_behind(conn, user, notification_id)
            if request is not None and request[1] != "Pending":
                _, status, sender, perm = request  # Manage requests lists only waiting requests, so it would be empty
                if status == "Approved":
                    tell(controller, w, f"You already approved {sender}'s {perm} request. They are under My delegates.")
                    controller.open_screen("MyDelegates", parent=w)
                else:
                    tell(controller, w, f"{sender}'s {perm} request is already {status.lower()}.")
            else:
                controller.open_screen("ManageRequests", parent=w)
        elif kind in ("RequestApproved", "RequestDenied", "AccessRevoked"):
            controller.open_screen("DelegateAccess", parent=w)
        elif item_id is not None and item_kind is not None:
            controller.host.open_item(w, item_id, item_kind)
        else:
            tell(controller, w, "That item is no longer on the calendar.")

    def mark_all():
        conn, user = conn_user(controller)
        delegation.mark_read(conn, user)
        reload()
        refresh_count()

    def show_unread(only):
        w.unreadCheck.setChecked(only)

    w.reload = reload
    w.searchEdit.textChanged.connect(lambda _: reload())
    w.unreadCheck.toggled.connect(lambda _: reload())
    table.itemSelectionChanged.connect(buttons)
    table.cellDoubleClicked.connect(lambda *_: open_selected())
    w.openButton.clicked.connect(open_selected)
    w.markAllButton.clicked.connect(mark_all)
    connect_all([w.actionMarkAllRead], mark_all)
    connect_all([w.actionShowAll], lambda: show_unread(False))
    connect_all([w.actionShowUnread], lambda: show_unread(True))
    connect_all([w.actionRefresh], reload)
    reload()
