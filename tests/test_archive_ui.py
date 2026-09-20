import csv
import io
import json
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from spellcursor.archive import ArchiveWindow, save_text
from spellcursor.journal import Journal

APP = QApplication.instance() or QApplication([])


def test_archive_history_selection_and_safe_io(tmp_path):
    app = APP
    journal = Journal(tmp_path / 'journal.sqlite')
    first = journal.observe('room', 'message', 'old <text>', author='Ada', source_time='source stamp')
    second = journal.observe('room', 'message', 'new text')
    other = journal.observe('elsewhere', 'other', 'invisible')
    window = ArchiveWindow(journal)
    assert window.records.count() == 3
    assert 'source stamp' in window.records.item(0).text()
    window.records.item(0).setSelected(True)
    window.records.item(1).setSelected(True)
    assert journal.selected('spellcursor:archive-selection') == [first, second]
    assert [r['version_id'] for r in json.loads(window.export_selected('json'))['observations']] == [first, second]
    assert window.export_selected('txt') == 'old <text>\nnew text'
    assert [r['version_id'] for r in csv.DictReader(io.StringIO(window.export_selected('csv')))] == [first, second]
    window.copy_selected('html')
    assert app.clipboard().mimeData().hasHtml()
    assert '&lt;text&gt;' in app.clipboard().mimeData().html()
    assert app.clipboard().text() == 'old <text>\nnew text'
    restored = ArchiveWindow(journal)
    assert len(restored.records.selectedItems()) == 2
    restored.filter.setText('old <text>')
    assert restored.export_selected('txt') == 'old <text>'
    restored.filter.setText('')
    assert other not in [i.data(256)['version_id'] for i in restored.records.selectedItems()]
    before = journal.observations()
    assert restored.import_data('{broken') is False
    assert journal.observations() == before
    assert 'Import failed' in restored.status.text()
    fresh = dict(before[0], version_id='new imported version')
    conflict = dict(before[0], text='conflicting existing version')
    assert restored.import_data(json.dumps({'schema_version': 1, 'observations': [fresh, conflict]})) is False
    assert journal.observations() == before
    assert restored.import_data(json.dumps({'schema_version': 1, 'observations': [fresh]})) is True
    assert restored.records.count() == 4
    target = tmp_path / 'export.txt'
    save_text(target, 'preserved')
    assert target.stat().st_mode & 0o777 == 0o600
    try:
        save_text(target, '\ud800')
    except UnicodeEncodeError:
        pass
    assert target.read_text() == 'preserved'
    app.clipboard().clear()
    window.close()
    restored.close()
    journal.close()


def test_empty_archive(tmp_path):
    journal = Journal(tmp_path / 'empty.sqlite')
    window = ArchiveWindow(journal)
    assert 'No observations stored' in window.status.text()
    assert not window.copy_button.isEnabled()
    assert not window.save_button.isEnabled()
    window.close()
    journal.close()
