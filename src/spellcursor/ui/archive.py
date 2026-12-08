"""Native local history and explicit selected-snapshot exports."""
import os
from pathlib import Path
import tempfile

from qtpy.QtCore import QMimeData, Qt, Signal
from qtpy.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog,
                              QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                              QListWidget, QListWidgetItem, QPushButton, QVBoxLayout)

from spellcursor.storage.journal import export_records

SELECTION_SCOPE = 'spellcursor:archive-selection'
PAGE_SIZE = 1000


def save_text(path, text, protected_path=None):
    """Replace only after UTF-8 serialization and a complete private write."""
    data = text.encode('utf-8')
    path = Path(path)
    if protected_path is not None:
        protected_path = Path(protected_path)
        if path.resolve() == protected_path.resolve() or (
                path.exists() and protected_path.exists() and os.path.samefile(path, protected_path)):
            raise ValueError('Choose a file other than the live journal database')
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class ArchiveWindow(QDialog):
    selection_changed = Signal(object)
    note_requested = Signal(object)
    erase_requested = Signal()

    def __init__(self, journal, parent=None):
        super().__init__(parent)
        self.journal = journal
        self._saved_ids = set()
        self.setWindowTitle('Local history')
        self.resize(720, 520)
        layout = QVBoxLayout(self)
        self.filter = QLineEdit()
        self.filter.setAccessibleName('Filter local history')
        self.filter.setPlaceholderText('Filter text, author, source or timestamp')
        layout.addWidget(self.filter)
        self.capture_status = QLabel()
        self.capture_status.setWordWrap(True)
        self.capture_status.setAccessibleName('Capture coverage status')
        self.capture_status.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        layout.addWidget(self.capture_status)
        self.records = QListWidget()
        self.records.setAccessibleName('Stored observations and revisions')
        self.records.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.records.setWordWrap(True)
        layout.addWidget(self.records)
        self.load_more_button = QPushButton('Load more observations')
        self.load_more_button.clicked.connect(lambda: self.refresh(append=True))
        layout.addWidget(self.load_more_button)
        actions = QHBoxLayout()
        self.format = QComboBox()
        self.format.addItems(['TXT', 'HTML', 'CSV', 'JSON',
                              'JSON + private notes', 'JSON + notes + OCR crop'])
        for index, value in enumerate(('txt', 'html', 'csv', 'json',
                                       'json-notes', 'json-notes-crop')):
            self.format.setItemData(index, value)
        self.format.setItemData(4,
            'Includes private notes, analysis, focus, parked thoughts, tags and observed revisions.',
            Qt.ToolTipRole)
        self.format.setItemData(5,
            'Also includes saved screenshot crop pixels. A crop may show surrounding, unselected content.',
            Qt.ToolTipRole)
        self.format.setAccessibleName('Selected export format')
        actions.addWidget(self.format)
        self.copy_button = QPushButton('Copy selected')
        self.save_button = QPushButton('Save selected…')
        actions.addWidget(self.copy_button)
        actions.addWidget(self.save_button)
        note_button = QPushButton('Message notes')
        note_button.clicked.connect(lambda:self.note_requested.emit(self.records.currentItem().data(Qt.UserRole)) if self.records.currentItem() is not None else None)
        actions.addWidget(note_button)
        layout.addLayout(actions)
        archive_actions = QHBoxLayout()
        for label, callback in [('Export full archive…', self.export_archive),
                                ('Import archive…', self.import_archive),
                                ('Back up database…', self.backup_database)]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            archive_actions.addWidget(button)
        layout.addLayout(archive_actions)
        erase_button = QPushButton('Erase all local Spellcursor history…')
        erase_button.clicked.connect(self.erase_requested.emit)
        layout.addWidget(erase_button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setAccessibleName('Archive status')
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        layout.addWidget(self.status)
        self.filter.textChanged.connect(self.refresh)
        self.records.itemSelectionChanged.connect(self._selection_changed)
        self.copy_button.clicked.connect(lambda: self.copy_selected(self.format.currentData()))
        self.save_button.clicked.connect(self.save_selected)
        self.refresh_capture_status()
        self.refresh()

    def refresh_capture_status(self):
        sessions = self.journal.capture_sessions(1)
        if not sessions:
            self.capture_status.setText('Capture coverage: no session recorded yet.')
            return
        item = sessions[0]
        state = 'active' if not item['ended_at'] else item['status']
        checked = item['last_checked_at'] or 'not checked yet'
        visible = item['last_visible_at'] or 'no visible message rows observed'
        completeness = 'complete tree' if item['complete'] else 'partial or unavailable tree'
        self.capture_status.setText(
            f"Capture coverage · {state} · {item['visible_rows']} rows in last view · {completeness} · "
            f"checked {checked} · last visible rows {visible}")

    def refresh(self, *_, append=False):
        try:
            observations = self.journal.observations(
                query=self.filter.text(), limit=PAGE_SIZE + 1,
                offset=self.records.count() if append else 0)
            selected = set(self.journal.selected(SELECTION_SCOPE))
            self._saved_ids = selected
            self.records.blockSignals(True)
            try:
                if not append:
                    self.records.clear()
                for record in observations[:PAGE_SIZE]:
                    label = (f"{record['text']}\nAuthor: {record['author']} | Source time: {record['source_time']}\n"
                             f"Observed: {record['observed_at']} | Source: {record['source']} | Identity: {record['identity']}\n"
                             f"Scope: {record['scope']} | Message: {record['message_id']} | Version: {record['version_id']}")
                    item = QListWidgetItem(label, self.records)
                    item.setData(Qt.UserRole, dict(record))
                    item.setSelected(record['version_id'] in selected)
            finally:
                self.records.blockSignals(False)
            self.load_more_button.setEnabled(len(observations) > PAGE_SIZE)
            self._update_status()
        except Exception as error:
            self.status.setText(f'Could not refresh history: {error}')

    def _visible_selected_records(self):
        return [self.records.item(index).data(Qt.UserRole)
                for index in range(self.records.count()) if self.records.item(index).isSelected()]

    def _selected_records(self):
        return self.journal.versions(self.journal.selected(SELECTION_SCOPE))

    def _update_status(self):
        count = len(self.journal.selected(SELECTION_SCOPE))
        visible = len(self._visible_selected_records())
        self.copy_button.setEnabled(bool(count))
        self.save_button.setEnabled(bool(count))
        if self.records.count():
            text = f'{self.records.count()} observations shown; {count} selected ({count-visible} hidden).'
        elif self.filter.text():
            text = f'No matching observations; {count} selected in history.'
        else:
            text = 'No observations stored yet.'
        self.status.setText(text)

    def _selection_changed(self):
        ids = [record['version_id'] for record in self._visible_selected_records()]
        try:
            visible = {self.records.item(index).data(Qt.UserRole)['version_id']
                       for index in range(self.records.count())}
            ids = [version_id for version_id in self.journal.selected(SELECTION_SCOPE)
                   if version_id not in visible] + ids
            self.journal.set_selected(SELECTION_SCOPE, ids)
            self._saved_ids = set(ids)
            self._update_status()
            self.selection_changed.emit(ids)
        except Exception as error:
            self.records.blockSignals(True)
            try:
                for index in range(self.records.count()):
                    item = self.records.item(index)
                    item.setSelected(item.data(Qt.UserRole)['version_id'] in self._saved_ids)
            finally:
                self.records.blockSignals(False)
            self.status.setText(f'Could not preserve selection; previous selection restored: {error}')

    def export_selected(self, format):
        if format in ('json-notes', 'json-notes-crop'):
            return self.journal.export_selection(self._selected_records(),
                include_annotations=True,
                include_capture_evidence=format == 'json-notes-crop')
        return export_records(self._selected_records(), format)

    def copy_selected(self, format='txt'):
        try:
            data = self.export_selected(format)
            mime = QMimeData()
            mime.setText(self.export_selected('txt') if format.lower() == 'html' else data)
            if format.lower() == 'html':
                mime.setHtml(data)
            QApplication.clipboard().setMimeData(mime)
            self.status.setText(f'Copied {len(self._selected_records())} selected observations.')
            return True
        except Exception as error:
            self.status.setText(f'Copy failed: {error}')
            return False

    def _save(self, title, filename, format, serialize):
        path, _ = QFileDialog.getSaveFileName(self, title, filename, f'{format.upper()} files (*.{format})')
        if path:
            try:
                save_text(path, serialize(), protected_path=self.journal.path)
                self.status.setText(f'Saved {path}')
            except Exception as error:
                self.status.setText(f'Save failed: {error}')

    def save_selected(self):
        export_type = self.format.currentData()
        format = 'json' if export_type.startswith('json') else export_type
        title = ('Save selected observations with private notes'
                 if export_type == 'json-notes' else
                 'Save selected observations with private notes and OCR crop'
                 if export_type == 'json-notes-crop' else 'Save selected observations')
        self._save(title, f'selected.{format}', format,
                   lambda: self.export_selected(export_type))

    def export_archive(self):
        self._save('Export full archive', 'archive.json', 'json',
                   self.journal.export_archive)

    def import_data(self, data):
        try:
            count = self.journal.import_json(data)
            self.refresh()
            self.status.setText(f'Imported {count} observations.')
            return True
        except Exception as error:
            self.status.setText(f'Import failed; existing observations preserved: {error}')
            return False

    def import_archive(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import archive', '', 'JSON archives (*.json)')
        if path:
            try:
                self.import_data(Path(path).read_text(encoding='utf-8'))
            except Exception as error:
                self.status.setText(f'Import failed; existing observations preserved: {error}')

    def backup_database(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Back up database', 'archive.sqlite', 'SQLite databases (*.sqlite)')
        if path:
            try:
                self.journal.backup(path)
                self.status.setText(f'Backed up database to {path}')
            except Exception as error:
                self.status.setText(f'Backup failed: {error}')
