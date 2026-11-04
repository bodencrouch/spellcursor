"""Read-only desktop-input readiness UI. Never opens an input session."""
import re
import sys

from .qt_dbus import completed_reply

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout

try:
    from qtpy.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusVariant
except ImportError:
    QDBusConnection = None


class InputStatusDialog(QDialog):
    """Explicit refresh only; discovery is neither a permission nor an input action."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Desktop input readiness')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumWidth(420)
        self._watcher = None
        self._closed = False
        self._bus = None
        layout = QVBoxLayout(self)
        intro = QLabel(
            'Check whether this desktop advertises an input portal. This does not '
            'request permission, share your screen, or send keys or clicks.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.status = QLabel('Not checked. No input session is open.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        limitations = QLabel(
            'Input actions are not enabled in this UI. Keyboard actions still need '
            'an explicit target and permission for each action. Pointer actions '
            'also need verified display mapping and physical-user takeover handling. '
            'Literal text and accessibility activation have no portal fallback.')
        limitations.setWordWrap(True)
        layout.addWidget(limitations)
        self.refresh_button = QPushButton('Check desktop support')
        self.refresh_button.clicked.connect(self.refresh)
        layout.addWidget(self.refresh_button)
        close = QPushButton('Close')
        close.clicked.connect(self.close)
        layout.addWidget(close)

    def refresh(self):
        if self._closed or self._watcher is not None:
            return
        if not sys.platform.startswith('linux'):
            self.status.setText('No desktop-input backend is integrated for this platform.')
            return
        if QDBusConnection is None:
            self.status.setText('QtDBus is unavailable. Desktop-input support cannot be checked.')
            return
        self._bus = QDBusConnection.sessionBus()
        if not self._bus.isConnected():
            self.status.setText('No session bus is available. No input session was opened.')
            return
        self.refresh_button.setEnabled(False)
        self.status.setText('Checking the running portal…')
        self._call('org.freedesktop.DBus', '/org/freedesktop/DBus',
                   'org.freedesktop.DBus', 'GetNameOwner',
                   ['org.freedesktop.portal.Desktop'], self._owner_ready)

    def _call(self, service, path, interface, method, arguments, callback):
        try:
            message = QDBusMessage.createMethodCall(service, path, interface, method)
            message.setAutoStartService(False)
            message.setArguments(arguments)
            watcher = QDBusPendingCallWatcher(self._bus.asyncCall(message, 5000), self)
            self._watcher = watcher
            def finished(done):
                if self._closed or self._watcher is not done:
                    return
                self._watcher = None
                try:
                    callback(completed_reply(done))
                except (TypeError, ValueError, RuntimeError, AttributeError):
                    self._finish('The desktop returned an unreadable capability response.')
                finally:
                    done.deleteLater()
            watcher.finished.connect(finished)
        except (TypeError, ValueError, RuntimeError, AttributeError):
            self._finish('The desktop-input support check could not be started.')

    def _finish(self, message):
        self.status.setText(message + '\nNo input session was opened.')
        self.refresh_button.setEnabled(True)

    def _owner_ready(self, watcher):
        if watcher.isError():
            self._finish('Could not determine whether a desktop portal is running. '
                         'The service may be absent, inaccessible, or unresponsive. '
                         'This check does not start services.')
            return
        args = watcher.reply().arguments()
        owner = args[0] if len(args) == 1 else None
        if not isinstance(owner, str) or not re.fullmatch(r':[0-9]+\.[0-9]+', owner):
            self._finish('The desktop portal returned an invalid service identity.')
            return
        self._call(owner, '/org/freedesktop/portal/desktop',
                   'org.freedesktop.DBus.Properties', 'Get',
                   ['org.freedesktop.portal.RemoteDesktop', 'AvailableDeviceTypes'],
                   self._devices_ready)

    def _devices_ready(self, watcher):
        if watcher.isError():
            self._finish('Could not read RemoteDesktop capabilities from the running portal.')
            return
        args = watcher.reply().arguments()
        value = args[0] if len(args) == 1 else None
        if isinstance(value, QDBusVariant):
            value = value.variant()
        if type(value) is not int or not 0 <= value < 2**32:
            self._finish('The desktop returned an invalid device capability mask.')
            return
        names = [name for bit, name in ((1, 'keyboard'), (2, 'pointer'), (4, 'touchscreen')) if value & bit]
        advertised = ', '.join(names) if names else 'no recognized input devices'
        self._finish('Portal advertises: ' + advertised + '. This is a snapshot, not a grant '
                     'or proof that Spellcursor can control an application. Desktop support can change.')

    def done(self, result):
        self._closed = True
        self._watcher = None
        super().done(result)

    def closeEvent(self, event):
        # These are read-only calls with no Request/Session resources to close.
        self._closed = True
        self._watcher = None
        super().closeEvent(event)
