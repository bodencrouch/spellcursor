"""Compact software-painted desktop overlay and durable observed-message actions."""
from pathlib import Path
from datetime import datetime, timezone
from collections import deque

from PySide6.QtCore import QPointF, QRect, QRectF, QEvent, QSettings, QStandardPaths, QTimer, Qt
from PySide6.QtGui import QImage, QRegion, QPainter, QColor, QMouseEvent, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QFileDialog, QMenu, QMessageBox,
    QToolTip, QFrame, QHBoxLayout, QPushButton, QTextEdit, QWidget, QSystemTrayIcon)

from .accessibility import AccessibilityCapture
from .archive import ArchiveWindow, save_text
from .journal import Journal, export_records
from .wrap import WrapCanvas


class SelectionHandle(QPushButton):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.edge = None
        self.edge_key = None
        self.setCursor(Qt.SizeVerCursor)
        self.setStyleSheet('QPushButton { border:0; background:transparent; }'
                          'QPushButton:focus { border:1px solid #dcfff0; border-radius:7px; }')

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
            self.owner.resize_run(start, end, side, index)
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

    def paintEvent(self, event):
        painter = QPainter(self)
        for target in self.owner.targets:
            if target['id'] not in self.owner.selected_ids:
                painter.fillRect(self.owner.screen_rect(target['bounds']), QColor(25,29,32,198))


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
        self._status = 'Click the circle for capture, history and export. Drag it onto a message to select.'
        self.history = ArchiveWindow(self.journal)
        self.snapshot_window = None
        self.toolbar = QFrame(self)
        self.toolbar.setAccessibleName('Selection actions')
        self.toolbar.setStyleSheet('QFrame { background:#25332c; border:1px solid #526b5e; border-radius:9px; }'
            'QPushButton { color:#e5e9e9; background:transparent; border:0; border-radius:5px; padding:4px 9px; font:11px sans-serif; }'
            'QPushButton:hover,QPushButton:checked { background:#465f51; }'
            'QPushButton:focus { border:1px solid #dcfff0; }')
        layout = QHBoxLayout(self.toolbar)
        layout.setContentsMargins(3,3,3,3)
        layout.setSpacing(3)
        self.magnify = QPushButton('Magnify', self.toolbar)
        self.magnify.setCheckable(True)
        self.reading = QPushButton('Reading focus', self.toolbar)
        self.reading.setCheckable(True)
        copy = QPushButton('Copy text', self.toolbar)
        copy.clicked.connect(self.copy_selection)
        for control in (self.magnify, self.reading, copy):
            control.setAccessibleName(control.text())
            layout.addWidget(control)
        self.magnify.toggled.connect(self.update_mask)
        self.reading.toggled.connect(self.update_mask)
        self.magnified_text = QTextEdit(self)
        self.magnified_text.setReadOnly(True)
        self.magnified_text.setAccessibleName('Magnified captured message text')
        self.magnified_text.setStyleSheet('QTextEdit { color:#e5e9e9; background:#191d20; border:1px solid #b8e5d2; border-radius:14px; padding:12px; font:19px sans-serif; }')
        self.shade = ReadingShade(self)
        self.handles = []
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
        for target in self.targets:
            rect = self.screen_rect(target['bounds']).toAlignedRect()
            if self.selecting:
                region |= QRegion(rect.adjusted(-7,-7,7,7))
        for run in self.selected_runs():
            rect = self.run_rect(run).toAlignedRect()
            region |= QRegion(rect.adjusted(-9,-9,9,9)) - QRegion(rect.adjusted(5,5,-5,-5))
        if not self._preview.isEmpty():
            region |= QRegion(self._preview.adjusted(-10,-10,10,10).toAlignedRect())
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
            region |= QRegion(handle.adjusted(-4,-4,4,4).toAlignedRect())
        runs = self.selected_runs()
        active = next((run for run in runs if self._focus in run), runs[-1] if runs else [])
        show = bool(active) and not self._drag
        self.toolbar.setVisible(show)
        self.magnified_text.setVisible(show and self.magnify.isChecked())
        if show:
            rect = self.run_rect(active)
            size = self.toolbar.sizeHint()
            x = max(0, min(self.width()-size.width(), round(rect.right()-size.width()-5)))
            y = round(rect.bottom()+7)
            if y+size.height() > self.height():
                y = max(0, round(rect.top()-size.height()-7))
            self.toolbar.setGeometry(x,y,size.width(),size.height())
            region |= QRegion(self.toolbar.geometry())
            if self.magnify.isChecked():
                text = '\n\n'.join(record['text'] for record in self.selected_records())
                if self.magnified_text.toPlainText() != text:
                    self.magnified_text.setPlainText(text)
                width = min(520, self.width())
                height = min(240, self.height())
                self.magnified_text.setGeometry(max(0,min(x,self.width()-width)),
                    max(0,min(y+size.height()+7,self.height()-height)),width,height)
                region |= QRegion(self.magnified_text.geometry())
        shade_visible = show and self.reading.isChecked()
        self.shade.setGeometry(self.geometry())
        self.shade.setVisible(shade_visible)
        if shade_visible:
            self.shade.update()
            self.raise_()
        self.setMask(region)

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
            self.menu(event.globalPosition().toPoint())
            return
        free = (self._drag_index(event.position()) if self._drag and self._drag['moved']
                else self._hit(event.position())) < 0
        super().mouseReleaseEvent(event)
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
        if self._pending_observations and not self.flush_pending():
            QMessageBox.warning(None, 'Unsaved observations',
                'The pending backup could not be saved. Free storage or fix the database permissions, then retry.')
            event.ignore()
            return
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
