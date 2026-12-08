# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Small controller and an explicit, in-memory snapshot review workspace."""
import sys
import os
import uuid
import sqlite3
from pathlib import Path
from qtpy.QtCore import QByteArray, QBuffer, QIODevice, QMimeData, QObject, QStandardPaths, QTimer, Qt, Signal
from qtpy.QtGui import QFont, QImage, QPainter, QPixmap
from qtpy.QtWidgets import (QApplication, QAbstractItemView, QCheckBox, QComboBox, QFormLayout,
    QGridLayout, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QScrollArea,
    QSpinBox, QSplitter, QTabWidget, QTextEdit, QToolButton, QVBoxLayout, QWidget)
from .capture.portal import PortalCapture
from .model import SpellcursorModel, PixelRect, RecognizedRow
from .capture.ocr import TesseractOcr
from .ui.notes import NotesWindow
from .storage.journal import Journal
from .ui.theme import apply_theme
from .ui.widgets import MoveHandle, RowList, SnapshotCanvas
from .ui.selected_text_action import SelectedTextAction


def button(text, action, primary=False):
    widget = QPushButton(text)
    widget.setAccessibleName(text)
    widget.setProperty("primary", primary)
    widget.clicked.connect(action)
    return widget


def label(text, kind=None):
    widget = QLabel(text)
    widget.setWordWrap(True)
    if kind:
        widget.setProperty(kind, True)
    return widget


