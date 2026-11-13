"""Aiman's ten screens for delegation and Admins, and what their buttons do.

They show sample data. They save nothing and check no password.

They run two ways:
- On their own (aiman_demo.py): AimanScreens() makes its own start window with a button per screen.
- Inside the main app (main.py): AimanScreens(host=tw). There is no start window. Log out, Exit
  and Add Event use the main app's versions, and the main app decides who can open which screen.
"""

import sys
from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QGroupBox, QLabel, QMainWindow,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from theme import UI_DIR, apply_theme  # noqa: E402


def load(name):
    """Loads a screen from the ui folder."""
    return uic.loadUi(str(UI_DIR / f'{name}.ui'))


POWER_SCREENS = {
    'DelegateAccess': 'Request access',
    'ManageRequests': 'Manage requests (calendar owner)',
    'MyDelegates': 'My delegates (calendar owner)',
    'DelegatedCalendarView': 'Delegated calendar',
    'DelegatedScheduling': 'Delegated scheduling',
    'Notifications': 'Notifications',
}
ADMIN_SCREENS = {
    'AdminUsers': 'Manage users',
    'AdminCreateAdmin': 'Create Admin',
    'AdminWorkingHours': 'Default working hours',
    'AdminCategories': 'Categories',
}


class AimanScreens(QObject):
    """Keeps the ten screens and makes their buttons and menus do something."""

    def __init__(self, parent=None, host=None):
        super().__init__(parent)
        self.host = host
        self.windows = {}
        self.current_main = None
        self.home = None
        if host is None:
            self._build_launcher()

    def _build_launcher(self):
        self.home = QMainWindow()
        self.home.setWindowTitle('TimeWise - Aiman interim demo')
        self.home.resize(560, 680)
        central = QWidget()
        layout = QVBoxLayout(central)
        title = QLabel('TimeWise')
        title.setStyleSheet('font-size: 26px; font-weight: bold;')
        layout.addWidget(title)
        description = QLabel(
            'Aiman: Delegation and Admin screens\n'
            'Interim UI mockups - sample content, no database connection.\n'
            'Owner screens demonstrate the other side of a delegation request.'
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        for heading, screens in [('Delegation / Power User flow', POWER_SCREENS),
                                 ('Admin flow', ADMIN_SCREENS)]:
            group = QGroupBox(heading)
            group_layout = QVBoxLayout(group)
            for name, label in screens.items():
                button = QPushButton(label)
                button.setObjectName('open' + name)
                button.clicked.connect(lambda checked=False, target=name: self.open_screen(target))
                group_layout.addWidget(button)
            layout.addWidget(group)
        layout.addStretch()
        self.home.setCentralWidget(central)

    def show_home(self):
        """Run on its own, this goes back to the start window. Inside the main app, it closes this screen and
        leaves the Dashboard open."""
        if self.current_main is not None:
            if self.host is None:
                self.current_main.hide()
            else:
                self.current_main.close()
        self.current_main = None
        if self.home is not None:
            self.home.show()
            self.home.raise_()

    def open_screen(self, name, parent=None):
        """Opens one of the ten screens. A pop-up opens over `parent`, or else over the screen in front."""
        if name not in {**POWER_SCREENS, **ADMIN_SCREENS}:
            raise ValueError('Unknown Aiman screen: ' + name)
        window = self.windows.get(name)
        if window is None:
            window = load(name)
            self.windows[name] = window
            self._wire(window, name)
            if self.host is not None and isinstance(window, QMainWindow):
                self.host.windows.append(window)  # so Log out and Exit close this one too
        if isinstance(window, QDialog):
            # Open the pop-up over the window in front, and leave that window showing.
            owner = parent or self.current_main or self.home or self.host.screen
            window.setParent(owner, window.windowFlags())
            window.setWindowModality(Qt.WindowModality.WindowModal)
            window.show()
        else:
            if self.current_main is not None and self.current_main is not window:
                self.current_main.hide()
            if self.home is not None:
                self.home.hide()
            self.current_main = window
            window.show()
        window.raise_()
        window.activateWindow()
        return window

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Close and watched is self.current_main:
            self.show_home()
            return True
        return super().eventFilter(watched, event)

    def _notice(self, window, text):
        QMessageBox.information(window, 'TimeWise', text)

    def _connect(self, window, name, callback):
        control = window.findChild(QObject, name)
        if control is None:
            return
        signal = control.triggered if isinstance(control, QAction) else control.clicked
        signal.connect(lambda checked=False: callback())

    def _route(self, window, control, target):
        self._connect(window, control, lambda: self.open_screen(target))

    def _wire(self, window, name):
        if isinstance(window, QMainWindow) and self.host is None:
            window.installEventFilter(self)
            navigation = window.menuBar().addMenu('Screens')
            for heading, screens in [('Delegation', POWER_SCREENS),
                                     ('Admin', ADMIN_SCREENS)]:
                menu = navigation.addMenu(heading)
                for target, label in screens.items():
                    action = menu.addAction(label)
                    action.setObjectName('navigate' + target)
                    action.triggered.connect(lambda checked=False, destination=target:
                                             self.open_screen(destination))
            home_action = window.menuBar().addAction('Home')
            home_action.triggered.connect(self.show_home)

        routes = {
            'actionRequestAccess': 'DelegateAccess',
            'actionManageRequests': 'ManageRequests',
            'actionMyDelegates': 'MyDelegates',
            'actionUsers': 'AdminUsers',
            'actionCategories': 'AdminCategories',
            'actionWorkingHours': 'AdminWorkingHours',
            'actionCreateAdmin': 'AdminCreateAdmin',
            'createAdminButton': 'AdminCreateAdmin',
            'scheduleTaskButton': 'DelegatedScheduling',
        }
        for control, destination in routes.items():
            self._route(window, control, destination)
        if self.host is None:
            for control in ('actionClose', 'actionLogOut', 'backButton'):
                self._connect(window, control, self.show_home)
            self._connect(window, 'actionExit', QApplication.instance().quit)
        else:
            for control in ('actionClose', 'backButton'):
                self._connect(window, control, window.close)
            self._connect(window, 'actionLogOut', self.host.log_out)
            self._connect(window, 'actionExit', self.host.close_all)
        self._connect(window, 'actionAbout', lambda: self._notice(window,
                      'TimeWise manages events, tasks, habits, and delegated calendars.'))

        # The calendar starts as View Only, like in the report. The extra menu lets whoever
        # is presenting switch to Edit. It's only for the demo; it doesn't check real access.
        if name == 'DelegatedCalendarView':
            menu = window.menuBar().addMenu('Access level')
            for label, editable in [('View Only', False), ('Edit', True)]:
                action = menu.addAction(label)
                action.setObjectName('demoEdit' if editable else 'demoViewOnly')
                action.triggered.connect(lambda checked=False, edit=editable:
                                         self._set_permission(window, edit))
            self._set_permission(window, False)
            if self.host is None:
                self._connect(window, 'addEventButton', lambda: self._notice(window,
                              "The event form opens from the base app (app/main.py)."))
            else:
                self._connect(window, 'addEventButton', lambda: self.host.open_event(window))

        # OK and Cancel do nothing until we connect them here.
        box = window.findChild(QDialogButtonBox, 'buttonBox')
        if box is not None:
            box.rejected.connect(window.reject)
            if name in ('AdminCreateAdmin', 'AdminWorkingHours'):
                def accept_preview():
                    self._notice(window, 'Saved.')
                    window.accept()
                box.accepted.connect(accept_preview)

        messages = {
            'sendButton': 'Access request sent. TimeWise will notify the owner.',
            'cancelRequestButton': 'Request cancelled.',
            'approveButton': 'Request approved. The requester is now a Power User on your calendar.',
            'denyButton': 'Request denied.',
            'changeToEditButton': 'Access changed to Edit.',
            'changeToViewButton': 'Access changed to View Only.',
            'revokeButton': 'Access revoked.',
            'nextSlotButton': 'No other free slot before the deadline.',
            'confirmButton': 'TimeWise checked your access and the slot again, then saved the task, its time blocks '
                             'and the notification to Ahmed in one transaction.',
            'markAllButton': 'All notifications marked as read.',
            'suspendButton': 'Account suspended. TimeWise ended its delegations.',
            'reactivateButton': 'Account reactivated.',
            'deleteButton': 'Account marked Deleted. Its history is kept.',
            'addButton': 'Category added.',
            'Add': 'Category added.',
            'editButton': 'Category updated.',
            'hideButton': 'Category hidden. Existing items keep their label.',
            'actionAdd': 'Category added.',
            'actionEdit': 'Category updated.',
            'actionHide': 'Category hidden. Existing items keep their label.',
            'actionSuspend': 'Account suspended. TimeWise ended its delegations.',
            'actionReactivate': 'Account reactivated.',
            'actionDelete': 'Account marked Deleted. Its history is kept.',
            'actionMarkAllRead': 'All notifications marked as read.',
        }
        for control, message in messages.items():
            self._connect(window, control, lambda text=message: self._notice(window, text))

    @staticmethod
    def _set_permission(window, editable):
        window.scheduleTaskButton.setEnabled(editable)
        window.addEventButton.setEnabled(editable)
        access = 'Edit' if editable else 'View Only'
        window.accessLabel.setText('Your access: ' + access +
                                   ('. Editing controls are enabled.' if editable else
                                    '. Editing controls are disabled.'))


def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    screens = AimanScreens(app)
    screens.show_home()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
