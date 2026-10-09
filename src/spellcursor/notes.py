"""Private, message-linked reflection and cross-conversation retrieval."""
import json
import uuid
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QPlainTextEdit, QVBoxLayout)

from .archive import PAGE_SIZE, save_text
from .journal import normalized_tags, _observation_time


def export_notes(journal):
    notes = []
    for record in journal.annotations():
        basis = journal.versions([record['basis_version_id']])[0]
        notes.append(dict(conversation=record['scope'],messageId=record['message_id'],
            basis=dict(author=basis['author'],sourceTime=basis['source_time'],text=basis['text']),
            notes=record['notes'],analysis=record['analysis'],currentFocus=record['focus'],
            parkedThoughts=record['parked'],tags=record['tags'],
            updatedAt=_observation_time(record['updated_at']).isoformat(timespec='milliseconds').replace('+00:00','Z')))
    return json.dumps({'schema':'spellcursor-notes-v1','notes':notes},ensure_ascii=False,indent=2)


def import_notes(journal, text):
    data=json.loads(text)
    if not isinstance(data,dict) or set(data)!={'schema','notes'} or data['schema']!='spellcursor-notes-v1' or not isinstance(data['notes'],list):
        raise ValueError('unsupported notes archive')
    required={'conversation','messageId','basis','notes','analysis','currentFocus','parkedThoughts','tags','updatedAt'}
    seen=set();incoming=[];observations=[]
    existing={(r['conversation'],r['messageId']):r for r in json.loads(export_notes(journal))['notes']}
    for record in data['notes']:
        if not isinstance(record,dict) or set(record)!=required:
            raise ValueError('invalid note fields')
        if any(not isinstance(record[f],str) for f in required-{'basis','tags'}):
            raise ValueError('note fields must be strings')
        basis=record['basis']
        if not isinstance(basis,dict) or set(basis)!={'author','sourceTime','text'} or any(not isinstance(v,str) for v in basis.values()):
            raise ValueError('invalid note basis')
        stamp=_observation_time(record['updatedAt']).isoformat(timespec='milliseconds').replace('+00:00','Z')
        if stamp!=record['updatedAt']:
            raise ValueError('note date must use UTC milliseconds')
        key=(record['conversation'],record['messageId'])
        if not all(key) or key in seen or record['tags']!=normalized_tags(record['tags']):
            raise ValueError('invalid or duplicate note identity/tags')
        seen.add(key)
        if key in existing:
            if existing[key]!=record:
                raise ValueError('conflicting annotation; existing note preserved')
            continue
        version_id=str(uuid.uuid4())
        observations.append(dict(version_id=version_id,scope=key[0],message_id=key[1],text=basis['text'],
            author=basis['author'],source_time=basis['sourceTime'],source='notes-import',identity='imported',observed_at=record['updatedAt']))
        incoming.append(dict(scope=key[0],message_id=key[1],basis_version_id=version_id,notes=record['notes'],analysis=record['analysis'],
            focus=record['currentFocus'],parked=record['parkedThoughts'],tags=record['tags'],updated_at=record['updatedAt']))
    journal.import_json(json.dumps({'schema_version':2,'observations':observations,'annotations':incoming}))
    return len(incoming)


