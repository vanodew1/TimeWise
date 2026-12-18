"""The four Admin screens (Module 6) wired to SQL Server through admin.py.

aiman_screens.py calls `wire` for each one when it runs inside the main app, where `host` is the
TimeWise object that holds the open connection (`host.conn`) and the logged-in user (`host.user`).
Each window gets a `reload` function that reads the screen's data again; it runs every time the
window is opened.
"""
from PyQt6.QtCore import Qt, QTime
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QAbstractItemView, QLabel, QMessageBox, QTableWidgetItem

import admin
from admin import AdminError

ERROR_STYLE = "color: #ff99a4;"
DAY_CHECKS = ["monCheck", "tueCheck", "wedCheck", "thuCheck", "friCheck", "satCheck", "sunCheck"]
ITEM_ID = Qt.ItemDataRole.UserRole


def cell(text, data=None):
    item = QTableWidgetItem(str(text))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if data is not None:
        item.setData(ITEM_ID, data)
    return item


def header_columns(table):
    """The column number of each header text, so the code doesn't depend on the order in the .ui file."""
    return {table.horizontalHeaderItem(c).text(): c for c in range(table.columnCount())}


def selected_id(table):
    """The id stored on the selected row, or None if no row is selected."""
    rows = table.selectionModel().selectedRows()
    return table.item(rows[0].row(), 0).data(ITEM_ID) if rows else None


def add_message_label(dlg):
    """A line of text above the buttons, for telling the Admin what went wrong."""
    dlg.messageLabel = QLabel("")
    dlg.messageLabel.setWordWrap(True)
    dlg.layout().insertWidget(dlg.layout().indexOf(dlg.buttonBox), dlg.messageLabel)


def say(label, text, error=False):
    label.setText(text)
    label.setStyleSheet(ERROR_STYLE if error else "")


def wire(controller, window, name):
    """Connects one Admin screen's buttons and fields to the database."""
    {"AdminUsers": wire_users, "AdminCreateAdmin": wire_create_admin,
     "AdminWorkingHours": wire_working_hours, "AdminCategories": wire_categories}[name](controller, window)
    if hasattr(window, "actionAbout"):
        window.actionAbout.triggered.connect(lambda: QMessageBox.about(
            window, "About TimeWise", "TimeWise manages events, tasks, habits and delegated calendars."))


def conn_user(controller):
    return controller.host.conn, controller.host.user


def tell(controller, window, text):
    controller.host.status(window, text)


def warn(window, text):
    QMessageBox.warning(window, "TimeWise", text)


def refresh_action(window):
    """Refresh (File menu) reads the screen again."""
    if hasattr(window, "actionRefresh"):
        window.actionRefresh.triggered.connect(lambda: window.reload())


# ----- Manage users

