r"""Aiman's linked interim UI mockups. Run with .venv\Scripts\python.exe aiman_demo.py.

Uses the existing editable Designer files. No database connection or authentication.
Ibad can keep an AimanScreens instance and call open_screen(screen_name) from his app.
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

APP_DIR = Path(__file__).resolve().parent / 'app'
sys.path.insert(0, str(APP_DIR))
from theme import UI_DIR, apply_theme


def load(name):
    """Use the repo's shared Designer files; no nested reference clone is needed."""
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
    """Owns the mockup windows and connects Designer signals to Python functions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.windows = {}
        self.current_main = None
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
        if self.current_main is not None:
            self.current_main.hide()
        self.current_main = None
        self.home.show()
        self.home.raise_()

    def open_screen(self, name):
        if name not in {**POWER_SCREENS, **ADMIN_SCREENS}:
            raise ValueError('Unknown Aiman screen: ' + name)
        window = self.windows.get(name)
        if window is None:
            window = load(name)
            self.windows[name] = window
            self._wire(window, name)
        if isinstance(window, QDialog):
            # Parent the dialog to the currently visible window; keep its owner on screen.
            window.setParent(self.current_main or self.home, window.windowFlags())
            window.setWindowModality(Qt.WindowModality.WindowModal)
            window.show()
        else:
            if self.current_main is not None and self.current_main is not window:
                self.current_main.hide()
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
        QMessageBox.information(window, 'TimeWise - UI mockup',
                                text + '\n\nUI preview only. No database changes were made.')

    def _connect(self, window, name, callback):
        control = window.findChild(QObject, name)
        if control is None:
            return
        signal = control.triggered if isinstance(control, QAction) else control.clicked
        signal.connect(lambda checked=False: callback())

    def _route(self, window, control, target):
        self._connect(window, control, lambda: self.open_screen(target))

    def _wire(self, window, name):
        window.setWindowTitle(window.windowTitle() + ' - UI mockup')
        if isinstance(window, QMainWindow):
            window.installEventFilter(self)
            window.statusBar().showMessage('UI mockup | Sample content | No database connection')
            navigation = window.menuBar().addMenu('Screens')
            for heading, screens in [('Delegation', POWER_SCREENS),
                                     ('Admin', ADMIN_SCREENS)]:
                menu = navigation.addMenu(heading)
                for target, label in screens.items():
                    action = menu.addAction(label)
                    action.setObjectName('navigate' + target)
                    action.triggered.connect(lambda checked=False, destination=target:
                                             self.open_screen(destination))
            home_action = window.menuBar().addAction('Demo home')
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
        for control in ('actionClose', 'actionLogOut', 'backButton'):
            self._connect(window, control, self.show_home)
        self._connect(window, 'actionExit', QApplication.instance().quit)
        self._connect(window, 'actionAbout', lambda: self._notice(window,
                      'TimeWise manages events, tasks, habits, and delegated calendars.'))

        # The report's calendar starts in View Only mode. Let the presenter switch
        # the sample permission explicitly, without claiming a real access check.
        if name == 'DelegatedCalendarView':
            menu = window.menuBar().addMenu('Demo permission')
            for label, editable in [('View Only', False), ('Edit', True)]:
                action = menu.addAction(label)
                action.setObjectName('demoEdit' if editable else 'demoViewOnly')
                action.triggered.connect(lambda checked=False, edit=editable:
                                         self._set_permission(window, edit))
            self._set_permission(window, False)
            self._connect(window, 'addEventButton', lambda: self._notice(window,
                          "The event form will be connected to Ibad's module during integration."))

        # Designer button boxes need explicit accept/reject connections in Python.
        box = window.findChild(QDialogButtonBox, 'buttonBox')
        if box is not None:
            box.rejected.connect(window.reject)
            if name in ('AdminCreateAdmin', 'AdminWorkingHours'):
                def accept_preview():
                    self._notice(window, 'This previews the form confirmation.')
                    window.accept()
                box.accepted.connect(accept_preview)

        messages = {
            'sendButton': 'This previews sending a calendar access request.',
            'cancelRequestButton': 'This previews cancelling a pending request.',
            'approveButton': 'Approval will grant the requested access and make the requester a Power User.',
            'denyButton': 'This previews denying the selected request.',
            'changeToEditButton': 'This previews changing a delegate to Edit access.',
            'changeToViewButton': 'This previews changing a delegate to View Only access.',
            'revokeButton': 'This previews revoking the selected delegation.',
            'nextSlotButton': 'The displayed slot is sample content; scheduling is planned for the final submission.',
            'confirmButton': 'Final submission: recheck permission and slot, then save the task, blocks, and notification in one transaction.',
            'openButton': 'The selected notification will open its related request or calendar item in the final app.',
            'markAllButton': 'This previews marking notifications as read.',
            'suspendButton': 'This previews suspending the selected account.',
            'reactivateButton': 'This previews reactivating the selected account.',
            'deleteButton': 'Deleting will mark the account Deleted and preserve its history.',
            'addButton': 'This previews adding a category.',
            'Add': 'This previews adding a category.',
            'editButton': 'This previews editing the selected category.',
            'hideButton': 'Hiding will keep the category label on existing items.',
            'actionRefresh': 'The tables currently show sample content from the Designer files.',
            'actionAdd': 'This previews adding a category.',
            'actionEdit': 'This previews editing the selected category.',
            'actionHide': 'This previews hiding the selected category.',
            'actionSuspend': 'This previews suspending the selected account.',
            'actionReactivate': 'This previews reactivating the selected account.',
            'actionDelete': 'This previews marking the selected account Deleted.',
            'actionMarkAllRead': 'This previews marking notifications as read.',
            'actionShowAll': 'This previews showing all notifications.',
            'actionShowUnread': 'This previews showing unread notifications.',
            'actionPrevWeek': 'The calendar currently shows a fixed sample week.',
            'actionNextWeek': 'The calendar currently shows a fixed sample week.',
            'actionToday': 'The calendar currently shows a fixed sample week.',
        }
        for control, message in messages.items():
            self._connect(window, control, lambda text=message: self._notice(window, text))

    @staticmethod
    def _set_permission(window, editable):
        window.scheduleTaskButton.setEnabled(editable)
        window.addEventButton.setEnabled(editable)
        access = 'Edit' if editable else 'View Only'
        window.accessLabel.setText('Sample permission: ' + access +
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