class ReviewWindow(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setWindowTitle("Spellcursor · Snapshot")
        self.resize(880, 680)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        heading = QHBoxLayout()
        heading.addWidget(label("Frozen snapshot", "title"))
        heading.addStretch()
        heading.addWidget(button("Capture screen", owner.capture_screen))
        outer.addLayout(heading)
        outer.addWidget(label("Snapshot mode reads captured pixels only and does not attach to live accessibility sources.", "secondary"))
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Snapshot and collection")
        outer.addWidget(self.tabs, 1)
        self.splitter = QSplitter(Qt.Horizontal)
        self.tabs.addTab(self.splitter, "Snapshot")
        source = QWidget()
        source_layout = QVBoxLayout(source)
        self.canvas = SnapshotCanvas()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.canvas)
        source_layout.addWidget(scroll, 1)
        tools = QHBoxLayout()
        self.recognize = button("Recognize selection", owner.recognize, True)
        tools.addWidget(self.recognize)
        tools.addWidget(button("Copy image", owner.copy_image))
        source_layout.addLayout(tools)
        source_layout.addWidget(label("Image copy uses the current source crop.", "secondary"))

        self.reading_toggle, reading = self.disclosure(source_layout, "Reading aids")
        reading_layout = QFormLayout(reading)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName("Snapshot magnification")
        self.zoom.addItems(["Fit", "150%", "200%", "300%"])
        self.zoom.currentIndexChanged.connect(lambda i: self.canvas.set_zoom([1, 1.5, 2, 3][i]))
        reading_layout.addRow("Zoom", self.zoom)
        self.focus_check = QCheckBox("Reading focus strip")
        self.focus_check.toggled.connect(self.update_focus)
        reading_layout.addRow(self.focus_check)
        self.focus_size = QSpinBox()
        self.focus_size.setRange(24, 300)
        self.focus_size.setValue(72)
        self.focus_size.setAccessibleName("Focus strip height")
        self.focus_size.valueChanged.connect(self.update_focus)
        reading_layout.addRow("Strip height", self.focus_size)
        self.focus_position = QSpinBox()
        self.focus_position.setRange(0, 100)
        self.focus_position.setSuffix("%")
        self.focus_position.setValue(50)
        self.focus_position.setAccessibleName("Reading strip vertical position")
        self.focus_position.valueChanged.connect(self.update_focus)
        reading_layout.addRow("Strip position", self.focus_position)
        reading_layout.addRow(button("Pin crop", owner.pin_crop))

        self.crop_toggle, geometry_panel = self.disclosure(source_layout, "Exact crop")
        geometry = QGridLayout(geometry_panel)
        self.coordinates = {}
        for i, name in enumerate(("Left", "Top", "Width", "Height")):
            field = QSpinBox()
            field.setAccessibleName(name + " in source pixels")
            field.setRange(0, 100000)
            field.valueChanged.connect(owner.numeric_crop)
            self.coordinates[name] = field
            field_label = label(name)
            field_label.setBuddy(field)
            geometry.addWidget(field_label, i // 2, (i % 2) * 2)
            geometry.addWidget(field, i // 2, (i % 2) * 2 + 1)
        source_scroll = QScrollArea()
        source_scroll.setWidgetResizable(True)
        source_scroll.setWidget(source)
        self.splitter.addWidget(source_scroll)

        self.recognition_panel = QWidget()
        side = QVBoxLayout(self.recognition_panel)
        side.addWidget(label("Recognized rows", "title"))
        side.addWidget(label("Rows may differ from message boundaries. Select rows to collect.", "secondary"))
        self.rows = RowList()
        self.rows.setAccessibleName("Recognized text rows")
        self.rows.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.rows.setMinimumHeight(120)
        self.rows.itemSelectionChanged.connect(owner.rows_selected)
        side.addWidget(self.rows, 1)
        row_actions = QGridLayout()
        row_actions.addWidget(button("Select all", self.rows.selectAll), 0, 0)
        row_actions.addWidget(button("Toggle focused row", owner.toggle_row), 0, 1)
        row_actions.addWidget(button("Extend to focused row", owner.extend_rows), 1, 0, 1, 2)
        row_actions.addWidget(button("Add selected", owner.add_selected, True), 2, 0, 1, 2)
        self.save_notes = button("Save selected + crop for Notes & tags", owner.save_selected_for_notes)
        self.save_notes.setToolTip("Keep the reviewed OCR rows and their selected source pixels in the private local journal.")
        self.save_notes.setEnabled(owner.journal is not None and bool(owner.model.selected_indices))
        row_actions.addWidget(self.save_notes, 3, 0, 1, 2)
        self.notes_library = button("Open Notes & tags", owner.open_notes)
        self.notes_library.setEnabled(owner.journal is not None)
        row_actions.addWidget(self.notes_library, 4, 0, 1, 2)
        side.addLayout(row_actions)
        self.selected_text_action = SelectedTextAction(self)
        side.addWidget(self.selected_text_action)
        self.splitter.addWidget(self.recognition_panel)
        self.recognition_panel.hide()
        self.splitter.setSizes([520, 320])

        collection = QWidget()
        side = QVBoxLayout(collection)
        side.addWidget(label("Collection · capture order", "title"))
        self.entries = QListWidget()
        self.entries.setAccessibleName("Collected entries; duplicates are retained")
        self.entries.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.entries.setMinimumHeight(90)
        side.addWidget(self.entries, 1)
        side.addWidget(button("Remove selected entries", owner.remove_entries))
        side.addWidget(label("Review text", "title"))
        self.editor = QTextEdit()
        self.editor.setAcceptRichText(False)
        self.editor.setAccessibleName("Editable collection export text")
        self.editor.setMinimumHeight(100)
        self.editor.textChanged.connect(owner.edit_text)
        side.addWidget(self.editor, 1)
        self.edited = label("Edits apply to text and HTML export.", "secondary")
        side.addWidget(self.edited)
        side.addWidget(button("Replace edits with collected rows", owner.replace_edits))
        exports = QHBoxLayout()
        exports.addWidget(button("Copy text", owner.copy_text))
        exports.addWidget(button("Copy HTML", owner.copy_html))
        exports.addWidget(button("Clear collection", owner.clear))
        side.addLayout(exports)
        side.addWidget(label("Clipboard contents can remain after Clear.", "secondary"))
        collection_scroll = QScrollArea()
        collection_scroll.setWidgetResizable(True)
        collection_scroll.setWidget(collection)
        self.tabs.addTab(collection_scroll, "Collection (0)")
        self.status = label("Capture a screen to begin", "secondary")
        outer.addWidget(self.status)

    @staticmethod
    def disclosure(layout, title):
        toggle = QToolButton()
        toggle.setText(title)
        toggle.setAccessibleName(title)
        toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toggle.setArrowType(Qt.RightArrow)
        toggle.setCheckable(True)
        toggle.setFocusPolicy(Qt.StrongFocus)
        panel = QWidget()
        panel.hide()
        toggle.toggled.connect(panel.setVisible)
        toggle.toggled.connect(lambda expanded: toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow))
        layout.addWidget(toggle)
        layout.addWidget(panel)
        return toggle, panel

    def closeEvent(self, event):
        self.selected_text_action.invalidate()
        super().closeEvent(event)

    def update_focus(self, *_):
        self.canvas.focus_height = self.focus_size.value() if self.focus_check.isChecked() else 0
        self.canvas.focus_y = self.canvas.height() * self.focus_position.value() / 100
        self.canvas.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.splitter.setOrientation(Qt.Vertical if self.width() < 760 else Qt.Horizontal)


class _QtScreenCaptureAdapter(QObject):
    """Universal signal-based capture adapter for macOS and Windows."""

    image_ready = Signal(QImage)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._op = None

    def capture(self, _parent_window: str = "") -> None:
        from .capture.screen_capture import QtScreenSnapshotOperation
        if self._op is not None:
            return

        def _done(outcome: str, value) -> None:
            self._op = None
            if outcome == "image" and value is not None:
                self.image_ready.emit(value)
            elif outcome == "cancelled":
                self.cancelled.emit()
            else:
                self.failed.emit(str(value or "Screen capture failed"))

        op = QtScreenSnapshotOperation(_done)
        self._op = op
        op.start()

    def cancel(self) -> None:
        op, self._op = self._op, None
        if op is not None:
            op.cancel()


class SpellcursorController(QWidget):
    def __init__(self, capture=None, ocr=None, *, standalone=True, journal=None, owns_journal=False):
        super().__init__()
        self.standalone = standalone
        self.journal = journal
        self._owns_journal = owns_journal
        self.model = SpellcursorModel()
        if capture is not None:
            self.capture = capture
        elif sys.platform.startswith("linux"):
            self.capture = PortalCapture(parent=self)
        else:
            self.capture = _QtScreenCaptureAdapter(parent=self)
        self.ocr = ocr or TesseractOcr(parent=self)
        self.capture_id = ""
        self.pinned = None
        self._hidden = []
        self._capturing = False
        self._updating = False
        self._row_anchor = 0
        self.capture_timer = QTimer(self, singleShot=True, interval=180)
        self.capture_timer.timeout.connect(self._request_capture)
        self.setWindowTitle("Spellcursor")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        self.move_handle = MoveHandle()
        layout.addWidget(self.move_handle)
        layout.addWidget(button("Capture screen", self.capture_screen, True))
        actions = QGridLayout()
        actions.addWidget(button("Open snapshot", self.show_review), 0, 0)
        self.collection_button = button("Collection (0)", self.show_collection)
        actions.addWidget(self.collection_button, 0, 1)
        actions.addWidget(button("Clear", self.clear), 1, 0)
        actions.addWidget(button("Quit", self.close), 1, 1)
        layout.addLayout(actions)
        self.controller_status = label("Capture a screen to begin", "secondary")
        layout.addWidget(self.controller_status)
        self.resize(320, 240)
        self.review = ReviewWindow(self)
        self.notes_window = NotesWindow(journal) if journal is not None else None
        self.review.canvas.crop_changed.connect(self.crop_changed)
        self.capture.image_ready.connect(self._image_ready)
        self.capture.cancelled.connect(lambda: self._capture_finished("Capture cancelled"))
        self.capture.failed.connect(self._capture_finished)
        self.ocr.recognized.connect(self.recognized)
        self.ocr.failed.connect(self.ocr_failed)
        self.review.recognize.setEnabled(False)

    def status(self, text):
        self.review.status.setText(text)
        self.controller_status.setText(text)
        collection_text = f"Collection ({len(self.model.collection)})"
        self.collection_button.setText(collection_text)
        self.collection_button.setAccessibleName(collection_text)
        self.review.tabs.setTabText(1, collection_text)

    def show_review(self):
        self.review.tabs.setCurrentIndex(0)
        self.review.show()
        self.review.raise_()

    def show_collection(self):
        self.review.tabs.setCurrentIndex(1)
        self.review.show()
        self.review.raise_()

    def capture_screen(self):
        self.review.selected_text_action.invalidate()
        if self._capturing:
            return
        self._capturing = True
        self.model.begin_recognition()
        self.ocr.cancel()
        self._hidden = [window for window in (self, self.review, self.pinned) if window and window.isVisible()]
        for window in self._hidden:
            window.hide()
        self.capture_timer.start()

    def _request_capture(self):
        if self._capturing:
            self.capture.capture()

    def _restore(self):
        self._capturing = False
        self.capture_timer.stop()
        for window in self._hidden:
            window.show()
        self._hidden.clear()

    def _capture_finished(self, message):
        if not self._capturing:
            return
        self._restore()
        self.status(message)

    def _image_ready(self, image):
        if not self._capturing:
            return
        self._restore()
        self.set_snapshot(image)

    def set_snapshot(self, image):
        """Image delivery boundary, also used by synthetic fixture tests."""
        if image.isNull():
            self.status("Screenshot image is empty")
            return
        self.capture_id = uuid.uuid4().hex
        self.review.recognition_panel.hide()
        self.review.canvas.set_image(image)
        # Equal-sized captures still invalidate previous recognition.
        self.crop_changed(self.review.canvas.crop)
        self.show_review()
        self.status("Frozen snapshot · select a region")

    def crop_changed(self, crop):
        self.review.selected_text_action.invalidate()
        self.model.begin_recognition()
        self.ocr.cancel()
        self.model.set_recognized_rows(())
        self.review.rows.clear()
        self.review.recognize.setEnabled(crop is not None)
        self._updating = True
        image = self.review.canvas.image
        values = (crop.x, crop.y, crop.width, crop.height) if crop else (0, 0, 0, 0)
        for (name, field), value in zip(self.review.coordinates.items(), values):
            dimension = image.width() if name in ("Left", "Width") else image.height()
            field.setMaximum(max(0, dimension - 1 if name in ("Left", "Top") else dimension))
            field.setValue(value)
            field.setEnabled(not image.isNull())
        self._updating = False

    def numeric_crop(self):
        if self._updating or self.review.canvas.image.isNull():
            return
        x, y, width, height = (field.value() for field in self.review.coordinates.values())
        image = self.review.canvas.image
        self.review.canvas.set_crop(PixelRect(x, y, max(1, min(width, image.width()-x)), max(1, min(height, image.height()-y))))

    def recognize(self):
        self.review.selected_text_action.invalidate()
        canvas = self.review.canvas
        if canvas.crop is None:
            return
        generation = self.model.begin_recognition()
        self.review.recognition_panel.show()
        self.review.rows.clear()
        self.model.set_recognized_rows(())
        self.status("Recognizing selected pixels…")
        self.ocr.recognize(canvas.selected_image(), self.capture_id, canvas.crop, generation)

    def recognized(self, generation, rows):
        if not self.model.accept_recognition(generation, rows):
            return
        self.review.rows.clear()
        self.review.recognition_panel.show()
        for row in rows:
            self.review.rows.addItem(row.text)
            r = row.source_bounds
            self.review.rows.item(self.review.rows.count()-1).setToolTip(f"Source pixels: {r.x}, {r.y} · {r.width} × {r.height}")
        self._row_anchor = 0
        self.status(f"{len(rows)} recognized rows · review before copying")

    def ocr_failed(self, generation, message):
        if generation == self.model.generation:
            self.status(message)

    def rows_selected(self):
        rows = self.review.rows
        indices = sorted(rows.row(item) for item in rows.selectedItems())
        self.model.set_recognized_rows(self.model.recognized_rows)
        for index in indices:
            self.model.select_row(index, toggle=True)
        if len(indices) == 1:
            self._row_anchor = indices[0]
        self.review.canvas.row_bounds = [self.model.recognized_rows[i].source_bounds for i in indices]
        self.review.save_notes.setEnabled(self.journal is not None and bool(indices))
        self.review.canvas.update()
        self.review.selected_text_action.set_selection("\n".join(
            self.model.recognized_rows[i].text for i in indices))

    def toggle_row(self):
        item = self.review.rows.currentItem()
        if item:
            item.setSelected(not item.isSelected())

    def extend_rows(self):
        rows = self.review.rows
        current = rows.currentRow()
        if current < 0:
            return
        start, end = sorted((self._row_anchor, current))
        rows.blockSignals(True)
        rows.clearSelection()
        for index in range(start, end+1):
            rows.item(index).setSelected(True)
        rows.blockSignals(False)
        self.rows_selected()

    def allow_collection_change(self):
        if self.model.edited_text is None:
            return True
        answer = QMessageBox.question(self.review, "Discard reviewed edits?",
            "Changing collected rows replaces your edited export text. Discard edits and continue?",
            QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Discard:
            return False
        self.model.discard_edits()
        return True

    def add_selected(self):
        if not self.model.selected_indices or not self.allow_collection_change():
            return
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        self.review.canvas.selected_image().save(buffer, "PNG")
        self.model.add_selected(bytes(data))
        self.refresh_collection()

    def save_selected_for_notes(self):
        """Persist reviewed OCR rows as capture-scoped items, never as app message IDs."""
        if self.journal is None:
            self.status("Notes are unavailable in this snapshot session")
            return
        if not self.model.selected_indices:
            self.status("Select recognized rows before saving notes")
            return
        crop = self.review.canvas.crop
        if crop is None:
            self.status("Choose a source crop before saving recognized rows")
            return
        scope = (f"screenshot:{self.capture_id}:crop:{crop.x},{crop.y},"
                 f"{crop.width},{crop.height}")
        try:
            image = self.review.canvas.selected_image()
            image_data = QByteArray()
            buffer = QBuffer(image_data)
            if not buffer.open(QIODevice.WriteOnly) or not image.save(buffer, "PNG"):
                self.status("Could not encode the source crop; no rows or notes were saved")
                return
            buffer.close()
            rows = [dict(message_id=f"row:{self.model.recognized_rows[index].row_id}",
                          text=self.model.recognized_rows[index].text)
                    for index in self.model.selected_indices]
            saved = self.journal.save_captured_rows(
                scope, rows, source="screenshot-ocr", identity="screenshot-crop-row",
                source_crop_png=bytes(image_data))
        except Exception as error:
            self.status(f"Could not save captured rows; no partial selection was committed: {error}")
            return
        self.notes_window.refresh()
        self.notes_window.show()
        self.notes_window.raise_()
        self.notes_window.activateWindow()
        self.status(f"Saved {len(saved)} OCR row(s) and their source crop for Notes & tags")

    def open_notes(self):
        if self.notes_window is None:
            self.status("Notes are available when a local journal is enabled.")
            return
        self.notes_window.refresh()
        self.notes_window.show()
        self.notes_window.raise_()
        self.notes_window.activateWindow()

    def remove_entries(self):
        indices = [self.review.entries.row(item) for item in self.review.entries.selectedItems()]
        if indices and self.allow_collection_change():
            self.model.remove_entries(indices)
            self.refresh_collection()

    def refresh_collection(self):
        self.review.entries.clear()
        for index, entry in enumerate(self.model.collection):
            self.review.entries.addItem(f"{index+1}. {entry.row.text}")
        self._updating = True
        self.review.editor.setPlainText(self.model.export_text())
        self._updating = False
        self.review.edited.setText("Edits apply to text and HTML export.")
        self.status("Collection ready")

    def edit_text(self):
        if not self._updating:
            self.model.set_edited_text(self.review.editor.toPlainText())
            self.review.edited.setText("Edited export · collection changes require discarding these edits.")

    def replace_edits(self):
        self.model.discard_edits()
        self.refresh_collection()

    def copy_text(self):
        QApplication.clipboard().setText(self.model.export_text())
        self.status("Text copied")

    def copy_html(self):
        mime = QMimeData()
        mime.setText(self.model.export_text())
        mime.setHtml(self.model.export_html())
        QApplication.clipboard().setMimeData(mime)
        self.status("HTML copied")

    def copy_image(self):
        image = self.review.canvas.selected_image()
        if not image.isNull():
            QApplication.clipboard().setImage(image)
            self.status("Current source crop copied")

    def pin_crop(self):
        image = self.review.canvas.selected_image()
        if image.isNull():
            return
        self.close_pin()
        self.pinned = QWidget()
        self.pinned.setWindowTitle("Spellcursor · Pinned source crop")
        self.pinned.setWindowFlag(Qt.WindowStaysOnTopHint)
        layout = QVBoxLayout(self.pinned)
        layout.addWidget(label("Pinned source crop · frozen", "secondary"))
        display = QLabel()
        display.setPixmap(QPixmap.fromImage(image))
        scroll = QScrollArea()
        scroll.setWidget(display)
        layout.addWidget(scroll)
        layout.addWidget(button("Close pinned crop", self.close_pin))
        self.pinned.resize(min(640, image.width()+40), min(480, image.height()+100))
        self.pinned.show()
        # Closing via the window manager must release the retained crop too.
        self.pinned.closeEvent = lambda event: self._pin_closed(event)

    def _pin_closed(self, event):
        pinned, self.pinned = self.pinned, None
        if pinned:
            if pinned in self._hidden:
                self._hidden.remove(pinned)
            pinned.deleteLater()
        event.accept()

    def close_pin(self):
        if self.pinned:
            self.pinned.close()

    def clear(self):
        self.review.selected_text_action.invalidate()
        self.capture_timer.stop()
        self._restore()
        self.capture.cancel()
        self.ocr.cancel()
        self.model.clear()
        self.capture_id = ""
        self.close_pin()
        self.review.canvas.set_image(QImage())
        self.review.recognition_panel.hide()
        self.review.rows.clear()
        self.refresh_collection()
        self.status("Cleared · ready to capture")

    def closeEvent(self, event):
        if self.notes_window is not None and not self.notes_window.close():
            event.ignore()
            return
        self.clear()
        self.review.close()
        event.accept()
        if self._owns_journal and self.journal is not None:
            self.journal.close()
        if self.standalone:
            QApplication.instance().quit()


def self_test(application):
    """Exercise bundled capture dependencies, storage, selection and OCR."""
    import json
    import tempfile
    from .ui.desktop import DesktopSpellcursor
    from .storage.journal import Journal
    from .ui.notes import NoteEditor, export_notes, import_notes
    if sys.platform.startswith('linux'):
        try:
            import gi
            gi.require_version('Atspi', '2.0')
            from gi.repository import Atspi
            assert Atspi.CoordType.SCREEN is not None
        except ImportError:
            pass
    with tempfile.TemporaryDirectory(prefix='spellcursor-diagnostic-') as temporary:
        journal = Journal(Path(temporary) / 'observations.sqlite3')
        surface = DesktopSpellcursor(journal=journal)
        snapshot = dict(scope='diagnostic', complete=True, messages=[dict(
            id='100', text='Original diagnostic', bounds=[40,40,180,60])])
        surface.accept_snapshot(snapshot)
        surface.set_selected(['100'])
        snapshot['messages'][0]['text'] = 'Edited diagnostic'
        surface.accept_snapshot(snapshot)
        surface.accept_snapshot(dict(scope='diagnostic', complete=True, messages=[]))
        surface.copy_selection()
        assert application.clipboard().text() == 'Original diagnostic'
        assert journal.latest('diagnostic', ['100'])[0]['text'] == 'Edited diagnostic'
        assert len(journal.observations()) == 2
        edited = journal.latest('diagnostic', ['100'])[0]
        journal.save_annotation('diagnostic', '100', edited['version_id'],
                                notes='Synthetic accessibility note')
        surface.close()
        journal.close()
        journal = Journal(Path(temporary) / 'observations.sqlite3')
        assert journal.selected('diagnostic') == ['100']
        crop = QImage(96, 48, QImage.Format_RGB32)
        crop.fill(Qt.white)
        capture_controller = SpellcursorController(journal=journal)
        capture_controller.set_snapshot(crop)
        scope = (f'screenshot:{capture_controller.capture_id}:crop:0,0,96,48')
        capture_controller.model.set_recognized_rows((RecognizedRow(capture_controller.capture_id, 0,
            'Reviewed OCR row', PixelRect(8, 12, 70, 18)),))
        capture_controller.review.rows.addItem('Reviewed OCR row')
        capture_controller.review.rows.item(0).setSelected(True)
        assert capture_controller.model.selected_indices == (0,)
        capture_controller.save_selected_for_notes()
        captured = journal.latest(scope, ['row:0'])[0]
        journal.save_annotation(scope, 'row:0', captured['version_id'], notes='Keep the source', tags=['visual'])
        evidence = journal.capture_evidence(scope)
        assert evidence and (evidence['width'], evidence['height']) == (96, 48)
        archive = json.loads(journal.export_archive())
        assert archive['schema_version'] == 4 and archive['capture_evidence'][0]['scope'] == scope
        editor = NoteEditor(journal, journal.versions([captured['version_id']])[0])
        assert editor.source_image.isEnabled()
        QTimer.singleShot(0, lambda: application.activeModalWidget().accept()
            if application.activeModalWidget() else None)
        editor.view_source_crop(evidence)
        editor.close()
        capture_controller.close()
        target = Journal(Path(temporary) / 'roundtrip.sqlite3')
        target.import_json(json.dumps(archive))
        assert target.capture_evidence(scope)['sha256'] == evidence['sha256']
        notes_target = Journal(Path(temporary) / 'notes-roundtrip.sqlite3')
        notes_text = export_notes(journal)
        notes_archive = json.loads(notes_text)
        assert notes_archive['schema'] == 'spellcursor-notes-v2'
        accessible_note = next(note for note in notes_archive['notes']
                               if note['conversation'] == 'diagnostic')
        assert accessible_note['basis']['source'] == edited['source']
        assert accessible_note['basis']['identity'] == edited['identity']
        assert accessible_note['basis']['observedAt'] == edited['observed_at']
        assert import_notes(notes_target, notes_text) == 2
        restored = notes_target.latest('diagnostic', ['100'])[0]
        assert (restored['source'], restored['identity'], restored['observed_at']) == (
            edited['source'], edited['identity'], edited['observed_at'])
        assert notes_target.capture_evidence(scope)['sha256'] == evidence['sha256']
        assert notes_target.latest(scope, ['row:0'])[0]['identity'] == 'screenshot-crop-row'
        assert notes_target.latest(scope, ['row:0'])[0]['observed_at'] == captured['observed_at']
        target.close()
        notes_target.close()
        journal.close()
    image = QImage(900, 180, QImage.Format_RGB32)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.setPen(Qt.black)
    painter.setFont(QFont("Sans", 32))
    painter.drawText(40, 105, "Spellcursor diagnostic text 314159")
    painter.end()
    application.clipboard().clear()
    controller = SpellcursorController()
    controller.set_snapshot(image)
    controller.review.hide()
    deadline = QTimer(controller, singleShot=True, interval=20_000)
    done = False

    def exit_test(ok, detail):
        nonlocal done
        if done:
            return
        done = True
        deadline.stop()
        controller.clear()
        print(f"Spellcursor self-test: {'PASS' if ok else 'FAIL'}{detail}")
        QTimer.singleShot(0, lambda: application.exit(0 if ok else 1))

    def finish(generation, rows):
        if generation != controller.model.generation:
            return
        if rows:
            controller.review.rows.selectAll()
            controller.add_selected()
            controller.copy_text()
        text = application.clipboard().text()
        exported = controller.model.export_text()
        ok = bool(exported) and text == exported and "diagnostic text" in text.lower()
        exit_test(ok, "" if ok else f" (recognized {text!r})")

    controller.ocr.recognized.connect(finish)
    controller.ocr.failed.connect(lambda _generation, message: exit_test(False, f" ({message})"))
    deadline.timeout.connect(lambda: exit_test(False, " (20 second timeout)"))
    deadline.start()
    controller.recognize()
    return application.exec()


def _configure_qt_platform(platform: str | None = None, env=None, argv=None) -> str | None:
    """Use XWayland only on KDE Plasma Wayland when an X11 display is present.

    GNOME Wayland, Sway/wlroots, macOS, and Windows keep their native Qt platform.
    Existing QT_QPA_PLATFORM overrides are never overwritten.
    """
    platform = sys.platform if platform is None else platform
    environ = os.environ if env is None else env
    args = sys.argv if argv is None else argv
    if not platform.startswith('linux'):
        return None
    if not environ.get('WAYLAND_DISPLAY') or not environ.get('DISPLAY'):
        return None
    desktop = environ.get('XDG_CURRENT_DESKTOP', '').lower()
    if 'kde' not in desktop and 'plasma' not in desktop:
        return None
    if '--self-test' in args or '--accessibility' in args:
        return None
    return environ.setdefault('QT_QPA_PLATFORM', 'xcb')


def main():
    if '--capture-worker' in sys.argv:
        from .capture.accessibility import capture_worker
        return capture_worker()
    if "--help" in sys.argv or "-h" in sys.argv:
        print("usage: spellcursor [--version | --self-test | --check-capture [--pid PID] | --snapshot | --accessibility]\n\n"
              "  --accessibility  open capture/OCR tools with native Qt platform; no capture on launch\n"
              "  --self-test      test local storage, selection, OCR and clipboard\n"
              "  --check-capture  report the selected source's accessibility status without message text\n"
              "  --pid PID        target one matching source process for diagnostics\n"
              "  --provider KEY   choose an installed message provider\n"
              "  --list-providers list available message providers")
        return 0
    if "--version" in sys.argv:
        print("Spellcursor 0.1.0")
        return 0
    _configure_qt_platform()
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName("Spellcursor")
    apply_theme(application)
    if '--accessibility' in sys.argv:
        from .ui.frozen_overlay import FloatingPortalSpellcursor
        application.setQuitOnLastWindowClosed(False)
        control = FloatingPortalSpellcursor(backend='choose')
        control.closed.connect(application.quit)
        control.show()
        return application.exec()
    from .extensions.bundled import compose_message_sources
    from qtpy.QtCore import QSettings
    app_data = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    catalog, providers, _default_provider = compose_message_sources(app_data)
    if '--list-providers' in sys.argv:
        for key, provider in sorted(providers.items()):
            print(f'{key} · {provider.display_name}')
        return 0
    provider_key = QSettings().value('messageProvider', '', type=str)
    if '--provider' in sys.argv:
        index = sys.argv.index('--provider')
        if index + 1 >= len(sys.argv) or sys.argv[index + 1] not in providers:
            print('Message source is unavailable. Use --list-providers.', flush=True)
            return 2
        provider_key = sys.argv[index + 1]
    provider = providers.get(provider_key)
    if '--check-capture' in sys.argv:
        from .capture.accessibility import MAX_READ_TIMEOUT, read_snapshot
        process_id = None
        if '--pid' in sys.argv:
            index = sys.argv.index('--pid')
            try:
                process_id = int(sys.argv[index + 1])
                if process_id < 1:
                    raise ValueError
            except (IndexError, ValueError):
                print('Invalid accessibility process filter', flush=True)
                return 2
        snapshot = read_snapshot(adapter=provider, allow_inactive=True, process_id=process_id,
                                 timeout=MAX_READ_TIMEOUT)
        print(f"{snapshot['status']} · {len(snapshot['messages'])} exposed rows", flush=True)
        return 0 if snapshot['messages'] else 1
    if "--self-test" in sys.argv:
        return self_test(application)
    if '--snapshot' in sys.argv:
        from .storage.journal import Journal
        controller = SpellcursorController(journal=Journal(
            Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
            / 'observations.sqlite3'), owns_journal=True)
    else:
        from .ui.desktop import DesktopSpellcursor
        application.setQuitOnLastWindowClosed(False)
        try:
            controller = DesktopSpellcursor(provider=provider, providers=providers, catalog=catalog)
            if provider is None and provider_key:
                controller.status('The saved message source is unavailable. Choose a source in Settings.')
        except (OSError, sqlite3.Error) as error:
            QMessageBox.critical(None, 'Local history unavailable',
                'Spellcursor could not open its local history. Capture has not started. '
                'Restore a working backup or fix the file permissions, then reopen Spellcursor.\n\n'
                + str(error))
            return 1
    controller.show()
    return application.exec()