def wire_users(controller, w):
    table = w.usersTable
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    if w.statusCombo.findText("Deleted") < 0:
        w.statusCombo.addItem("Deleted")
    w.searchEdit.setPlaceholderText("Name, email or user ID")
    columns = header_columns(table)

    def reload():
        conn, user = conn_user(controller)
        try:
            users = admin.list_users(conn, user, w.searchEdit.text(), w.roleCombo.currentText(),
                                     w.statusCombo.currentText())
        except AdminError as e:
            warn(w, str(e))
            return
        table.setRowCount(0)
        for row, (user_id, full_name, email, role, status) in enumerate(users):
            table.insertRow(row)
            values = {"User ID": f"U{user_id}", "Name": full_name, "Role": role, "Status": status, "Email": email}
            for header, column in columns.items():
                table.setItem(row, column, cell(values[header], user_id if column == 0 else None))
            if status in ("Suspended", "Deleted"):
                for column in range(table.columnCount()):
                    table.item(row, column).setForeground(QColor("#9a9a9a"))
        w.setProperty("shownUsers", len(users))
        buttons()
        tell(controller, w, f"{len(users)} account(s) shown.")

    def chosen():
        """(user_id, status) of the selected row, or None."""
        user_id = selected_id(table)
        if user_id is None:
            return None
        return user_id, table.item(table.selectionModel().selectedRows()[0].row(), columns["Status"]).text()

    def buttons():
        picked = chosen()
        own = picked is not None and picked[0] == controller.host.user.user_id
        status = picked[1] if picked else None
        for button, action, enabled in [
                (w.suspendButton, w.actionSuspend, status == "Active" and not own),
                (w.reactivateButton, w.actionReactivate, status == "Suspended" and not own),
                (w.deleteButton, w.actionDelete, status not in (None, "Deleted") and not own)]:
            button.setEnabled(enabled)
            action.setEnabled(enabled)

    def act(action, verb):
        picked = chosen()
        if picked is None:
            tell(controller, w, "Select an account first.")
            return
        user_id, _ = picked
        label = table.item(table.selectionModel().selectedRows()[0].row(), columns["Name"]).text()
        if action in ("suspend", "delete"):
            consequence = ("They won't be able to log in, and their calendar access to or from others ends."
                           if action == "suspend" else
                           "The account is marked Deleted and can't log in. Its history is kept.")
            if QMessageBox.question(w, "TimeWise", f"{verb} {label}?\n\n{consequence}") != QMessageBox.StandardButton.Yes:
                return
        conn, user = conn_user(controller)
        try:
            admin.change_status(conn, user, user_id, action)
        except AdminError as e:
            warn(w, str(e))
            reload()
            return
        reload()
        tell(controller, w, f"{label}: done ({verb.lower()}).")

    w.reload = reload
    w.searchEdit.textChanged.connect(lambda _: reload())
    w.roleCombo.currentIndexChanged.connect(lambda _: reload())
    w.statusCombo.currentIndexChanged.connect(lambda _: reload())
    table.itemSelectionChanged.connect(buttons)
    for control, action, verb in [(w.suspendButton, "suspend", "Suspend"), (w.actionSuspend, "suspend", "Suspend"),
                                  (w.reactivateButton, "reactivate", "Reactivate"),
                                  (w.actionReactivate, "reactivate", "Reactivate"),
                                  (w.deleteButton, "delete", "Delete"), (w.actionDelete, "delete", "Delete")]:
        signal = control.triggered if control in (w.actionSuspend, w.actionReactivate, w.actionDelete) \
            else control.clicked
        signal.connect(lambda _=False, a=action, v=verb: act(a, v))
    refresh_action(w)
    reload()


# ----- Create Admin

def wire_create_admin(controller, dlg):
    add_message_label(dlg)
    dlg.noteLabel.setText("The new Admin signs in with this password. Ask them to change it with Forgot password.")
    dlg.fullNameEdit.setPlaceholderText("Full name")
    dlg.emailEdit.setPlaceholderText("name@timewise.com")
    dlg.tempPasswordEdit.setPlaceholderText("At least 8 characters")

    def reload():
        for edit in (dlg.fullNameEdit, dlg.emailEdit, dlg.tempPasswordEdit):
            edit.clear()
        say(dlg.messageLabel, "")

    def save():
        conn, user = conn_user(controller)
        try:
            admin.create_admin(conn, user, dlg.fullNameEdit.text(), dlg.emailEdit.text(), dlg.tempPasswordEdit.text())
        except AdminError as e:
            say(dlg.messageLabel, str(e), error=True)
            return
        email = dlg.emailEdit.text().strip().lower()
        dlg.close()
        users = controller.windows.get("AdminUsers")
        if users is not None:
            users.reload()
            tell(controller, users, f"Admin account created for {email}.")

    dlg.reload = reload
    dlg.buttonBox.accepted.connect(save)
    dlg.buttonBox.rejected.connect(dlg.close)
    reload()


# ----- Default working hours

def wire_working_hours(controller, dlg):
    add_message_label(dlg)

    def reload():
        conn, user = conn_user(controller)
        try:
            rules = admin.work_defaults(conn, user)
        except AdminError as e:
            say(dlg.messageLabel, str(e), error=True)
            return
        dlg.startTimeEdit.setTime(QTime(rules.work_start.hour, rules.work_start.minute))
        dlg.endTimeEdit.setTime(QTime(rules.work_end.hour, rules.work_end.minute))
        dlg.bufferSpin.setValue(rules.buffer_minutes)
        for day, check in enumerate(DAY_CHECKS, start=1):
            getattr(dlg, check).setChecked(day in rules.days_off)
        say(dlg.messageLabel, "")

    def save():
        conn, user = conn_user(controller)
        days_off = {day for day, check in enumerate(DAY_CHECKS, start=1) if getattr(dlg, check).isChecked()}
        try:
            admin.save_work_defaults(conn, user, dlg.startTimeEdit.time().toPyTime(),
                                     dlg.endTimeEdit.time().toPyTime(), dlg.bufferSpin.value(), days_off)
        except AdminError as e:
            say(dlg.messageLabel, str(e), error=True)
            return
        dlg.close()
        controller.host.refresh()
        tell(controller, dlg, "Default working hours saved. Auto-schedule uses them from now on.")

    dlg.reload = reload
    dlg.buttonBox.accepted.connect(save)
    dlg.buttonBox.rejected.connect(dlg.close)
    reload()


