"""Compact software-painted desktop overlay and durable observed-message actions."""
from pathlib import Path
import math
from datetime import datetime, timezone
from collections import deque

from PySide6.QtCore import QPointF, QRect, QRectF, QEvent, QSettings, QStandardPaths, QTimer, Qt, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QImage, QRegion, QPainter, QColor, QMouseEvent, QIcon, QPixmap, QFont, QFontMetricsF, QPen, QTextDocument, QTextCursor, QTextBlockFormat, QTextCharFormat
from PySide6.QtWidgets import (QApplication, QFileDialog, QMenu, QMessageBox,
    QToolTip, QFrame, QHBoxLayout, QPushButton, QTextEdit, QWidget, QSystemTrayIcon, QGraphicsOpacityEffect)

from .accessibility import AccessibilityCapture
from .archive import ArchiveWindow, save_text
from .journal import Journal, export_records
from .wrap import WrapCanvas
from .appearance import APPEARANCE as A
from .notes import NoteEditor, NotesWindow


class SelectionHandle(QPushButton):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.edge = None
        self.edge_key = None
        self.installEventFilter(owner)
        self.setCursor(Qt.SizeVerCursor)
        self.setStyleSheet('QPushButton { border:0; background:transparent; min-height:0; min-width:0; padding:0; margin:0; }')

    def event(self, event):
        if event.type() == QEvent.UngrabMouse and getattr(self, 'owner', None):
            self.owner._cancel()
        return super().event(event)

    def forward_mouse(self, event, method):
        point = QPointF(self.mapTo(self.owner, event.position().toPoint()))
        mapped = QMouseEvent(event.type(), point, event.globalPosition(),
                            event.button(), event.buttons(), event.modifiers())
        getattr(self.owner, method)(mapped)
        event.accept()

    def mousePressEvent(self, event):
        self.forward_mouse(event, 'mousePressEvent')

    def mouseMoveEvent(self, event):
        self.forward_mouse(event, 'mouseMoveEvent')

    def mouseReleaseEvent(self, event):
        self.forward_mouse(event, 'mouseReleaseEvent')

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Down) and self.edge:
            _, start, end, side = self.edge
            moving = start if side == 'start' else end
            index = max(0,min(len(self.owner.targets)-1,moving+(-1 if event.key()==Qt.Key_Up else 1)))
            self.owner.resize_run(start, end, side, index, move_cursor=False)
            # Resizing deliberately moves this edge; follow it for repeated arrows.
            fixed = end if side == 'start' else start
            moved_side = ('start' if index < fixed else 'end') if index != fixed else side
            key = (self.owner.targets[index]['id'], moved_side)
            for button in self.owner.handles:
                if button.edge_key == key:
                    button.setFocus(Qt.OtherFocusReason)
                    break
            event.accept()
        else:
            super().keyPressEvent(event)


class ReadingShade(QWidget):
    def __init__(self, owner):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.owner = owner
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._levels, self._goal, self._from = {}, {}, {}
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(180)
        curve = QEasingCurve(QEasingCurve.BezierSpline)
        curve.addCubicBezierSegment(QPointF(.25,.1),QPointF(.25,1),QPointF(1,1))
        self.animation.setEasingCurve(curve)
        self.animation.valueChanged.connect(self.frame)
        self.animation.finished.connect(owner.update_mask)

    def transition(self, selected, enabled):
        goal = {t['id']:1-A['readingOpacity'] if enabled and t['id'] not in selected else 0 for t in self.owner.targets}
        if goal == self._goal:
            return
        self.animation.stop()
        self._from = {ident:self._levels.get(ident,0) for ident in goal}
        self._goal = goal
        if self.owner.reduced_motion or self._from == goal:
            self.frame(1)
        else:
            self.animation.start()

    def frame(self, value):
        self._levels = {ident:self._from[ident]+(goal-self._from[ident])*value for ident,goal in self._goal.items()}
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        for target in self.owner.targets:
            level = self._levels.get(target['id'],0)
            painter.fillRect(self.owner.screen_rect(target['bounds']), QColor(25,29,32,round(255*level)))


