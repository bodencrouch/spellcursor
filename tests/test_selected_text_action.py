"""Synthetic selected text only; no live capture or user desktop reads."""
import time
from pathlib import Path
from threading import Event
from unittest.mock import patch

from qtpy.QtWidgets import QApplication, QDialog, QCheckBox
from qtpy.QtCore import QTimer
from spellcursor.extensions.isolated_worker import Approval, SELECTION_READ_TEXT, run_extension
from spellcursor.ui.selected_text_action import SelectedTextAction, BUNDLED_SOURCE, _RUNNING

app = QApplication.instance() or QApplication([])


def pump_until(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.005)
    assert predicate()


def approve(parent, review, dialog_created=None):
    return Approval(review.source_sha256, True, frozenset({SELECTION_READ_TEXT}))


def test_bundled_source_present_and_no_execution_at_construction():
    assert BUNDLED_SOURCE.is_file()
    panel = SelectedTextAction()
    assert panel._job is None
    assert not panel.run_button.isEnabled()
    panel.close()


def test_background_real_worker_selected_text_plaintext():
    panel = SelectedTextAction()
    panel.set_selection('<b>only selected</b>')
    with patch('spellcursor.ui.selected_text_action.approve_extension', approve):
        panel.run_selected()
        panel.run_selected()  # Duplicate invocation does not start a second job.
        pump_until(lambda: panel._job is None)
    assert panel.result.toPlainText() == '<b>only selected</b>'
    pump_until(lambda: not _RUNNING)
    panel.close()


def test_cancel_before_queued_review_does_not_prompt():
    panel = SelectedTextAction()
    panel.set_selection('old private rows')
    with patch('spellcursor.ui.selected_text_action.approve_extension') as consent:
        panel.run_selected()
        panel.invalidate()
        pump_until(lambda: not _RUNNING)
        app.processEvents()
    consent.assert_not_called()
    assert panel.result.toPlainText() == ''
    panel.close()


def test_selection_replaced_during_review_denies_and_discards():
    panel = SelectedTextAction()
    panel.set_selection('old text')
    def changed(parent, review, dialog_created=None):
        panel.set_selection('new text')
        return approve(parent, review)
    with patch('spellcursor.ui.selected_text_action.approve_extension', changed):
        panel.run_selected()
        pump_until(lambda: not _RUNNING)
    assert panel.result.toPlainText() == ''
    assert panel._text == 'new text'
    panel.close()


def test_real_consent_starts_unchecked_and_cancel_denies():
    panel = SelectedTextAction()
    panel.set_selection('private')
    seen = []
    def cancel_dialog():
        dialog = app.activeModalWidget()
        if dialog is None:
            QTimer.singleShot(5, cancel_dialog)
            return
        seen.extend(box.isChecked() for box in dialog.findChildren(QCheckBox))
        dialog.reject()
    QTimer.singleShot(5, cancel_dialog)
    panel.run_selected()
    pump_until(lambda: panel._job is None)
    assert seen == [False, False]
    assert panel.result.toPlainText() == ''
    assert panel.status.text() == 'Extension: denied'
    pump_until(lambda: not _RUNNING)
    panel.close()


def test_runtime_cancel_running_worker(tmp_path):
    source = tmp_path / 'slow.py'
    source.write_text('import time\ndef run(context):\n time.sleep(30)\n return "late"\n')
    start = time.monotonic()
    result = run_extension(source, approve=lambda review: Approval(review.source_sha256, True),
        cancelled=lambda: time.monotonic() - start > .15)
    assert result.status == 'cancelled'
    assert time.monotonic() - start < 3


def test_runtime_cancel_before_execution_avoids_provider():
    provider = []
    result = run_extension(BUNDLED_SOURCE, approve=lambda review: approve(None, review),
        requested_capabilities=(SELECTION_READ_TEXT,),
        selected_text_provider=lambda: provider.append('called'), cancelled=lambda: True)
    assert result.status == 'cancelled'
    assert not provider


