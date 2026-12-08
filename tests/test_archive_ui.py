import csv
import io
import json
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from qtpy.QtWidgets import QApplication
from spellcursor.ui.archive import ArchiveWindow, save_text
from spellcursor.storage.journal import Journal

APP = QApplication.instance() or QApplication([])


def test_history_pages_filter_all_rows_and_preserve_hidden_selection(tmp_path, monkeypatch):
    from spellcursor.ui.archive import PAGE_SIZE, SELECTION_SCOPE
    from spellcursor.storage.journal import export_records

    journal = Journal(tmp_path / 'journal.sqlite')
    first = journal.observe('room', '0', 'first row')
    template = journal.observations()[0]
    records = [dict(template, version_id=f'version-{index}', message_id=str(index),
                    text='Straße 100%_' if index == PAGE_SIZE else f'row {index}')
               for index in range(1, PAGE_SIZE + 2)]
    journal.import_json(export_records(records, 'json'))
    hidden = records[-1]['version_id']
    journal.set_selected(SELECTION_SCOPE, [hidden])
    window = ArchiveWindow(journal)
    assert window.records.count() == PAGE_SIZE
    assert window.load_more_button.isEnabled()
    window.records.item(0).setSelected(True)
    assert journal.selected(SELECTION_SCOPE) == [hidden, first]
    window.load_more_button.click()
    assert window.records.count() == PAGE_SIZE + 2
    assert not window.load_more_button.isEnabled()
    assert window.records.item(PAGE_SIZE + 1).isSelected()
    window.filter.setText('STRASSE 100%_')
    assert window.records.count() == 1
    window.records.item(0).setSelected(True)
    assert set(journal.selected(SELECTION_SCOPE)) == {hidden, first, records[-2]['version_id']}
    window.filter.setText('100%_no_match')
    assert window.records.count() == 0
    assert window.copy_button.isEnabled()
    assert len(json.loads(window.export_selected('json'))['observations']) == 3
    window.filter.clear()
    assert window.records.count() == PAGE_SIZE
    assert window.records.item(0).isSelected()
    exported = []
    monkeypatch.setattr(window, '_save', lambda _title, _file, _format, serialize: exported.append(serialize()))
    window.export_archive()
    assert len(json.loads(exported[0])['observations']) == PAGE_SIZE + 2
    window.close()
    journal.close()


def test_filtered_selection_preserves_hidden_ids_and_visible_deselection(tmp_path):
    from spellcursor.ui.archive import SELECTION_SCOPE

    journal = Journal(tmp_path / 'journal.sqlite')
    hidden = journal.observe('room', '1', 'hidden apple')
    visible = journal.observe('room', '2', 'visible banana')
    window = ArchiveWindow(journal)
    window.records.item(0).setSelected(True)
    window.filter.setText('visible banana')
    window.records.item(0).setSelected(True)
    assert journal.selected(SELECTION_SCOPE) == [hidden, visible]
    window.records.item(0).setSelected(False)
    assert journal.selected(SELECTION_SCOPE) == [hidden]
    window.filter.clear()
    assert window.records.item(0).isSelected()
    assert not window.records.item(1).isSelected()
    window.close()
    journal.close()


def test_save_text_protects_database_and_aliases(tmp_path):
    import pytest

    journal = Journal(tmp_path / 'journal.sqlite')
    journal.observe('room', '1', 'preserved')
    before = journal.path.read_bytes()
    symbolic = tmp_path / 'symbolic.txt'
    symbolic.symlink_to(journal.path)
    hardlink = tmp_path / 'hardlink.txt'
    os.link(journal.path, hardlink)
    for path in (journal.path, symbolic, hardlink):
        with pytest.raises(ValueError, match='live journal'):
            save_text(path, 'overwrite', protected_path=journal.path)
        assert journal.path.read_bytes() == before
    assert journal.observations()[0]['text'] == 'preserved'
    journal.close()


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
    assert restored.export_selected('txt') == 'old <text>\nnew text'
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
    if os.name == "posix":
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


def test_failed_selection_save_restores_the_visible_export_selection(tmp_path, monkeypatch):
    journal = Journal(tmp_path / 'failure.sqlite')
    journal.observe('room','1','One');journal.observe('room','2','Two')
    window = ArchiveWindow(journal)
    window.records.item(0).setSelected(True)
    def fail(*args):raise OSError('Disk full')
    monkeypatch.setattr(journal,'set_selected',fail)
    window.records.item(1).setSelected(True)
    assert not window.records.item(1).isSelected()
    assert window.records.item(0).isSelected()
    assert window.export_selected('txt') == 'One'
    assert 'Could not preserve selection' in window.status.text()
    window.close();journal.close()