class NoteEditor(QDialog):
    saved = Signal()

    def __init__(self, journal, basis, parent=None):
        super().__init__(parent)
        self.journal=journal
        self.scope,self.message_id=basis['scope'],basis['message_id']
        record=journal.annotation(self.scope,self.message_id)
        self.basis=journal.versions([record['basis_version_id']])[0] if record else basis
        self.setWindowTitle('Message notes');self.resize(620,680)
        layout=QVBoxLayout(self)
        source=QPlainTextEdit();source.setReadOnly(True);source.setMaximumHeight(120)
        source.setAccessibleName('Captured message basis')
        source.setPlainText(f"{self.basis['author']} · {self.basis['source_time']}\n{self.basis['text']}")
        layout.addWidget(source)
        reference=QLabel(f'Conversation: {self.scope}\nMessage: {self.message_id}\nCaptured version: {self.basis["version_id"]}')
        reference.setTextFormat(Qt.PlainText);reference.setWordWrap(True);reference.setTextInteractionFlags(Qt.TextSelectableByMouse|Qt.TextSelectableByKeyboard)
        layout.addWidget(reference)
        hint=QLabel('Your analysis is an interpretation, not a fact about the other person. Nothing here is sent to Discord.')
        hint.setWordWrap(True);layout.addWidget(hint)
        form=QFormLayout();layout.addLayout(form)
        self.notes=QPlainTextEdit();self.analysis=QPlainTextEdit();self.focus=QLineEdit();self.parked=QPlainTextEdit();self.tags=QLineEdit()
        self.focus.setMaxLength(2147483647);self.tags.setMaxLength(2147483647)
        for label,field in [('Notes',self.notes),('Analysis (interpretation, not fact)',self.analysis),('Current focus (one thing to resolve)',self.focus),('Parked thoughts (private; not sent)',self.parked),('Tags (comma-separated)',self.tags)]:
            field.setAccessibleName(label);form.addRow(label,field)
            if isinstance(field,QPlainTextEdit):field.setMaximumHeight(100)
        if record:
            self.notes.setPlainText(record['notes']);self.analysis.setPlainText(record['analysis']);self.focus.setText(record['focus'])
            self.parked.setPlainText(record['parked']);self.tags.setText(', '.join(record['tags']))
        self._expected_updated_at=record['updated_at'] if record else ''
        self._saved_values=self.values()
        self.status=QLabel();self.status.setTextFormat(Qt.PlainText);self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Close)
        buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);layout.addWidget(buttons)

    def values(self):
        return dict(notes=self.notes.toPlainText(),analysis=self.analysis.toPlainText(),focus=self.focus.text(),
                    parked=self.parked.toPlainText(),tags=normalized_tags(self.tags.text().split(',')))

    def save(self):
        try:
            values=self.values()
            record=self.journal.save_annotation(self.scope,self.message_id,self.basis['version_id'],
                expected_updated_at=self._expected_updated_at,**values)
            self._expected_updated_at=record['updated_at']
            self._saved_values=values;self.status.setText('Saved locally. Available from Notes & tags.');self.saved.emit()
            return True
        except Exception as error:
            self.status.setText(f'Could not save; your draft remains here: {error}')
            return False

    def can_close(self):
        if self.values()==self._saved_values:
            return True
        answer=QMessageBox.question(self,'Unsaved notes','Save your changes before closing?',
            QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
        return self.save() if answer==QMessageBox.Save else answer==QMessageBox.Discard

    def reject(self):
        if self.can_close():super().reject()

    def closeEvent(self,event):
        if self.can_close():event.accept()
        else:event.ignore()


class NotesWindow(QDialog):
    def __init__(self,journal,parent=None):
        super().__init__(parent)
        self.journal=journal;self.editor=None
        self.setWindowTitle('Notes & tags');self.resize(720,580)
        layout=QVBoxLayout(self);filters=QFormLayout();layout.addLayout(filters)
        self.filter=QLineEdit();self.filter.setAccessibleName('Search notes across conversations')
        self.tag=QLineEdit();self.tag.setAccessibleName('Exact tag across conversations')
        filters.addRow('Search',self.filter);filters.addRow('Tag',self.tag)
        self.records=QListWidget();self.records.setAccessibleName('Message notes across conversations');self.records.setWordWrap(True);layout.addWidget(self.records)
        self.more=QPushButton('Load more notes');self.more.clicked.connect(lambda:self.refresh(append=True));layout.addWidget(self.more)
        self.status=QLabel();self.status.setWordWrap(True);self.status.setTextFormat(Qt.PlainText);layout.addWidget(self.status)
        actions=QHBoxLayout();layout.addLayout(actions)
        self.open_button=QPushButton('Open message notes');self.open_button.clicked.connect(self.open_current);actions.addWidget(self.open_button)
        export=QPushButton('Export notes…');export.clicked.connect(self.export);actions.addWidget(export)
        import_button=QPushButton('Import notes…');import_button.clicked.connect(self.import_file);actions.addWidget(import_button)
        self.records.itemActivated.connect(lambda *_:self.open_current())
        self.records.currentItemChanged.connect(lambda *_:self.open_button.setEnabled(self.records.currentItem() is not None))
        self.filter.textChanged.connect(self.refresh);self.tag.textChanged.connect(self.refresh);self.refresh()

    def refresh(self,*_,append=False):
        try:
            records=self.journal.annotations(query=self.filter.text(),tag=self.tag.text(),limit=PAGE_SIZE+1,offset=self.records.count() if append else 0)
            if not append:self.records.clear()
            for record in records[:PAGE_SIZE]:
                basis=self.journal.versions([record['basis_version_id']])[0]
                item=QListWidgetItem(f"{basis['author']} · {basis['text'][:160]}\n{record['focus'] or record['notes'][:120]}\nTags: {', '.join(record['tags'])}\nConversation: {record['scope']}",self.records)
                item.setData(Qt.UserRole,record)
            self.more.setEnabled(len(records)>PAGE_SIZE)
            self.status.setText(f'{self.records.count()} notes shown across conversations. Analysis and parked thoughts remain private.')
            self.open_button.setEnabled(self.records.currentItem() is not None)
        except Exception as error:self.status.setText(f'Could not load notes: {error}')

    def open_current(self):
        item=self.records.currentItem()
        if item is None:return
        if self.editor is not None and self.editor.isVisible():
            self.editor.raise_();self.editor.activateWindow();return
        try:
            record=item.data(Qt.UserRole);basis=self.journal.versions([record['basis_version_id']])[0]
            if self.editor is not None:self.editor.deleteLater()
            self.editor=NoteEditor(self.journal,basis,self);self.editor.saved.connect(self.refresh);self.editor.show()
        except Exception as error:self.status.setText(f'Could not open note: {error}')

    def export(self):
        path,_=QFileDialog.getSaveFileName(self,'Export all notes (includes captured message text)','spellcursor-notes.json','JSON notes (*.json)')
        if path:
            try:save_text(path,export_notes(self.journal),protected_path=self.journal.path);self.status.setText('Exported all notes and their captured message text.')
            except Exception as error:self.status.setText(f'Export failed: {error}')

    def import_file(self):
        path,_=QFileDialog.getOpenFileName(self,'Import notes','','JSON notes (*.json)')
        if path:
            try:
                count=import_notes(self.journal,Path(path).read_text(encoding='utf-8'));self.refresh();self.status.setText(f'Imported {count} notes. Existing notes preserved.')
            except Exception as error:self.status.setText(f'Import failed; existing notes preserved: {error}')

    def reject(self):
        if self.editor is not None and self.editor.isVisible() and not self.editor.close():return
        super().reject()

    def closeEvent(self,event):
        if self.editor is not None and self.editor.isVisible() and not self.editor.close():event.ignore()
        else:event.accept()