def test_native_snapshot_action_default_available_and_crop_invalidates():
    from qtpy.QtCore import QObject, Signal
    from qtpy.QtGui import QImage
    from spellcursor.app import SpellcursorController
    from spellcursor.model import PixelRect, RecognizedRow
    class Capture(QObject):
        image_ready = Signal(QImage)
        cancelled = Signal()
        failed = Signal(str)
        def cancel(self): pass
    class Ocr(QObject):
        recognized = Signal(int, object)
        failed = Signal(int, str)
        def cancel(self): pass
    controller = SpellcursorController(Capture(), Ocr(), standalone=False)
    image = QImage(100, 100, QImage.Format_RGB32)
    image.fill(0xffffff)
    controller.set_snapshot(image)
    generation = controller.model.generation
    controller.recognized(generation, [RecognizedRow(controller.capture_id, 0,
        'private', PixelRect(0, 0, 50, 20)), RecognizedRow(controller.capture_id, 1,
        'selected', PixelRect(0, 20, 50, 20))])
    controller.review.rows.item(1).setSelected(True)
    panel = controller.review.selected_text_action
    assert panel.run_button.isEnabled()
    assert panel._text == 'selected'
    controller.crop_changed(PixelRect(0, 0, 40, 40))
    assert not panel.run_button.isEnabled()
    assert panel._text == ''
    controller.close()


def test_close_cancels_pending_review_without_execution():
    panel = SelectedTextAction()
    panel.set_selection('private')
    with patch('spellcursor.ui.selected_text_action.approve_extension') as consent:
        panel.run_selected()
        panel.close()
        pump_until(lambda: not _RUNNING)
    consent.assert_not_called()
    assert panel.result.toPlainText() == ''


def test_application_shutdown_drains_active_job(tmp_path):
    import os
    import subprocess
    import sys
    source = tmp_path / 'sleep.py'
    source.write_text('import time\ndef run(context):\n time.sleep(30)\n return "late"\n')
    script = '''
import sys
from qtpy.QtWidgets import QApplication
from qtpy.QtCore import QTimer
from spellcursor.ui.selected_text_action import SelectedTextJob
from spellcursor.extensions.isolated_worker import Approval
app = QApplication([])
job = SelectedTextJob('', sys.argv[1])
def approve(review):
    job.decision = Approval(review.source_sha256, True)
    job.decided.set()
    QTimer.singleShot(150, app.quit)
job.review_requested.connect(approve)
app.aboutToQuit.connect(job.shutdown)
job.start()
QTimer.singleShot(2500, app.quit)
app.exec()
assert not job.isRunning(), 'Worker still running at application exit'
print('clean shutdown')
'''
    result = subprocess.run([sys.executable, '-c', script, str(source)],
        env=os.environ.copy(), capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert 'clean shutdown' in result.stdout


def test_repeated_consent_does_not_retain_source_dialogs():
    from qtpy.QtCore import QCoreApplication, QEvent
    from spellcursor.ui.extension_consent import approve_extension
    from spellcursor.extensions.isolated_worker import ReviewRequest
    panel = SelectedTextAction()
    request = ReviewRequest('digest', 'def run(context): return "ok"', (SELECTION_READ_TEXT,))
    for _ in range(3):
        answer = approve_extension(panel, request,
            dialog_created=lambda dialog: QTimer.singleShot(0, dialog.reject))
        assert answer is None
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        assert not panel.findChildren(QDialog)
    panel.close()


def test_frozen_build_disables_action_and_rejects_runtime(monkeypatch):
    import sys
    import pytest
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    panel = SelectedTextAction()
    panel.set_selection('selected')
    panel.run_selected()
    assert not panel.run_button.isEnabled()
    assert panel._job is None
    assert 'unavailable' in panel.status.text()
    with pytest.raises(RuntimeError, match='frozen builds'):
        run_extension(BUNDLED_SOURCE, approve=lambda request: approve(None, request))
    panel.close()