# ----- Task categories

def wire_categories(controller, w):
    table = w.categoriesTable
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    columns = header_columns(table)
    editing = {"id": None}
    w.searchEdit.setPlaceholderText("Filter categories")
    w.showHiddenCheck.setChecked(False)  # the Designer file starts it ticked; hidden ones show only when asked
    w.categoryNameEdit.setPlaceholderText("Category name")
    if w.colorCombo.count() != len(admin.COLOURS):
        w.colorCombo.clear()
        w.colorCombo.addItems(list(admin.COLOURS))

    def reload():
        conn, user = conn_user(controller)
        try:
            found = admin.categories(conn, user, w.searchEdit.text(), w.showHiddenCheck.isChecked())
        except AdminError as e:
            warn(w, str(e))
            return
        table.setRowCount(0)
        for row, (category_id, name, colour, active) in enumerate(found):
            table.insertRow(row)
            values = {"Category name": name, "Color": admin.colour_name(colour),
                      "Status": "Active" if active else "Hidden"}
            for header, column in columns.items():
                table.setItem(row, column, cell(values[header], category_id if column == 0 else None))
            swatch = table.item(row, columns["Color"])
            swatch.setData(Qt.ItemDataRole.DecorationRole, QColor(colour))
            if not active:
                for column in range(table.columnCount()):
                    table.item(row, column).setForeground(QColor("#9a9a9a"))
        hide_button()

    def hide_button():
        row = table.selectionModel().selectedRows()
        hidden = bool(row) and table.item(row[0].row(), columns["Status"]).text() == "Hidden"
        w.hideButton.setText("Show selected" if hidden else "Hide selected")
        w.actionHide.setText("&Show selected" if hidden else "&Hide selected")

    def stop_editing():
        editing["id"] = None
        w.addButton.setText("Add Category")
        w.newCategoryGroup.setTitle("New category")
        w.categoryNameEdit.clear()

    def start_editing():
        category_id = selected_id(table)
        if category_id is None:
            tell(controller, w, "Select a category to edit first.")
            return
        row = table.selectionModel().selectedRows()[0].row()
        editing["id"] = category_id
        w.categoryNameEdit.setText(table.item(row, columns["Category name"]).text())
        index = w.colorCombo.findText(table.item(row, columns["Color"]).text())
        if index >= 0:
            w.colorCombo.setCurrentIndex(index)
        w.addButton.setText("Save changes")
        w.newCategoryGroup.setTitle("Edit category")
        w.categoryNameEdit.setFocus()

    def save():
        conn, user = conn_user(controller)
        colour = admin.COLOURS.get(w.colorCombo.currentText(), w.colorCombo.currentText())
        name = w.categoryNameEdit.text()
        try:
            if editing["id"] is None:
                admin.add_category(conn, user, name, colour)
                message = f"Category '{name.strip()}' added."
            else:
                admin.edit_category(conn, user, editing["id"], name, colour)
                message = f"Category '{name.strip()}' saved."
        except AdminError as e:
            warn(w, str(e))
            return
        stop_editing()
        reload()
        tell(controller, w, message)

    def toggle_hidden():
        category_id = selected_id(table)
        if category_id is None:
            tell(controller, w, "Select a category first.")
            return
        row = table.selectionModel().selectedRows()[0].row()
        name = table.item(row, columns["Category name"]).text()
        show = table.item(row, columns["Status"]).text() == "Hidden"
        conn, user = conn_user(controller)
        try:
            admin.set_category_active(conn, user, category_id, show)
        except AdminError as e:
            warn(w, str(e))
            return
        reload()
        tell(controller, w, f"'{name}' is now {'visible' if show else 'hidden'}. Items keep their label.")

    w.reload = reload
    w.searchEdit.textChanged.connect(lambda _: reload())
    w.showHiddenCheck.toggled.connect(lambda _: reload())
    table.itemSelectionChanged.connect(hide_button)
    w.addButton.clicked.connect(save)
    w.categoryNameEdit.returnPressed.connect(save)
    w.editButton.clicked.connect(start_editing)
    w.hideButton.clicked.connect(toggle_hidden)
    w.actionAdd.triggered.connect(lambda: (stop_editing(), w.categoryNameEdit.setFocus()))
    w.actionEdit.triggered.connect(start_editing)
    w.actionHide.triggered.connect(toggle_hidden)
    refresh_action(w)
    reload()
