"""Explicit one-shot keyboard permission check; never injects desktop input."""
import sys
from qtpy.QtCore import QThread, Signal, Qt
from qtpy.QtWidgets import QDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout


class _PermissionWorker(QThread):
    result = Signal(str)

    def __init__(self, transport, parent=None):
        super().__init__(parent)
        self.transport = transport

    def run(self):
        from .linux_portal_input import PortalBackend
        backend = PortalBackend(self.transport)
        message = ''
        granted = False
        cleanup_error = None
        try:
            backend.start(permission_to_prompt=True, pointer=False)
            granted = True
        except BaseException as error:
            message = ('Permission setup did not complete: ' + str(error)
                       + '\nRemote dialog/session cleanup is not independently verified.')
        finally:
            try:
                backend.close()
            except BaseException as error:
                cleanup_error = error
        if granted:
            message = ('Keyboard permission was granted and the temporary session was closed. No keys were sent.'
                       if cleanup_error is None else
                       'Keyboard permission was granted, but cleanup could not be confirmed. No keys were sent.')
        if cleanup_error is not None:
            message += '\nCleanup could not be confirmed: ' + str(cleanup_error)
        self.result.emit(message)


class InputPermissionDialog(QDialog):
    """One attempt per panel; closing while busy requests cancellation and waits."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Check keyboard permission')
        self.setMinimumWidth(450)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._worker = None
        self._transport = None
        self._cancelled = False
        self._result = ''
        layout = QVBoxLayout(self)
        text = QLabel(
            'This check asks the desktop for temporary keyboard control, then closes '
            'the session immediately. It sends no keys, requests no pointer or screen '
            'sharing, and saves no permission token. Granting this check does not '
            'authorize future input actions.')
        text.setWordWrap(True)
        layout.addWidget(text)
        self.status = QLabel('No session is open.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.start_button = QPushButton('Request temporary keyboard permission…')
        self.start_button.clicked.connect(self.start_check)
        self.start_button.setEnabled(sys.platform.startswith('linux'))
        layout.addWidget(self.start_button)
        self.close_button = QPushButton('Close')
        self.close_button.clicked.connect(self.close)
        layout.addWidget(self.close_button)

    def busy(self):
        return self._worker is not None

    def start_check(self):
        if self._worker is not None or not self.start_button.isEnabled():
            return
        answer = QMessageBox.question(self, 'Open desktop permission dialog?',
            'Allow Spellcursor to ask your desktop for keyboard-control permission for this '
            'check only? The session will close immediately; no keys will be sent.',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        self.start_button.setEnabled(False)
        try:
            from .portal_dbus import DBusPortalTransport
            self._transport = DBusPortalTransport(timeout=60.0)
            worker = _PermissionWorker(self._transport, self)
            self._worker = worker
            worker.result.connect(self._received_result)
            worker.finished.connect(self._finished)
            self.status.setText('Waiting for the desktop. Cancel stops this attempt; dismissal waits for cleanup.')
            self.close_button.setText('Cancel')
            worker.start()
        except (ImportError, RuntimeError, ValueError) as error:
            self._worker = None
            self.status.setText('Could not start the permission check: ' + str(error))

    def _received_result(self, message):
        self._result = message

    def _finished(self):
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        message = self._result or 'The permission worker stopped without a result; cleanup is unconfirmed.'
        if self._cancelled:
            message = 'Cancelled locally. ' + message + '\nIf the desktop dialog remains open, close it there.'
        self.status.setText(message)
        self.close_button.setText('Close')

    def _request_close(self):
        if not self.busy():
            return True
        if not self._cancelled:
            self._cancelled = True
            self._transport.request_cancel()
            self.status.setText('Cancelling; waiting for the permission worker to disconnect. '
                                'You can also dismiss the desktop permission dialog directly.')
            self.close_button.setText('Waiting for cleanup…')
        return False

    def reject(self):
        if self._request_close():
            super().reject()

    def closeEvent(self, event):
        if self._request_close():
            super().closeEvent(event)
        else:
            event.ignore()
