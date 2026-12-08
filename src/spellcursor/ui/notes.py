"""Private, message-linked reflection and cross-conversation retrieval."""
import base64
import json
import uuid
from pathlib import Path

from qtpy.QtCore import Qt, Signal
from qtpy.QtGui import QPixmap
from qtpy.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QPlainTextEdit, QScrollArea, QVBoxLayout)

from spellcursor.ui.archive import PAGE_SIZE, save_text
from spellcursor.storage.journal import normalized_tags, _observation_time


def export_notes(journal):
    notes = []
    scopes = set()
    source_identity = {}
    for record in journal.annotations():
        basis = journal.versions([record['basis_version_id']])[0]
        source_identity[(record['scope'], record['message_id'])] = (
            basis['source'], basis['identity'], basis['observed_at'])
        notes.append(dict(conversation=record['scope'],messageId=record['message_id'],
            basis=dict(author=basis['author'],sourceTime=basis['source_time'],text=basis['text']),
            notes=record['notes'],analysis=record['analysis'],currentFocus=record['focus'],
            parkedThoughts=record['parked'],tags=record['tags'],
            updatedAt=_observation_time(record['updated_at']).isoformat(timespec='milliseconds').replace('+00:00','Z')))
        if basis['source'] == 'screenshot-ocr':
            scopes.add(record['scope'])
    evidence = journal.capture_evidences(scopes)
    archive = {'schema':'spellcursor-notes-v2', 'notes':notes,
               'capture_evidence': [dict(scope=item['scope'],
                   png_base64=base64.b64encode(item['png']).decode('ascii'),
                   sha256=item['sha256'], width=item['width'], height=item['height'],
                   captured_at=item['captured_at']) for item in evidence]}
    for note in notes:
        source, identity, observed_at = source_identity[(note['conversation'], note['messageId'])]
        note['basis'].update(source=source, identity=identity, observedAt=observed_at)
    return json.dumps(archive,ensure_ascii=False,indent=2)


def import_notes(journal, text):
    data=json.loads(text)
    if (not isinstance(data,dict) or not isinstance(data.get('schema'),str)
            or not isinstance(data.get('notes'),list)
            or (data['schema']=='spellcursor-notes-v1' and set(data)!={'schema','notes'})
            or (data['schema']=='spellcursor-notes-v2' and set(data)!={'schema','notes','capture_evidence'})
            or data['schema'] not in ('spellcursor-notes-v1','spellcursor-notes-v2')):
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
        basis_fields = ({'author','sourceTime','text'} if data['schema']=='spellcursor-notes-v1'
                        else {'author','sourceTime','text','source','identity','observedAt'})
        if not isinstance(basis,dict) or set(basis)!=basis_fields or any(not isinstance(v,str) for v in basis.values()):
            raise ValueError('invalid note basis')
        observed_at = record['updatedAt'] if data['schema']=='spellcursor-notes-v1' else basis['observedAt']
        _observation_time(observed_at)
        stamp=_observation_time(record['updatedAt']).isoformat(timespec='milliseconds').replace('+00:00','Z')
        if stamp!=record['updatedAt']:
            raise ValueError('note date must use UTC milliseconds')
        key=(record['conversation'],record['messageId'])
        if not all(key) or key in seen or record['tags']!=normalized_tags(record['tags']):
            raise ValueError('invalid or duplicate note identity/tags')
        seen.add(key)
        if key in existing:
            current = existing[key]
            if data['schema']=='spellcursor-notes-v1':
                current = dict(current)
                current['basis'] = {field:value for field,value in current['basis'].items()
                                    if field in {'author','sourceTime','text'}}
            if current!=record:
                raise ValueError('conflicting annotation; existing note preserved')
            continue
        version_id=str(uuid.uuid4())
        observations.append(dict(version_id=version_id,scope=key[0],message_id=key[1],text=basis['text'],
            author=basis['author'],source_time=basis['sourceTime'],
            source=basis.get('source','notes-import'),identity=basis.get('identity','imported'),
            observed_at=observed_at))
        incoming.append(dict(scope=key[0],message_id=key[1],basis_version_id=version_id,notes=record['notes'],analysis=record['analysis'],
            focus=record['currentFocus'],parked=record['parkedThoughts'],tags=record['tags'],updated_at=record['updatedAt']))
    if data['schema']=='spellcursor-notes-v2':
        journal.import_json(json.dumps({'schema_version':4,'observations':observations,
            'annotations':incoming,'capture_evidence':data['capture_evidence']}))
    else:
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
        reference=QLabel(f'Conversation or capture: {self.scope}\nItem identity: {self.message_id}\n'
                         f'Source: {self.basis["source"]} · Identity basis: {self.basis["identity"]}\n'
                         f'Captured version: {self.basis["version_id"]}')
        reference.setTextFormat(Qt.PlainText);reference.setWordWrap(True);reference.setTextInteractionFlags(Qt.TextSelectableByMouse|Qt.TextSelectableByKeyboard)
        layout.addWidget(reference)
        evidence = journal.capture_evidence(self.scope) if self.basis['source'] == 'screenshot-ocr' else None
        if evidence:
            self.source_image = QPushButton('View saved source crop')
            self.source_image.setAccessibleName('View the persisted screenshot crop for this OCR item')
            self.source_image.clicked.connect(lambda *_: self.view_source_crop(evidence))
            layout.addWidget(self.source_image)
        hint=QLabel('Your analysis is an interpretation, not a fact about the other person. Nothing here is sent to the source application.')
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

    def view_source_crop(self, evidence):
        pixmap = QPixmap()
        if not pixmap.loadFromData(bytes(evidence['png']), 'PNG'):
            QMessageBox.warning(self, 'Source crop unavailable',
                                'The saved image could not be decoded. Your notes remain unchanged.')
            return
        preview = QDialog(self)
        preview.setWindowTitle('Saved source crop · screenshot OCR')
        layout = QVBoxLayout(preview)
        image = QLabel()
        image.setAccessibleName('Saved source screenshot crop')
        image.setPixmap(pixmap)
        scroll = QScrollArea()
        scroll.setWidget(image)
        layout.addWidget(scroll)
        screen = self.screen()
        available = screen.availableGeometry() if screen else None
        width = min(pixmap.width() + 28, available.width() - 40 if available else 1000)
        height = min(pixmap.height() + 48, available.height() - 80 if available else 720)
        preview.resize(max(320, width), max(240, height))
        preview.exec()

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
                item=QListWidgetItem(f"{basis['author']} · {basis['text'][:160]}\n{record['focus'] or record['notes'][:120]}\nTags: {', '.join(record['tags'])}\nConversation or capture: {record['scope']}\nSource: {basis['source']} · identity: {basis['identity']}",self.records)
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
        path,_=QFileDialog.getSaveFileName(self,'Export notes (includes captured text and saved OCR source crops)','spellcursor-notes.json','JSON notes (*.json)')
        if path:
            try:save_text(path,export_notes(self.journal),protected_path=self.journal.path);self.status.setText('Exported notes, captured message text and any saved OCR source crops.')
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
