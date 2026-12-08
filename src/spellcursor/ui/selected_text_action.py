"""Default-available, explicit selected-text action for the snapshot host.

No startup execution, discovery, capture grant, or saved Python approval. The
bundled source runs through the public runtime with the same consent as any
trusted source. Cancellation is best-effort process-group cleanup, not a sandbox.
"""
from pathlib import Path
from threading import Event

from qtpy.QtCore import QThread, Signal, QSaveFile, QIODevice
from qtpy.QtWidgets import QWidget, QVBoxLayout, QPushButton, QPlainTextEdit, QLabel, QApplication, QFileDialog

from spellcursor.ui.extension_consent import approve_extension
from spellcursor.extensions.isolated_worker import SELECTION_READ_TEXT, RunResult, run_extension, runtime_available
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
        self._selection_revision = 0
        self._saving = False
        self._destroyed = False
        self.destroyed.connect(lambda: setattr(self, '_destroyed', True))
        self._available = runtime_available() and BUNDLED_SOURCE.is_file()
        self._job = None
        self._dialog = None
        layout = QVBoxLayout(self)
        self.save_button = QPushButton('Save selected text…')
        self.save_button.setAccessibleName('Save selected OCR rows to a local UTF-8 text file')
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save_selected)
        layout.addWidget(self.save_button)
        self.save_status = QLabel('Saves only the selected OCR rows, after you choose a file.')
        self.save_status.setWordWrap(True)
        layout.addWidget(self.save_status)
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
            'Use a supported Linux package or POSIX source/wheel installation; '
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
        if text:
            self.save_status.setText('Ready to save selected OCR rows as a local UTF-8 text file.')
        self.save_button.setEnabled(bool(text) and not self._saving)
        self.run_button.setEnabled(self._available and bool(text))

    def invalidate(self):
        self._selection_revision += 1
        self.save_button.setEnabled(False)
        self.save_status.setText('Select OCR rows to save as a local UTF-8 text file.')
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

    def save_selected(self):
        if self._saving or not self._text:
            return
        revision, text = self._selection_revision, self._text
        self._saving = True
        self.save_button.setEnabled(False)
        try:
            path, _ = QFileDialog.getSaveFileName(
                self, 'Save selected OCR text locally', 'spellcursor-selection.txt',
                'UTF-8 text (*.txt)')
            # The file picker runs a nested event loop. A moved region, new
            # selection or closed review must not export stale private text.
            if self._destroyed:
                return
            if revision != self._selection_revision:
                self.save_status.setText('Selection changed. Review and save again.')
                return
            if not path:
                return
            output = QSaveFile(path)
            output.setDirectWriteFallback(False)
            try:
                data = text.encode('utf-8')
                if not output.open(QIODevice.WriteOnly):
                    raise OSError('Could not open the selected file')
                if output.write(data) != len(data):
                    output.cancelWriting()
                    raise OSError('Could not write all selected text')
                if not output.commit():
                    raise OSError('Could not finish saving selected text')
            except (OSError, UnicodeError):
                output.cancelWriting()
                self.save_status.setText('Text was not saved. Choose another file and try again.')
                return
            self.save_status.setText('Selected text saved locally as UTF-8.')
        finally:
            self._saving = False
            if not self._destroyed:
                self.save_button.setEnabled(bool(self._text))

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
