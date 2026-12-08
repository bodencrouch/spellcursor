import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from qtpy.QtWidgets import QApplication, QMessageBox
from spellcursor.storage.journal import Journal
from spellcursor.ui.notes import NoteEditor, NotesWindow, export_notes, import_notes

APP=QApplication.instance() or QApplication([])


def test_editor_collection_persistence_and_portable_notes(tmp_path):
    j=Journal(tmp_path/'a.sqlite');v=j.observe('room-a','1','Question')
    editor=NoteEditor(j,j.versions([v])[0]);editor.notes.setPlainText('Follow up')
    editor.analysis.setPlainText('Hypothesis, not fact');editor.focus.setText('One question')
    editor.parked.setPlainText('Keep private');editor.tags.setText('Group, group')
    assert editor.save()
    j.observe('room-a','1','Revised question')
    latest=j.latest('room-a',['1'])[0];again=NoteEditor(j,latest)
    assert again.basis['text']=='Question' and again.notes.toPlainText()=='Follow up'
    other=j.observe('room-b','1','Other');j.save_annotation('room-b','1',other,notes='Other note',tags=['Group'])
    collection=NotesWindow(j);collection.tag.setText('GROUP');assert collection.records.count()==2
    collection.filter.setText('Hypothesis');assert collection.records.count()==1
    data=export_notes(j);restored=Journal(tmp_path/'b.sqlite');assert import_notes(restored,data)==2
    assert export_notes(restored)==data and import_notes(restored,data)==0
    editor.close();again.close();collection.close();j.close();restored.close()


def test_failed_editor_save_keeps_draft(tmp_path,monkeypatch):
    j=Journal(tmp_path/'a.sqlite');v=j.observe('room','1','Message')
    editor=NoteEditor(j,j.versions([v])[0]);editor.notes.setPlainText('Unsaved draft')
    def fail(*args,**kwargs):raise OSError('no space')
    monkeypatch.setattr(j,'save_annotation',fail)
    assert not editor.save()
    assert editor.notes.toPlainText()=='Unsaved draft' and 'no space' in editor.status.text()
    assert j.annotation('room','1') is None
    editor.notes.clear();editor.close();j.close()


def test_stale_editor_preserves_both_saved_note_and_draft(tmp_path):
    j=Journal(tmp_path/'a.sqlite');v=j.observe('room','1','Message')
    basis=j.versions([v])[0]
    first=NoteEditor(j,basis);stale=NoteEditor(j,basis)
    first.notes.setPlainText('Saved in first editor');assert first.save()
    stale.notes.setPlainText('Unsaved in second editor');assert not stale.save()
    assert j.annotation('room','1')['notes']=='Saved in first editor'
    assert stale.notes.toPlainText()=='Unsaved in second editor'
    assert 'changed elsewhere' in stale.status.text()
    stale.notes.clear();first.close();stale.close();j.close()


def test_editor_preserves_long_imported_fields_on_unrelated_save(tmp_path):
    j=Journal(tmp_path/'a.sqlite');v=j.observe('room','1','Message')
    focus='f'*40000;tag='t'*40000
    j.save_annotation('room','1',v,focus=focus,tags=[tag])
    e=NoteEditor(j,j.versions([v])[0]);e.notes.setPlainText('Unrelated change');assert e.save()
    assert j.annotation('room','1')['focus']==focus and j.annotation('room','1')['tags']==[tag]
    e.close();j.close()


def test_parent_close_cancel_and_failed_save_preserve_draft(tmp_path,monkeypatch):
    j=Journal(tmp_path/'a.sqlite');v=j.observe('room','1','Message');j.save_annotation('room','1',v)
    library=NotesWindow(j);library.records.setCurrentRow(0);library.open_current()
    editor=library.editor;editor.notes.setPlainText('Private draft')
    monkeypatch.setattr(QMessageBox,'question',lambda *args:QMessageBox.Cancel)
    assert not library.close() and editor.isVisible()
    def fail(*args,**kwargs):raise OSError('full')
    monkeypatch.setattr(j,'save_annotation',fail)
    monkeypatch.setattr(QMessageBox,'question',lambda *args:QMessageBox.Save)
    assert not library.close() and editor.notes.toPlainText()=='Private draft'
    monkeypatch.setattr(QMessageBox,'question',lambda *args:QMessageBox.Discard)
    assert library.close() and j.annotation('room','1')['notes']==''
    j.close()
