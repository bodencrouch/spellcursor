"""Default-available, explicit selected-text action for the snapshot host.

No startup execution, discovery, capture grant, or saved Python approval. The
bundled source runs through the public runtime with the same consent as any
trusted source. Cancellation is best-effort process-group cleanup, not a sandbox.
"""
from pathlib import Path
from threading import Event

from qtpy.QtCore import QThread, Signal
from qtpy.QtWidgets import QWidget, QVBoxLayout, QPushButton, QPlainTextEdit, QLabel, QApplication

from .extension_consent import approve_extension
from .extension_runtime import SELECTION_READ_TEXT, RunResult, run_extension, runtime_available
import spellcursor_extensions

BUNDLED_SOURCE = Path(spellcursor_extensions.__file__).with_name('selected_text.py')
# Retain threads until they finish even if their window is destroyed. Qt slots
# attached to a destroyed receiver disconnect automatically.
_RUNNING = set()


class SelectedTextJob(QThread):
    review_requested = Signal(object)
    result_ready = Signal(object)

    def __init__(self, text, source=BUNDLED_SOURCE):
        super().__init__()
        self.text = text
        self.source = source
        self.stopped = Event()
        self.decided = Event()
        self.decision = None

    def cancel(self):
        self.stopped.set()
        self.decided.set()

    def shutdown(self):
        self.cancel()
        self.wait(1500)

    def approve(self, review):
        if self.stopped.is_set():
            return None
        self.review_requested.emit(review)
        self.decided.wait()
        return None if self.stopped.is_set() else self.decision

    def run(self):
        try:
            result = run_extension(self.source, approve=self.approve,
                requested_capabilities=(SELECTION_READ_TEXT,),
                selected_text_provider=lambda: self.text,
                cancelled=self.stopped.is_set)
        except (OSError, ValueError, RuntimeError, TypeError) as error:
            result = RunResult('error', '', error=type(error).__name__)
        finally:
            self.text = ''
        self.result_ready.emit(result)


class SelectedTextAction(QWidget):
    """Host UI. Selection changes cancel work and discard old results."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ''
        self._available = runtime_available() and BUNDLED_SOURCE.is_file()
        self._job = None
        self._dialog = None
        layout = QVBoxLayout(self)
        self.run_button = QPushButton('Review selected-text extension…')
        self.run_button.setAccessibleName('Review bundled Python extension for selected OCR text')
        self.run_button.setEnabled(False)
        self.run_button.clicked.connect(self.run_selected)
        layout.addWidget(self.run_button)
        self.cancel_button = QPushButton('Cancel extension')
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)
        layout.addWidget(self.cancel_button)
        self.status = QLabel(
            'Bundled extension · runs only with one-time approval' if self._available else
            'Python extension unavailable in this packaged build or platform. '
            'Use a complete Linux AppImage or POSIX source/wheel installation; '
            'snapshot OCR and magnification still work.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setAccessibleName('Selected-text extension result, plain text')
        self.result.setMaximumHeight(110)
        layout.addWidget(self.result)

    def set_selection(self, text):
        self.invalidate()
        self._text = text
        self.run_button.setEnabled(self._available and bool(text))

    def invalidate(self):
        self.cancel()
        self._text = ''
        self.result.clear()
        self.run_button.setEnabled(False)

    def cancel(self):
        if self._job is not None:
            self._job.cancel()
            self._job = None
            self.status.setText('Extension cancelled · result discarded')
        if self._dialog is not None:
            self._dialog.reject()
        self.cancel_button.setEnabled(False)
        self.run_button.setEnabled(self._available and bool(self._text))

    def run_selected(self):
        if not self._available or self._job is not None or not self._text:
            return
        self.result.clear()
        job = SelectedTextJob(self._text)
        self._job = job
        _RUNNING.add(job)
        job.finished.connect(lambda: _RUNNING.discard(job))
        job.finished.connect(job.deleteLater)
        self.destroyed.connect(job.cancel)
        QApplication.instance().aboutToQuit.connect(job.shutdown)
        job.review_requested.connect(self.review)
        job.result_ready.connect(self.completed)
        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.status.setText('Review exact code and selected-text permission')
        job.start()

    def review(self, request):
        job = self.sender()
        if job is not self._job or job.stopped.is_set():
            job.cancel()
            return
        try:
            decision = approve_extension(self, request,
                dialog_created=lambda dialog: setattr(self, '_dialog', dialog))
            if job is self._job and not job.stopped.is_set():
                job.decision = decision
                self.status.setText('Running approved extension…' if decision else 'Extension denied')
        finally:
            self._dialog = None
            job.decided.set()

    def completed(self, result):
        if self.sender() is not self._job:
            return
        self._job = None
        self.cancel_button.setEnabled(False)
        self.run_button.setEnabled(self._available and bool(self._text))
        self.result.setPlainText(result.text if result.status == 'ok' else '')
        self.status.setText('Extension: ' + result.status +
                           ((' (' + result.error + ')') if result.error else ''))

    def closeEvent(self, event):
        self.invalidate()
        super().closeEvent(event)