class DesktopSpellcursor(WrapCanvas):
    def __init__(self, journal=None, source=None):
        super().__init__()
        self.setWindowTitle('Spellcursor · Message wrap')
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName('spellcursorOverlay')
        self.setStyleSheet('#spellcursorOverlay { background: transparent; }')
        self.transparent_background = True
        self._owns_journal = journal is None
        path = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)) / 'observations.sqlite3'
        self.journal = journal if journal is not None else Journal(path)
        self.source = source if source is not None else AccessibilityCapture(parent=self)
        self.scope = ''
        self.running = False
        self.selecting = False
        self._loading = False
        self._saved_selection = ()
        self._pending_observations = deque()
        self._press = None
        self._status = 'Right-click the circle for capture, history and export. Drag it onto a message to select.'
        self.history = ArchiveWindow(self.journal)
        self.notes_window = NotesWindow(self.journal)
        self.note_editor = None
        self.history.note_requested.connect(self.show_message_notes)
        self.snapshot_window = None
        self.toolbar = QFrame(self)
        self.toolbar.setAccessibleName('Selection actions')
        self.toolbar.setStyleSheet(f"QFrame {{ background:{A['toolbarBackground']}; border:1px solid {A['toolbarBorder']}; border-radius:{A['toolbarRadius']}px; padding:0; margin:0; }}"
            f"QPushButton {{ color:{A['text']}; background:transparent; border:0; border-radius:5px; padding:0; min-height:0; min-width:0; margin:0; font:{A['buttonFontPx']}px \"{A['fontFamily']}\"; }}"
            f"QPushButton:hover,QPushButton:checked {{ background:{A['buttonActive']}; }}"
            'QPushButton:focus { border:0; }')
        layout = QHBoxLayout(self.toolbar)
        layout.setContentsMargins(3,3,3,3)
        layout.setSpacing(A['toolbarGap'])
        self.magnify = QPushButton('Magnify', self.toolbar)
        self.magnify.setCheckable(True)
        self.reading = QPushButton('Reading focus', self.toolbar)
        self.reading.setCheckable(True)
        copy = QPushButton('Copy text', self.toolbar)
        copy.clicked.connect(self.copy_selection)
        self.note_button = QPushButton('Notes',self.toolbar)
        self.note_button.clicked.connect(lambda:self.show_message_notes())
        font = QFont(A['fontFamily'])
        font.setPixelSize(A['buttonFontPx'])
        for control in (self.magnify, self.reading, copy, self.note_button):
            control.setFont(font)
            control.setCursor(Qt.PointingHandCursor)
            width = round(QFontMetricsF(font).horizontalAdvance(control.text()))+2*A['buttonPaddingX']
            height = round(A['buttonFontPx']*A['buttonLineHeight'])+2*A['buttonPaddingY']
            control.setStyleSheet(f'QPushButton {{ min-width:{width}px; max-width:{width}px; min-height:{height}px; max-height:{height}px; }}')
            control.installEventFilter(self)
            control.setAccessibleName(control.text())
            layout.addWidget(control)
        self._toolbar_wanted = False
        self._toolbar_opacity = QGraphicsOpacityEffect(self.toolbar)
        self._toolbar_opacity.setOpacity(0)
        self.toolbar.setGraphicsEffect(self._toolbar_opacity)
        self._toolbar_delay = QTimer(self, singleShot=True, interval=A['toolbarDelayMs'])
        self._toolbar_fade = QVariantAnimation(self)
        self._toolbar_fade.setDuration(A['toolbarFadeMs'])
        self._toolbar_fade.setStartValue(0.0)
        self._toolbar_fade.setEndValue(1.0)
        self._toolbar_fade.valueChanged.connect(self._toolbar_opacity.setOpacity)
        self._toolbar_fade.valueChanged.connect(lambda _: self.update())
        self._toolbar_delay.timeout.connect(self._toolbar_fade.start)
        self.magnify.toggled.connect(self.refresh_reading)
        self.reading.toggled.connect(self.update_mask)
        self.magnified_text = QTextEdit(self)
        self.magnified_text.setReadOnly(True)
        self.magnified_text.setAccessibleName('Magnified captured message text')
        self.magnified_text.setStyleSheet('QTextEdit { color:#c8d0d0; background:#191d20; border:0; border-radius:11px; padding:0; font:19px \"Noto Sans\"; }')
        self._reading_records = {}
        self._reader_documents = {}
        self._readers = [self.magnified_text]
        self.shade = ReadingShade(self)
        self.handles = []
        self.animation.stateChanged.connect(lambda *_: self.update_mask())
        self.source.snapshot_ready.connect(self.accept_snapshot)
        self.source.failed.connect(self.source_failed)
        self.selection_changed.connect(self.remember_selection)
        self.copy_requested.connect(self.copy_selection)
        geometry = QApplication.primaryScreen().virtualGeometry()
        self.setGeometry(geometry)
        self.handle_position = QSettings().value('handlePosition', QPointF(max(12, geometry.width()-84), 80), type=QPointF) if self._owns_journal else QPointF(max(12, geometry.width()-84), 80)
        self._blank = QImage(geometry.size(), QImage.Format_ARGB32_Premultiplied)
        self._blank.fill(Qt.transparent)
        self.set_source(self._blank, [])
        self.setAccessibleName('Spellcursor message wrap')
        self.setToolTip('')
        self.update_mask()
        self.source.allow_inactive = lambda: bool(self.scope and self.targets
            and QApplication.applicationState() == Qt.ApplicationActive
            and QApplication.activeWindow() is self)
        self.tray = None
        if self._owns_journal and QSystemTrayIcon.isSystemTrayAvailable():
            icon = QPixmap(46,46)
            icon.fill(Qt.transparent)
            painter = QPainter(icon)
            painter.setRenderHint(QPainter.Antialiasing)
            self._paint_handle(painter, QRectF(1,1,44,44))
            painter.end()
            self.tray = QSystemTrayIcon(QIcon(icon), self)
            self.tray.setToolTip('Spellcursor · select, read and copy messages')
            self.tray.setContextMenu(self.build_menu())
            self.tray.activated.connect(lambda reason: self.begin_selection()
                if reason == QSystemTrayIcon.Trigger else None)
            self.tray.show()
        if self._owns_journal and QSettings().value('captureEnabled', False, type=bool):
            QTimer.singleShot(0, self.start_capture)

    def update_mask(self):
        region = (QRegion(self.handle_rect().adjusted(-6,-6,6,6).toAlignedRect(), QRegion.Ellipse)
                  if self.show_handle else QRegion())
        if self.selecting:
            conversation = QRectF()
            for target in self.targets:
                conversation = conversation.united(self.screen_rect(target['bounds']))
            region |= QRegion(conversation.adjusted(-7,-7,7,7).toAlignedRect())
        for run in self.selected_runs():
            rect = self.run_rect(run).toAlignedRect()
            region |= QRegion(rect.adjusted(-9,-9,9,9)) - QRegion(rect.adjusted(5,5,-5,-5))
        if not self._preview.isEmpty():
            region |= QRegion(self._preview.adjusted(-10,-10,10,10).toAlignedRect())
        if self.animation.state() == QVariantAnimation.Running:
            region |= QRegion(self.active_rect().adjusted(-10,-10,10,10).toAlignedRect())
        focused = QApplication.focusWidget()
        focused_key = focused.edge_key if focused in self.handles else None
        edges = self.edge_handles()
        focus_target = None
        while len(self.handles) < len(edges):
            self.handles.append(SelectionHandle(self))
        for index, button in enumerate(self.handles):
            button.setVisible(index < len(edges))
            if index < len(edges):
                button.edge = edges[index]
                _, start, end, side = button.edge
                button.edge_key = (self.targets[start if side == 'start' else end]['id'], side)
                if button.edge_key == focused_key:
                    focus_target = button
                button.setGeometry(edges[index][0].toAlignedRect())
                button.setAccessibleName('Adjust selection '+edges[index][3]+'. Use Up and Down arrows.')
            else:
                button.edge = button.edge_key = None
        if focused_key is not None:
            (focus_target if focus_target is not None else self).setFocus(Qt.OtherFocusReason)
        for handle, *_ in edges:
            region |= QRegion(handle.adjusted(-7,-7,7,7).toAlignedRect())
        active = self.active_run()
        show = bool(active) and not self._drag
        self.reveal_toolbar(show)
        if show:
            rect = self.active_rect()
            size = self.toolbar.sizeHint()
            x = max(0, min(self.width()-size.width(), round(rect.right()-size.width()-A['toolbarInset']-1)))
            y = round(rect.bottom()+A['toolbarBottom']-size.height()-1)
            if y+size.height() > self.height():
                y = max(0, round(rect.top()-size.height()-7))
            self.toolbar.setGeometry(x,y,size.width(),size.height())
            region |= QRegion(self.toolbar.geometry().adjusted(-10,-6,10,14))
        runs = self.selected_runs() if show and self.magnify.isChecked() else []
        while len(self._readers) < len(runs):
            reader = QTextEdit(self)
            reader.setReadOnly(True)
            reader.setAccessibleName('Magnified captured message text')
            reader.setStyleSheet(self.magnified_text.styleSheet())
            self._readers.append(reader)
        for i, reader in enumerate(self._readers):
            reader.setVisible(i < len(runs))
            if i < len(runs):
                run = runs[i]
                rect = self.run_rect(run).adjusted(13,13,-13,-13)
                reader.setDocument(self.reader_document(run))
                reader.setGeometry(rect.toAlignedRect())
                region |= QRegion(reader.geometry())
        visible_ids = self.provisional_selection_ids()
        shade_visible = bool(visible_ids) and self.reading.isChecked()
        self.shade.transition(visible_ids,shade_visible)
        self.shade.setGeometry(self.geometry())
        self.shade.setVisible(bool(self.targets) and (shade_visible or self.shade.animation.state()==QVariantAnimation.Running))
        if shade_visible:
            self.shade.update()
            self.raise_()
        self.toolbar.raise_()
        self.setMask(region)

    def refresh_reading(self, *_):
        records = {r['message_id']:r for r in self.selected_records()} if self.magnify.isChecked() else {}
        if records != self._reading_records:
            self._reading_records = records
            self.retire_reader_documents(list(self._reader_documents))
        visible_keys = {tuple(self.targets[i]['id'] for i in run) for run in self.selected_runs()}
        for key in list(self._reader_documents):
            if key not in visible_keys:
                self.retire_reader_documents([key])
        self.refresh_active_geometry()
        self.update_mask()
        self.update()

    def retire_reader_documents(self, keys):
        for key in keys:
            document = self._reader_documents.pop(key)
            for reader in self._readers:
                if reader.document() is document:
                    reader.setDocument(QTextDocument(reader))
            document.deleteLater()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.FocusIn:
            watched.setProperty('focusVisible', event.reason() != Qt.MouseFocusReason)
            self.update()
        elif event.type() == QEvent.FocusOut:
            watched.setProperty('focusVisible', False)
            self.update()
        return super().eventFilter(watched, event)

    def reader_document(self, run):
        key = tuple(self.targets[i]['id'] for i in run)
        if key not in self._reader_documents:
            doc = QTextDocument(self)
            doc.setDocumentMargin(0)
            font = QFont(A['fontFamily'])
            font.setPixelSize(19)
            doc.setDefaultFont(font)
            cursor = QTextCursor(doc)
            block = QTextBlockFormat()
            block.setLineHeight(30.4,QTextBlockFormat.FixedHeight.value)
            cursor.setBlockFormat(block)
            first = True
            for ident in key:
                record = self._reading_records.get(ident)
                if record is None:
                    continue
                if not first:
                    cursor.insertBlock(block)
                    cursor.insertBlock(block)
                first = False
                header = ' · '.join(v for v in (record['author'],record['source_time']) if v)
                if header:
                    header_font = QFont(A['fontFamily']);header_font.setPixelSize(14)
                    style = QTextCharFormat();style.setFont(header_font);style.setForeground(QColor(A['text']))
                    cursor.insertText(header,style)
                    cursor.insertBlock(block)
                style = QTextCharFormat();style.setFont(font);style.setForeground(QColor('#c8d0d0'))
                cursor.insertText(record['text'],style)
            self._reader_documents[key] = doc
        doc = self._reader_documents[key]
        doc.setTextWidth(max(1,super().run_rect(run).width()-26))
        return doc

    def run_rect(self, run):
        rect = super().run_rect(run)
        if hasattr(self,'_reader_documents') and self.magnify.isChecked() and run:
            needed = math.ceil(self.reader_document(run).size().height())+26
            rect.setHeight(max(rect.height(),min(needed,max(30,self.height()-rect.top()-45))))
        return rect

    def reveal_toolbar(self, wanted):
        if not wanted:
            self._toolbar_delay.stop()
            self._toolbar_fade.stop()
            self._toolbar_opacity.setOpacity(0)
        elif self.reduced_motion:
            self._toolbar_delay.stop()
            self._toolbar_fade.stop()
            self._toolbar_opacity.setOpacity(1)
        elif not self._toolbar_wanted:
            self._toolbar_opacity.setOpacity(0)
            self._toolbar_delay.start()
        self._toolbar_wanted = wanted
        self.toolbar.setVisible(wanted)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._toolbar_wanted:
            opacity = self._toolbar_opacity.opacity()
            painter.setBrush(Qt.NoBrush)
            for spread in range(12,0,-1):
                painter.setPen(QPen(QColor(0,0,0,round(5*opacity)),spread*2))
                painter.drawRoundedRect(QRectF(self.toolbar.geometry()).translated(0,4),9,9)
        focused = QApplication.focusWidget()
        if focused is not None and focused.property('focusVisible') and (focused in self.handles or focused.parentWidget() is self.toolbar):
            painter.setPen(QPen(QColor('#dcfff0'),2))
            painter.setBrush(Qt.NoBrush)
            origin = focused.mapTo(self,QPointF(0,0).toPoint())
            painter.drawRect(QRectF(origin.x(),origin.y(),focused.width(),focused.height()).adjusted(-5,-5,5,5))

    def image_rect(self):
        # Desktop positions stay 1:1 even when KWin reserves taskbar space.
        return QRectF(0, 0, self.image.width(), self.image.height())

    def _cancel(self):
        self._press = None
        super()._cancel()
        if hasattr(self, 'handles'):
            self.show_handle = not any(t['id'] in self.selected_ids for t in self.targets)
            self.update_mask()

    def place_handle(self, point):
        self.handle_position = QPointF(max(4,min(self.width()-50,point.x())),
                                      max(4,min(self.height()-50,point.y())))
        if not self._drag and not self.active_run():
            self.refresh_active_geometry()
        self.update_mask()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'handles'):
            self.place_handle(self.handle_position)

    def _animate(self, value):
        super()._animate(value)
        self.update_mask()

    def status(self, text):
        self._status = text
        self.setToolTip('')
        self.setAccessibleDescription(text)

    def source_failed(self, message):
        if not self._drag:
            self.set_source(self._blank, [])
            self.show_handle = True
            self.update_mask()
        self.status(message)

    def start_capture(self):
        if not self.flush_pending():
            return
        self.running = True
        if self._owns_journal:
            QSettings().setValue('captureEnabled', True)
        self.source.start()
        self.status('Observing Discord and backing up exposed messages locally.')

    def pause_capture(self):
        self.running = False
        if self._owns_journal:
            QSettings().setValue('captureEnabled', False)
        self.source.stop()
        self.selecting = False
        self.set_source(self._blank, [])
        self.show_handle = True
        self.update_mask()
        self.status('Capture paused. Stored history and selection remain available.')

    def accept_snapshot(self, snapshot):
        scope = snapshot.get('scope', '')
        if not scope:
            if not self._drag:
                self.set_source(self._blank, [])
                self.show_handle = True
                self.update_mask()
            self.status(snapshot.get('status', 'No message conversation is exposed.'))
            return
        at = datetime.now(timezone.utc).isoformat()
        self._pending_observations.extend(dict(scope=scope, message_id=message['id'],
            text=message['text'], author=message.get('author',''),
            source_time=message.get('source_time',''), source='discord-accessibility',
            identity='exposed-channel-message-id', observed_at=at) for message in snapshot['messages'])
        if not self.flush_pending():
            return
        # Keep saving during a drag, but avoid replacing its geometry/state.
        if self._drag:
            return
        origin = self.geometry().topLeft()
        targets = []
        for message in snapshot['messages']:
            x,y,w,h = message['bounds']
            rect = QRect(x-origin.x(), y-origin.y(), w, h).intersected(self._blank.rect())
            if not rect.isEmpty():
                targets.append(dict(id=message['id'], bounds=rect, text=message['text']))
        self._loading = True
        try:
            changed_scope = self.scope != scope
            self.scope = scope
            self.set_source(self._blank, targets, reset=changed_scope)
            if changed_scope:
                restored = self.journal.selected(scope)
                self.journal.set_selected(scope, restored)
                self._saved_selection = tuple(restored)
                self.set_selected(restored)
        except Exception as error:
            self.scope = ''
            self._saved_selection = ()
            self.set_selected([])
            self.pause_capture()
            self.status('Selection could not be restored. Capture paused: ' + str(error))
            return
        finally:
            self._loading = False
        self.show_handle = not any(target['id'] in self.selected_ids for target in targets)
        if self.magnify.isChecked():
            self.refresh_reading()
        else:
            self.update_mask()
        self.status(f'{len(targets)} visible messages · {len(self.selected_ids)} selected · saved locally. '
                    + ('' if snapshot.get('complete') else 'Partial accessibility read.'))

    def flush_pending(self):
        try:
            while self._pending_observations:
                self.journal.observe(**self._pending_observations[0])
                self._pending_observations.popleft()
        except Exception as error:
            self.pause_capture()
            self.status('Backup failed; unsaved observations retained. Start capture to retry: ' + str(error))
            QToolTip.showText(self.mapToGlobal(self.handle_rect().center().toPoint()), self._status, self)
            return False
        return True

    def remember_selection(self, *_):
        if self.scope and not self._loading:
            try:
                self.journal.set_selected(self.scope, self.selected_ids)
                self._saved_selection = self.selected_ids
            except Exception as error:
                blocked = self.blockSignals(True)
                try:
                    self.set_selected(self._saved_selection)
                finally:
                    self.blockSignals(blocked)
                self.status('Selection could not be saved; previous selection restored: ' + str(error))
        self.show_handle = not any(target['id'] in self.selected_ids for target in self.targets)
        if self.magnify.isChecked() and not self._loading:
            self.refresh_reading()
        else:
            self.update_mask()

    def selected_records(self):
        return self.journal.selected_records(self.scope)

    def copy_selection(self):
        records = self.selected_records()
        if records:
            QApplication.clipboard().setText(export_records(records, 'txt'))
            self.status(f'{len(records)} selected messages copied.')

    def save_selection(self, format):
        records = self.selected_records()
        if not records:
            self.status('Select messages before exporting.')
            return
        path, _ = QFileDialog.getSaveFileName(None, 'Export selected messages',
                                             'spellcursor-selection.'+format, format.upper()+' (*.'+format+')')
        if path:
            try:
                save_text(path, export_records(records, format), protected_path=self.journal.path)
                self.status(f'{len(records)} selected messages exported.')
            except Exception as error:
                QMessageBox.warning(None, 'Export failed', str(error))

    def show_message_notes(self, basis=None):
        if self.note_editor is not None and self.note_editor.isVisible():
            self.note_editor.raise_();self.note_editor.activateWindow();return
        try:
            if basis is None:
                selected = self.selected_records()
                ident = self.targets[self._focus]['id'] if 0 <= self._focus < len(self.targets) else None
                basis = next((r for r in selected if r['message_id'] == ident), None) or (selected[0] if selected else None)
            if basis is None:
                self.show_notes();return
            self.note_editor = NoteEditor(self.journal,basis)
            self.note_editor.saved.connect(self.notes_window.refresh)
            self.note_editor.show();self.note_editor.raise_();self.note_editor.activateWindow()
        except Exception as error:
            self.status(f'Could not open notes: {error}')

    def show_notes(self):
        self.notes_window.refresh();self.notes_window.show()
        self.notes_window.raise_();self.notes_window.activateWindow()

    def show_history(self):
        self.history.refresh()
        self.history.show()
        self.history.raise_()
        self.history.activateWindow()

    def show_snapshot(self):
        if self.snapshot_window is None:
            from .app import SpellcursorController
            self.snapshot_window = SpellcursorController(standalone=False)
        self.snapshot_window.show()
        self.snapshot_window.capture_screen()

    def build_menu(self):
        menu = QMenu(self)
        capture = menu.addAction('Start Discord capture + backup',
                       lambda: self.pause_capture() if self.running else self.start_capture())
        menu.aboutToShow.connect(lambda: capture.setText('Pause capture' if self.running else 'Start Discord capture + backup'))
        menu.addAction('Select messages', self.begin_selection)
        menu.addAction('Let clicks through', self.end_selection)
        menu.addAction('Copy selected text', self.copy_selection)
        exports = menu.addMenu('Export selected')
        for format in ('txt','html','csv','json'):
            exports.addAction(format.upper(), lambda _checked=False, f=format: self.save_selection(f))
        menu.addAction('Message notes',lambda:self.show_message_notes())
        menu.addAction('Notes & tags',self.show_notes)
        menu.addAction('Local history and backups', self.show_history)
        menu.addAction('Capture a frozen snapshot', self.show_snapshot)
        motion = menu.addAction('Reduce motion')
        motion.setCheckable(True)
        motion.setChecked(self.reduced_motion)
        menu.aboutToShow.connect(lambda: motion.setChecked(self.reduced_motion))
        motion.toggled.connect(lambda value: setattr(self,'reduced_motion',value))
        menu.addSeparator()
        menu.addAction('Quit Spellcursor', self.close)
        return menu

    def menu(self, point):
        menu = self.build_menu()
        menu.exec(point)
        menu.deleteLater()

    def begin_selection(self):
        self.selecting = True
        self.update_mask()
        self.activateWindow()
        self.setFocus()
        self.status('Selection mode · Ctrl toggles, Shift extends. Escape returns clicks to Discord.')

    def end_selection(self):
        self.selecting = False
        self.clearFocus()
        self.update_mask()

    def contextMenuEvent(self, event):
        self.menu(event.globalPos())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = event.position()
            self.begin_selection()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        stationary = self._press is not None and self._drag is not None and not self._drag['moved']
        on_handle = self._press is not None and self.handle_rect().contains(self._press)
        if stationary and on_handle:
            self._cancel()
            return
        free = (self._drag_index(event.position()) if self._drag and self._drag['moved']
                else self._hit(event.position())) < 0
        on_selection = self._drag is not None and (self._drag['edge'] is not None
            or any(self.run_rect(run).adjusted(-9,-9,9,9).contains(self._press)
                   for run in self.selected_runs()))
        super().mouseReleaseEvent(event)
        if stationary and free and not on_selection:
            self.set_selected([])
        if self._press is not None and free and not stationary:
            self.place_handle(event.position()-QPointF(23,23))
            if self._owns_journal:
                QSettings().setValue('handlePosition', self.handle_position)
        self.update_mask()
        self.update()
        self._press = None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self._drag:
            self.show_handle = self._hover < 0
            self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_N and event.modifiers() & Qt.ControlModifier:
            self.show_message_notes();event.accept();return
        if event.key() == Qt.Key_Escape and not self._drag:
            self.magnify.setChecked(False)
            self.reading.setChecked(False)
            self.set_selected([])
            self._anchor = None
            self.end_selection()
            return
        if event.key() == Qt.Key_Menu:
            self.menu(self.mapToGlobal(self.handle_rect().center().toPoint()))
            return
        super().keyPressEvent(event)
        self.update_mask()

    def wheelEvent(self, event):
        if hasattr(self.source, 'request_scroll'):
            self.source.request_scroll('down' if event.angleDelta().y() < 0 else 'up')
            event.accept()

    def closeEvent(self, event):
        if self.note_editor is not None and self.note_editor.isVisible() and not self.note_editor.close():
            event.ignore();return
        if not self.notes_window.close():
            event.ignore();return
        if self._pending_observations and not self.flush_pending():
            QMessageBox.warning(None, 'Unsaved observations',
                'The pending backup could not be saved. Free storage or fix the database permissions, then retry.')
            event.ignore()
            return
        self.animation.stop()
        self.feedback.stop()
        self._toolbar_delay.stop()
        self._toolbar_fade.stop()
        self.shade.animation.stop()
        self.source.stop()
        if self.tray is not None:
            self.tray.hide()
        self.source.snapshot_ready.disconnect(self.accept_snapshot)
        self.history.close()
        self.shade.close()
        if self.snapshot_window is not None:
            self.snapshot_window.close()
        if self._owns_journal:
            self.journal.close()
            QApplication.instance().quit()
        event.accept()
