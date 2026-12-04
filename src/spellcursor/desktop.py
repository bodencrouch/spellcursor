"""Compact software-painted desktop overlay and durable observed-message actions."""
from pathlib import Path
from dataclasses import replace
import math
import json

from qtpy.QtCore import QPointF, QRect, QRectF, QEvent, QSettings, QStandardPaths, QTimer, Qt, QVariantAnimation, QEasingCurve, Slot
from qtpy.QtGui import QImage, QRegion, QPainter, QColor, QMouseEvent, QIcon, QPixmap, QFont, QFontMetricsF, QPen, QTextDocument, QTextCursor, QTextBlockFormat, QTextCharFormat, QCursor, QKeySequence
from qtpy.QtWidgets import (QApplication, QFileDialog, QMenu, QMessageBox,
    QToolTip, QFrame, QHBoxLayout, QPushButton, QTextEdit, QWidget, QSystemTrayIcon,
    QGraphicsOpacityEffect, QShortcut)

from .accessibility import AccessibilityCapture
from .archive import ArchiveWindow, save_text
from .journal import Journal, export_records
from .spool import ObservationSpool, SpoolError, SpoolFull
from .observation_ingestion import (snapshot_observations, flush_observations,
    QueueReadError, JournalWriteError, QueueAcknowledgeError)
from .wrap import WrapCanvas
from .appearance import APPEARANCE as A
from .notes import NoteEditor, NotesWindow
from .extensions import BUILTIN_ACTION_IDS, current_platform, discover_extensions, action_command
from .extension_settings import ActionSettingsDialog
from .drag_reactions import matching_reactions, validated_target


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
        owner = getattr(self, 'owner', None)
        if event.type() == QEvent.UngrabMouse and owner and owner._drag:
            drag = owner._drag
            owner._defer_lost_grab(drag)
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
    def __init__(self, journal=None, source=None, *, provider=None, providers=None,
                 catalog=None, source_factory=None):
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
        self.provider = provider
        self.message_providers = dict(providers or {})
        if provider is not None:
            self.message_providers.setdefault(provider.key, provider)
        self._source_factory = source_factory or (lambda policy: AccessibilityCapture(adapter=policy, parent=self))
        self.source = source if source is not None else self._source_factory(provider)
        self._source_connections = []
        self._message_source_active = False
        self._ignore_snapshots_until_started = False
        self._generic_target = None
        self._generic_key = None
        self.scope = ''
        self._export_in_progress = False
        self._export_close_revision = 0
        self._export_destroyed = False
        self.destroyed.connect(lambda: setattr(self, '_export_destroyed', True))
        self.running = False
        self._capture_session_id = ''
        self._coverage_warning = ''
        self._spool_path = Path(self.journal.path).with_name('pending-observations.sqlite3')
        self._spool = None
        self._spool_warning = ''
        self._spool_warning_state = ''
        self._spool_pending_count = 0
        try:
            self._spool = ObservationSpool(self._spool_path)
        except Exception:
            self._spool_warning_state = 'unavailable'
            self._spool_warning = ('The durable observation queue is unavailable; '
                                   'capture cannot safely continue until it is repaired.')
        # Keep this small compatibility surface for status, erase and callers;
        # storage itself is always the separate SQLite spool.
        self._pending_observations = self._spool
        self._coverage_retry = QTimer(self)
        self._coverage_retry.setSingleShot(True)
        self._coverage_retry.timeout.connect(self._retry_capture_coverage)
        self.selecting = False
        self._loading = False
        self._saved_selection = ()
        self._press = None
        self._status = 'Right-click the wand for capture, history and export. Drag it onto a message to select.'
        self.history = ArchiveWindow(self.journal)
        self.notes_window = NotesWindow(self.journal)
        self.note_editor = None
        self.history.note_requested.connect(self.show_message_notes)
        self.history.erase_requested.connect(self.erase_local_history)
        self.snapshot_window = None
        self.accessibility_window = None
        from .extensions import ExtensionCatalog
        self.extension_catalog = replace(catalog, app_id=provider.key if provider else None) if catalog else ExtensionCatalog((), (), None, current_platform())
        self._action_specs = {action.id: action for action in self.extension_catalog.actions}
        from .desktop_menu import migrate_action_preferences
        migrate_action_preferences(self._action_specs.values())
        self._action_shortcuts = []
        self._install_action_shortcuts()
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
        self.animation.stateChanged.connect(self.update_mask)
        self._connect_source()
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
        # The user requested continuous local backup by default. They can pause
        # it from the wand menu or tray; paused state is remembered on restart.
        self._startup_timer = QTimer(self, singleShot=True)
        if self._owns_journal and self.provider is not None and QSettings().value('captureEnabled', True, type=bool):
            self._startup_timer.timeout.connect(self.start_capture)
        else:
            self._startup_timer.timeout.connect(self.recover_pending)
        self._startup_timer.start(0)

    @property
    def provider_name(self):
        return self.provider.display_name if self.provider else 'message source'

    @property
    def provider_source(self):
        return self.provider.source_name if self.provider else 'accessibility'

    @property
    def provider_identity(self):
        return self.provider.identity_name if self.provider else 'provider-message-id'

    def _connect_source(self):
        source = self.source
        def snapshot(value):
            if self.source is source:
                self.accept_snapshot(value)
        def failed(value):
            if self.source is source:
                self.source_failed(value)
        def element(value):
            if self.source is source:
                self.accept_element(value)
        self._source_connections = [(source.snapshot_ready, snapshot), (source.failed, failed)]
        if hasattr(source, 'element_ready'):
            self._source_connections.append((source.element_ready, element))
        for signal, callback in self._source_connections:
            signal.connect(callback)
        source.allow_inactive = lambda: bool(self.running or (self.scope and self.targets
            and QApplication.applicationState() == Qt.ApplicationActive
            and QApplication.activeWindow() is self))

    def _disconnect_source(self):
        for signal, callback in self._source_connections:
            try:
                signal.disconnect(callback)
            except (RuntimeError, TypeError):
                pass
        self._source_connections = []

    def set_message_provider(self, key):
        """Replace a source without mixing late reads, selections or provenance."""
        provider = self.message_providers.get(key) if key is not None else None
        if key is not None and provider is None:
            self.status('That message source is unavailable.')
            return False
        if provider is self.provider:
            return True
        if self.note_editor is not None and self.note_editor.isVisible() and not self.note_editor.close():
            return False
        if not self.flush_pending():
            return False
        # Construct first so a failure leaves the existing source in service.
        try:
            replacement = self._source_factory(provider)
        except Exception:
            self.status('The message source could not be started.')
            return False
        was_running = self.running
        self.pause_capture()
        self._startup_timer.stop()
        previous = self.source
        self._disconnect_source()
        self.source = replacement  # Queued callbacks also check this identity.
        self.provider = provider
        self._connect_source()
        self._loading = True
        try:
            self._cancel()
            self.scope = ''
            self._saved_selection = ()
            self._reading_records = {}
            self.retire_reader_documents(list(self._reader_documents))
            self.set_source(self._blank, [], reset=True)
            self._message_source_active = False
            self.show_handle = True
        finally:
            self._loading = False
        if previous.parent() is self:
            previous.deleteLater()
        self.extension_catalog = replace(self.extension_catalog, app_id=key)
        self._action_specs = {action.id: action for action in self.extension_catalog.actions}
        self._install_action_shortcuts()
        if self._owns_journal:
            QSettings().setValue('messageProvider', key or '')
        if self.tray is not None:
            self.tray.setContextMenu(self.build_menu())
        self.update_mask()
        self.update()
        if was_running and provider is not None:
            self.start_capture()
        else:
            self.status(f'Message source: {self.provider_name}. Recording is paused.' if provider
                        else 'Choose a message source in Settings to record messages.')
        return True

    @Slot()
    def update_mask(self):
        region = (QRegion(self.handle_rect().adjusted(-6,-6,6,6).toAlignedRect(), QRegion.Ellipse)
                  if self.show_handle else QRegion())
        if self._visible_warning():
            region |= QRegion(self.warning_rect().toAlignedRect())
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
        if self._drag and self._generic_target:
            x,y,w,h = self._generic_target['bounds']
            origin = self.geometry().topLeft()
            region |= QRegion(QRectF(x-origin.x(),y-origin.y(),w,h).adjusted(-8,-8,8,8).toAlignedRect())
        # Preserve the child receiving the implicit mouse grab until release.
        # Moving or hiding it mid-gesture can strand the preview without release.
        if self._drag:
            for button in self.handles:
                if button.isVisible():
                    region |= QRegion(button.geometry().adjusted(-7,-7,7,7))
        else:
            focused = QApplication.focusWidget()
            focused_key = focused.edge_key if focused in self.handles else None
            edges = self.edge_handles()
            focus_target = None
            while len(self.handles) < len(edges):
                self.handles.append(SelectionHandle(self))
            for index, button in enumerate(self.handles):
                visible = index < len(edges)
                if button.isVisible() != visible:
                    button.setVisible(visible)
                if index < len(edges):
                    button.edge = edges[index]
                    _, start, end, side = button.edge
                    button.edge_key = (self.targets[start if side == 'start' else end]['id'], side)
                    if button.edge_key == focused_key:
                        focus_target = button
                    geometry = edges[index][0].toAlignedRect()
                    if button.geometry() != geometry:
                        button.setGeometry(geometry)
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
        shade_geometry = self.geometry()
        if self.shade.geometry() != shade_geometry:
            self.shade.setGeometry(shade_geometry)
        shade_wanted = bool(self.targets) and (shade_visible or self.shade.animation.state()==QVariantAnimation.Running)
        if self.shade.isVisible() != shade_wanted:
            self.shade.setVisible(shade_wanted)
        if shade_visible:
            self.shade.update()
            self.raise_()
        self.toolbar.raise_()
        if self.mask() != region:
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
        if self.toolbar.isVisible() != wanted:
            self.toolbar.setVisible(wanted)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        warning = self._visible_warning()
        if warning:
            badge = self.warning_rect()
            painter.setPen(QPen(QColor('#e8b45c'), 1))
            painter.setBrush(QColor('#27231c'))
            painter.drawRoundedRect(badge, 7, 7)
            painter.setPen(QColor('#ffe2a8'))
            font = painter.font()
            font.setPixelSize(A['buttonFontPx'])
            painter.setFont(font)
            painter.drawText(badge.adjusted(9, 3, -9, -3), Qt.AlignVCenter | Qt.AlignLeft,
                             painter.fontMetrics().elidedText(warning, Qt.ElideRight,
                                                              max(0, int(badge.width()-18))))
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
        if self._drag and self._generic_target:
            x,y,w,h = self._generic_target['bounds']
            origin = self.geometry().topLeft()
            rect = QRectF(x-origin.x(),y-origin.y(),w,h)
            reactions = self._element_reactions(self._generic_target)
            color = QColor(A['accent'] if reactions else A['provisional'])
            if self.feedback.state() == QVariantAnimation.Running and self._feedback_kind == 'catch':
                progress = min(1.0, self.feedback.currentTime()/max(1,self.feedback.duration()))
                pulse = self._ease_out.valueForProgress(min(1,progress/.4)) if progress <= .4 else 1-self._ease_out.valueForProgress(min(1,(progress-.4)/.6))
                spread = 3 + 7*pulse
                halo = QColor(color)
                halo.setAlpha(round(76*pulse))
                self._paint_border(painter, rect.adjusted(-spread,-spread,spread,spread), halo)
            self._paint_border(painter, rect.adjusted(-3,-3,3,3), color)
            label = ' · '.join(part for part in (self._generic_target['role'], self._generic_target['name']) if part)
            font = painter.font()
            font.setPixelSize(A['buttonFontPx'])
            painter.setFont(font)
            hint = (reactions[0].reaction_label if reactions else
                    'Release for options · selection stays pinned')
            width = min(340, max(painter.fontMetrics().horizontalAdvance(label),
                                  painter.fontMetrics().horizontalAdvance(hint))+18)
            badge = QRectF(max(4,min(self.width()-width-4,rect.left())),
                           max(4,rect.top()-A['buttonFontPx']*3.5),width,A['buttonFontPx']*3.5)
            painter.setPen(QPen(QColor(A['toolbarBorder']),1))
            painter.setBrush(QColor(A['toolbarBackground']))
            painter.drawRoundedRect(badge,6,6)
            painter.setPen(QColor(A['text']))
            painter.drawText(badge.adjusted(8,2,-8,-A['buttonFontPx']),Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(label,Qt.ElideRight,max(0,int(width-16))))
            muted = QColor(A['text'])
            muted.setAlpha(190)
            painter.setPen(muted)
            painter.drawText(badge.adjusted(8,A['buttonFontPx'], -8,-1),Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(hint,Qt.ElideRight,max(0,int(width-16))))

    def image_rect(self):
        # Desktop positions stay 1:1 even when KWin reserves taskbar space.
        return QRectF(0, 0, self.image.width(), self.image.height())

    def _cancel(self):
        self._press = None
        self._generic_target = None
        self._generic_key = None
        if hasattr(self.source,'cancel_element_probe'):
            self.source.cancel_element_probe()
        super()._cancel()
        if hasattr(self, 'handles'):
            self.show_handle = not any(t['id'] in self.selected_ids for t in self.targets)
            self.update_mask()

    def place_handle(self, point):
        self.handle_position = QPointF(max(4,min(self.width()-50,point.x())),
                                      max(4,min(self.height()-50,point.y())))
        self.show_handle = True
        if not self._drag:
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
        visible = text
        if self._coverage_warning:
            visible += ' Capture coverage warning: ' + self._coverage_warning
        if self._spool_warning:
            visible += ' Observation queue warning: ' + self._spool_warning
        self.setAccessibleDescription(visible)
        if hasattr(self, 'handles'):
            self.update_mask()
            self.update()

    def _visible_warning(self):
        state = getattr(self, '_spool_warning_state', '')
        if state == 'journal':
            count = getattr(self, '_spool_pending_count', 0)
            if count:
                return f'{count} observations queued · journal unavailable'
            return 'Journal unavailable · capture paused'
        if state == 'full':
            return 'Observation queue full · latest snapshot was not queued'
        if state == 'unavailable':
            return 'Observation queue unavailable · capture paused'
        if getattr(self, '_coverage_warning', ''):
            return 'Capture coverage needs recovery · some intervals may be incomplete'
        return ''

    def _pending_count(self):
        try:
            return len(self._spool) if self._spool is not None else None
        except Exception:
            return None

    def warning_rect(self):
        width, height = 330, 38
        handle = self.handle_rect()
        x = max(4, min(self.width()-width-4, round(handle.left())))
        y = round(handle.bottom()+9)
        if y+height > self.height()-4:
            y = max(4, round(handle.top()-height-9))
        return QRectF(x, y, min(width, max(1, self.width()-8)), height)

    def source_failed(self, message):
        self.record_capture_status(message, '', False, 0)
        if not self._drag:
            self.set_source(self._blank, [])
            self.show_handle = True
            self.update_mask()
        self.status(message)

    def record_capture_status(self, status, scope, complete, visible_rows):
        if self._coverage_warning:
            if not self._retry_capture_coverage():
                return
        if not self._capture_session_id:
            return
        try:
            recorded = self.journal.record_capture_status(self._capture_session_id,
                status=status[:240], scope=scope, complete=bool(complete),
                visible_rows=visible_rows)
            if recorded is False:
                self._capture_session_id = ''
                raise RuntimeError('coverage session is no longer active')
            self.history.refresh_capture_status()
        except Exception:
            self._set_coverage_warning(
                'A coverage checkpoint could not be saved; this interval may be incomplete.')

    def _set_coverage_warning(self, message):
        self._coverage_warning = message
        self.status(self._status)
        if self.tray is not None:
            self.tray.setToolTip('Spellcursor · Backup is active, but capture coverage needs recovery.')
        if self.running:
            self._coverage_retry.start(15000)

    def _retry_capture_coverage(self):
        if not self.running:
            return False
        had_gap = bool(self._coverage_warning)
        try:
            if not self._capture_session_id:
                self._capture_session_id = self.journal.start_capture_session(
                    self.provider_source)
            if had_gap:
                recorded = self.journal.record_capture_status(self._capture_session_id,
                    status='Coverage tracking resumed; the earlier interval may be incomplete.',
                    scope='', complete=False, visible_rows=0)
                if recorded is False:
                    self._capture_session_id = ''
                    raise RuntimeError('coverage session is no longer active')
                self.history.refresh_capture_status()
        except Exception:
            self._set_coverage_warning(
                'Coverage history is temporarily unavailable; the unrecorded interval may be incomplete.')
            return False
        self._coverage_retry.stop()
        self._coverage_warning = ''
        if self.tray is not None:
            self.tray.setToolTip(f'Spellcursor · {self.provider_name} accessibility backup is active. Right-click to pause.')
        self.status(self._status)
        return True

    def finish_capture_session(self, status):
        if not self._capture_session_id:
            return
        try:
            self.journal.end_capture_session(self._capture_session_id, status)
            self.history.refresh_capture_status()
        except Exception:
            self._set_coverage_warning(
                'The capture session could not be closed in history; its final interval may be incomplete.')
        finally:
            self._capture_session_id = ''

    def start_capture(self):
        if self.provider is None:
            self.status('Choose a message source in Settings before recording.')
            return False
        if self.running:
            return
        if not self._ensure_spool():
            self.status('Capture did not start. ' + self._spool_warning)
            return
        if not self.flush_pending():
            return
        self.running = True
        self._retry_capture_coverage()
        self._ignore_snapshots_until_started = False
        if self._owns_journal:
            QSettings().setValue('captureEnabled', True)
        if self.tray is not None:
            self.tray.setToolTip(f'Spellcursor · {self.provider_name} accessibility backup is active. Right-click to pause.')
        self.source.start()
        self.status(f'Observing {self.provider_name} and backing up exposed messages locally.')

    def pause_capture(self):
        if self._ignore_snapshots_until_started and not self.running:
            return
        self._ignore_snapshots_until_started = True
        self.running = False
        if self._owns_journal:
            QSettings().setValue('captureEnabled', False)
        if self.tray is not None:
            self.tray.setToolTip(f'Spellcursor · {self.provider_name} accessibility backup is paused. Right-click to resume.')
        self.source.stop()
        self.finish_capture_session('Paused by user')
        self.selecting = False
        self.set_source(self._blank, [])
        self.show_handle = True
        self.update_mask()
        paused = 'Capture paused. Stored history and selection remain available.'
        if self._coverage_warning:
            paused += ' Some capture coverage could not be recorded.'
        self.status(paused)

    def accept_snapshot(self, snapshot):
        if self._ignore_snapshots_until_started:
            return
        scope = snapshot.get('scope', '')
        if not scope:
            self.record_capture_status(snapshot.get('status', 'Accessibility status unavailable'),
                                       scope, bool(snapshot.get('complete')),
                                       len(snapshot.get('messages', ())))
            self._message_source_active = False
            if not self._drag:
                self.set_source(self._blank, [])
                self.show_handle = True
                self.update_mask()
            retained = len(self.selected_ids)
            suffix = (f' · {retained} selected messages retained in local history'
                      if retained else '')
            self.status(snapshot.get('status', 'No message conversation is exposed.') + suffix)
            return
        self._message_source_active = True
        observations = snapshot_observations(snapshot, source=self.provider_source,
                                             identity=self.provider_identity)
        # The whole visible batch reaches the private durable spool before any
        # journal checkpoint or observation write is attempted.
        try:
            self._ensure_spool(raise_error=True)
            self._spool.enqueue_many(observations)
            self._spool_warning = ''
            self._spool_warning_state = ''
        except SpoolFull:
            self._message_source_active = False
            self._spool_warning_state = 'full'
            self._spool_warning = ('The durable observation queue is full; the latest visible '
                                   'snapshot was not queued and capture has paused.')
            self.pause_capture()
            self.status(self._spool_warning)
            return
        except Exception:
            self._message_source_active = False
            self._spool_warning_state = 'unavailable'
            self._spool_warning = ('The durable observation queue could not save the latest '
                                   'visible snapshot; capture has paused.')
            self.pause_capture()
            self.status(self._spool_warning)
            return
        self.record_capture_status(snapshot.get('status', 'Accessibility status unavailable'),
                                   scope, bool(snapshot.get('complete')),
                                   len(snapshot.get('messages', ())))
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
        visible_selected, retained_selected = self.selection_visibility
        selection_state = (f'{visible_selected} selected here'
                           + (f' · {retained_selected} selected offscreen and retained'
                              if retained_selected else ''))
        self.status(f'{len(targets)} visible messages · {selection_state} · saved locally. '
                    + ('' if snapshot.get('complete') else 'Partial accessibility read.'))

    def _drag_index(self, point):
        if self._generic_target:
            x,y,w,h = self._generic_target['bounds']
            origin = self.geometry().topLeft()
            if QRectF(x-origin.x(),y-origin.y(),w,h).contains(point):
                return -1
        if not self._message_source_active:
            return -1
        return super()._drag_index(point)

    def _describe(self):
        super()._describe()
        if getattr(self, '_drag', None) and getattr(self, '_generic_target', None):
            reactions = self._element_reactions(self._generic_target)
            hint = reactions[0].reaction_label if reactions else 'Release for options'
            self.setAccessibleDescription(
                self.accessibleDescription() + f' {hint}; selected messages stay pinned. '
                'Role match only; app identity unavailable.')

    def accept_element(self, target):
        if not self._drag or not self._drag['moved']:
            return
        point = QCursor.pos()
        target = validated_target(target)
        target = target if target and QRectF(*target['bounds']).contains(QPointF(point)) else None
        if target and 'point' in target and target['point'] != (point.x(), point.y()):
            target = None
        key = tuple(target.get(field, '') for field in ('role', 'name', 'description')) + tuple(target['bounds']) if target else None
        changed = key != self._generic_key
        self._generic_key = key
        self._generic_target = target
        if self._generic_target:
            if changed:
                self._start_feedback('catch')
                label = ' · '.join(part for part in (target['role'], target['name']) if part)
                reactions = self._element_reactions(target)
                hint = reactions[0].reaction_label if reactions else 'Release for options'
                self.status(f'Recognized {label}. {hint}; selected messages stay pinned. App identity unavailable.')
            self._restore_drag_baseline()
            local = self.mapFromGlobal(point)
            self._free_center = QPointF(local)
            self._morph(QRectF(local.x()-A['circleSize']/2,local.y()-A['circleSize']/2,
                               A['circleSize'],A['circleSize']),wrapped=False)
        self.update_mask()
        self.update()
        self._describe()

    def _restore_drag_baseline(self):
        """Keep a cross-app probe provisional; preserve the committed message intent."""
        if not self._drag:
            return
        self._focus = self._drag['focus']
        self._anchor = self._drag['anchor']
        self._keyboard_focus = self._drag['keyboard_focus']
        self.set_selected(self._drag['before'])

    def _point_is_over_message(self, point):
        if not self._message_source_active:
            return False
        return any(self.screen_rect(target['bounds']).adjusted(
            -A['acquirePx'], -A['acquirePx'], A['acquirePx'], A['acquirePx']).contains(point)
            for target in self.targets)

    def _element_reactions(self, target):
        settings = QSettings()
        return matching_reactions(
            self.extension_catalog, target,
            hidden=settings.value('hiddenActions', [], type=list),
            order=settings.value('actionOrder', [], type=list))

    def show_element_actions(self, target, point):
        target = validated_target(target)
        if target is None:
            return
        menu = QMenu(self)
        menu.setTitle(target['name'] or target['role'] or 'Recognized element')
        for label, value in (('Copy accessible name',target['name']),
                             ('Copy role',target['role']),
                             ('Copy description',target['description'])):
            action = menu.addAction(label)
            action.setEnabled(bool(value))
            action.triggered.connect(lambda _checked=False, text=value: QApplication.clipboard().setText(text))
        reactions = self._element_reactions(target)
        if reactions:
            menu.addSeparator()
            for reaction in reactions:
                action = menu.addAction(f'{reaction.title} · {reaction.extension_id}')
                action.setToolTip(reaction.description + ' Role match only; app identity unavailable.')
                action.triggered.connect(
                    lambda _checked=False, item=reaction: self._run_extension_action(item))
        try:
            menu.exec(point)
        finally:
            menu.deleteLater()

    def flush_pending(self):
        if not self._ensure_spool():
            return False
        try:
            flush_observations(self._spool, self.journal)
        except QueueReadError:
            self._spool_warning_state = 'unavailable'
            self._spool_warning = 'The pending observation queue could not be read; capture is paused.'
            self.pause_capture()
            self.status(self._spool_warning)
            return False
        except JournalWriteError as error:
            self.pause_capture()
            count = self._pending_count()
            self._spool_pending_count = count or 0
            self._spool_warning_state = 'journal' if count is not None else 'unavailable'
            self._spool_warning = (
                f'{count} observation(s) remain durably queued locally; the journal write '
                'failed. Capture is paused.' if count is not None else
                'The journal write failed and the pending queue could not be verified.')
            self.status(self._spool_warning + ' Start capture to retry: ' + str(error))
            QToolTip.showText(self.mapToGlobal(self.handle_rect().center().toPoint()),
                              self.accessibleDescription(), self)
            return False
        except QueueAcknowledgeError:
            self._spool_warning_state = 'unavailable'
            self._spool_pending_count = 0
            self._spool_warning = ('The journal accepted an observation but the queue could '
                                   'not acknowledge it; a retry may replay this identical row.')
            self.pause_capture()
            self.status(self._spool_warning)
            return False
        self._spool_warning = ''
        self._spool_warning_state = ''
        self._spool_pending_count = 0
        return True

    def _ensure_spool(self, *, raise_error=False):
        if self._spool is None:
            try:
                self._spool = ObservationSpool(self._spool_path)
                self._pending_observations = self._spool
                self._spool_warning = ''
                self._spool_warning_state = ''
                self._spool_pending_count = 0
            except Exception as error:
                self._spool_warning = ('The durable observation queue is unavailable; '
                                       'capture cannot safely continue until it is repaired.')
                self._spool_warning_state = 'unavailable'
                self._spool_pending_count = 0
                if raise_error:
                    raise SpoolError('durable observation queue is unavailable') from error
                return False
        return True

    def recover_pending(self):
        """Replay observations left queued by an earlier process lifetime."""
        if not self._ensure_spool():
            self.status(self._status)
            return False
        if not self.flush_pending():
            return False
        self._spool_warning = ''
        self._spool_pending_count = 0
        return True

    def remember_selection(self, *_):
        # Provisional hover states are visual only; persist the selection on drop.
        if self._drag:
            self.show_handle = not any(target['id'] in self._drag['before'] for target in self.targets)
            self.update_mask()
            return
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
        try:
            records = self.selected_records()
            if not records:
                self.status('Select messages before copying.')
                return
            text = export_records(records, 'txt')
            QApplication.clipboard().setText(text)
            self.status(f'{len(records)} selected messages copied.')
        except Exception as error:
            self.status(f'Could not copy selection: {error}')

    def save_selection(self, format):
        if self._export_in_progress or self._export_destroyed:
            return
        self._export_in_progress = True
        scope, close_revision = self.scope, self._export_close_revision
        try:
            records = self.selected_records()
            if not records:
                self.status('Select messages before exporting.')
                return
            if format in ('json-notes', 'json-notes-crop'):
                data = self.journal.export_selection(records, include_annotations=True,
                    include_capture_evidence=format == 'json-notes-crop')
                file_format = 'json'
                title = ('Export selected messages with private notes'
                         if format == 'json-notes' else
                         'Export selected messages with private notes and OCR crop')
            else:
                data = export_records(records, format)
                file_format = format
                title = 'Export selected messages'
            path, _ = QFileDialog.getSaveFileName(self, title,
                                                 'spellcursor-selection.'+file_format,
                                                 file_format.upper()+' (*.'+file_format+')')
            if self._export_destroyed or close_revision != self._export_close_revision:
                return
            if path:
                # The native picker runs a nested event loop. Capture, notes,
                # selection and history deletion can change while it is open.
                # Never silently write the old private payload after that change.
                current = self.selected_records() if self.scope == scope else None
                if current != records:
                    self.status('Selection changed. Review the messages and export again.')
                    return
                if format in ('json-notes', 'json-notes-crop'):
                    current_data = self.journal.export_selection(current, include_annotations=True,
                        include_capture_evidence=format == 'json-notes-crop')
                    if current_data != data:
                        self.status('Notes, message history or capture evidence changed. Review and export again.')
                        return
                save_text(path, data, protected_path=self.journal.path)
                self.status(f'{len(records)} selected messages exported.')
        except Exception as error:
            if not self._export_destroyed and close_revision == self._export_close_revision:
                self.status(f'Could not export selection: {error}')
        finally:
            self._export_in_progress = False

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

    def erase_local_history(self):
        answer = QMessageBox.question(
            self.history, 'Erase all local Spellcursor history?',
            'This permanently removes captured messages and revisions, notes, analysis, tags, '
            'selections, capture records, and saved screenshot crops from this device. '
            'Capture will pause. Export or back up anything you want to keep first.',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return False

        self._ignore_snapshots_until_started = True
        if self._owns_journal:
            QSettings().setValue('captureEnabled', False)
        if self.running:
            self.pause_capture()
        else:
            self.source.stop()
        try:
            if not self._ensure_spool():
                raise SpoolError('durable observation queue is unavailable')
            self._spool.erase_history_atomically(self.journal)
        except Exception as error:
            self.history.refresh()
            self.history.refresh_capture_status()
            self.notes_window.refresh()
            self.status(f'Could not erase local history; stored data was left intact: {error}')
            return False

        if self.note_editor is not None:
            self.note_editor.hide()
            self.note_editor.deleteLater()
            self.note_editor = None
        self._loading = True
        try:
            self.scope = ''
            self._message_source_active = False
            self._saved_selection = ()
            self._anchor = None
            self._focus = -1
            self._keyboard_focus = False
            self.set_source(self._blank, [], reset=True)
            self.selecting = False
            self.show_handle = True
        finally:
            self._loading = False
        self.update_mask()
        self.history.refresh()
        self.history.refresh_capture_status()
        self.notes_window.refresh()
        self.status('Local Spellcursor history erased. Capture is paused; start it when you are ready.')
        return True

    def show_accessibility(self):
        """Bundled declarative action opens UI only, never captures automatically."""
        if self.accessibility_window is None:
            from .frozen_overlay import FloatingPortalSpellcursor
            window = self.accessibility_window = FloatingPortalSpellcursor(backend='choose')
            window.closed.connect(lambda: setattr(self, 'accessibility_window', None))
            window.closed.connect(window.deleteLater)
        self.accessibility_window.show()
        self.accessibility_window.raise_()

    def show_snapshot(self):
        if self.snapshot_window is None:
            from .app import SpellcursorController
            self.snapshot_window = SpellcursorController(standalone=False, journal=self.journal)
        self.snapshot_window.show()
        self.snapshot_window.capture_screen()

    def _action_callbacks(self):
        return {
            'spellcursor.capture.toggle': lambda: self.pause_capture() if self.running else self.start_capture(),
            'spellcursor.selection.mode': self.begin_selection,
            'spellcursor.pass_through': self.end_selection,
            'spellcursor.copy_selected': self.copy_selection,
            'spellcursor.export_selected': lambda: self.save_selection('json'),
            'spellcursor.message.notes': self.show_message_notes,
            'spellcursor.notes.tags': self.show_notes,
            'spellcursor.history.open': self.show_history,
            'spellcursor.snapshot.capture': self.show_snapshot,
            'spellcursor.accessibility.open': self.show_accessibility,
            'spellcursor.reduce_motion.toggle': lambda: setattr(self, 'reduced_motion', not self.reduced_motion),
            'spellcursor.quit': self.close,
        }

    def _install_action_shortcuts(self):
        settings = QSettings()
        try:
            configured = json.loads(settings.value('actionShortcuts', '{}'))
        except (TypeError, ValueError):
            configured = {}
        if not isinstance(configured, dict):
            configured = {}
        self._shortcut_bindings = {}
        for action in self.extension_catalog.actions:
            sequence = configured.get(action.id, action.default_shortcut or '')
            if isinstance(sequence, str) and sequence.strip():
                self._shortcut_bindings[action.id] = sequence.strip()
        owners = {}
        for action_id, sequence in self._shortcut_bindings.items():
            owners.setdefault(QKeySequence(sequence).toString(QKeySequence.PortableText), []).append(action_id)
        duplicate_sequences = {sequence for sequence, ids in owners.items() if len(ids) > 1}
        self._shortcut_conflicts = [
            f"{sequence}: " + ', '.join(owners[sequence]) for sequence in sorted(duplicate_sequences)
        ]
        self._shortcut_conflicts.extend(
            f"{sequence}: reserved for Spellcursor selection/navigation"
            for action_id, sequence in self._shortcut_bindings.items()
            if ActionSettingsDialog.RESERVED_SHORTCUTS.get(
                QKeySequence(sequence).toString(QKeySequence.PortableText), 'missing')
                not in ('missing', action_command(self._action_specs[action_id]))
        )
        for shortcut in self._action_shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._action_shortcuts.clear()
        callbacks = self._action_callbacks()
        for action_id, sequence in self._shortcut_bindings.items():
            normalized = QKeySequence(sequence).toString(QKeySequence.PortableText)
            if normalized in duplicate_sequences or any(
                    conflict.startswith(normalized + ':') for conflict in self._shortcut_conflicts):
                continue
            if action_id in callbacks:
                callback = callbacks[action_id]
            else:
                extension_action = self._action_specs.get(action_id)
                if extension_action is None or not hasattr(extension_action, 'workflow'):
                    continue
                callback = lambda item=extension_action: self._run_extension_action(item)
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(callback)
            self._action_shortcuts.append(shortcut)

    def _run_extension_action(self, action):
        """Run a validated sequence of Spellcursor-owned actions after explicit invocation."""
        if self._action_specs.get(action.id) != action:
            self.status('That extension command is no longer available for this message source.')
            return
        if len(action.workflow) > 1:
            answer = QMessageBox.question(
                self, action.title, f"Run this sequence of {len(action.workflow)} Spellcursor actions?",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if answer != QMessageBox.Yes:
                return
        callbacks = self._action_callbacks()
        for command in action.workflow:
            callback = callbacks.get(command)
            if callback is None:
                self.status(f'Action {action.title} contains an unavailable Spellcursor command.')
                return
            callback()

    def action_preferences(self):
        settings = QSettings()
        order = settings.value('actionOrder', [], type=list)
        hidden = settings.value('hiddenActions', [], type=list)
        edited_ids = set(self._action_specs)
        dialog = ActionSettingsDialog(
            self.extension_catalog.actions, order=order, hidden=hidden,
            shortcuts=self._shortcut_bindings,
            diagnostics=self.extension_catalog.diagnostics,
            shortcut_conflicts=self._shortcut_conflicts, parent=self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        values = dialog.values()
        if not values:
            return
        # Only replace the commands shown in this provider's dialog. Keep other
        # providers' positions, visibility and bindings across source switches.
        remaining = iter(values['order'])
        merged_order = [next(remaining, None) if ident in edited_ids else ident for ident in order]
        merged_order.extend(remaining)
        merged_order = list(dict.fromkeys(ident for ident in merged_order if ident is not None))
        merged_hidden = [ident for ident in hidden if ident not in edited_ids]
        merged_hidden.extend(values['hidden'])
        try:
            merged_shortcuts = json.loads(settings.value('actionShortcuts', '{}'))
        except (TypeError, ValueError):
            merged_shortcuts = {}
        if not isinstance(merged_shortcuts, dict):
            merged_shortcuts = {}
        merged_shortcuts = {ident: value for ident, value in merged_shortcuts.items()
                            if ident not in edited_ids}
        merged_shortcuts.update(values['shortcuts'])
        settings.setValue('actionOrder', merged_order)
        settings.setValue('hiddenActions', list(dict.fromkeys(merged_hidden)))
        settings.setValue('actionShortcuts', json.dumps(merged_shortcuts, sort_keys=True))
        self._install_action_shortcuts()
        if self.tray is not None:
            self.tray.setContextMenu(self.build_menu())
        self.status('Action layout and Spellcursor shortcuts saved.')

    def input_permission_check(self):
        from .input_permission import InputPermissionDialog
        dialog = getattr(self, '_input_permission_dialog', None)
        if dialog is None:
            dialog = InputPermissionDialog(self)
            self._input_permission_dialog = dialog
            dialog.destroyed.connect(lambda: setattr(self, '_input_permission_dialog', None))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def input_readiness(self):
        from .input_status import InputStatusDialog
        dialog = getattr(self, '_input_status_dialog', None)
        if dialog is None:
            dialog = InputStatusDialog(self)
            self._input_status_dialog = dialog
            dialog.destroyed.connect(lambda: setattr(self, '_input_status_dialog', None))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def build_menu(self):
        from .desktop_menu import build_menu
        return build_menu(self)

    def menu(self, point):
        menu = self.build_menu()
        menu.exec(point)
        menu.deleteLater()

    def begin_selection(self):
        self.selecting = True
        self.update_mask()
        # Tray/menu activation only arms the pointer mask. Avoid moving focus
        # away from the current app until the user actually interacts with Spellcursor.
        # A pointer press continues through WrapCanvas.mousePressEvent, which
        # assigns Spellcursor focus for in-mode keyboard navigation and shortcuts.
        self.status(f'Selection mode · Ctrl toggles, Shift extends. Escape returns clicks to {self.provider_name}.')

    def end_selection(self):
        self.selecting = False
        self.clearFocus()
        self.update_mask()

    def contextMenuEvent(self, event):
        self.menu(event.globalPos())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if hasattr(self.source, 'cancel_element_probe'):
                self.source.cancel_element_probe()
            self._press = event.position()
            self.begin_selection()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self._drag:
            event.ignore()
            return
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
        target = self._generic_target if self._drag and self._drag_index(event.position()) < 0 else None
        release_point = event.globalPosition().toPoint()
        if target and not QRectF(*target['bounds']).contains(event.globalPosition()):
            target = None
        if target and 'point' in target and target['point'] != (
                release_point.x(), release_point.y()):
            target = None
        super().mouseReleaseEvent(event)
        if hasattr(self.source,'cancel_element_probe'):
            self.source.cancel_element_probe()
        if stationary and free and not on_selection:
            self.set_selected([])
        if self._press is not None and free and not stationary:
            self.place_handle(event.position()-QPointF(23,23))
            if self._owns_journal:
                QSettings().setValue('handlePosition', self.handle_position)
        self._generic_target = None
        self._generic_key = None
        if target and not stationary:
            self.show_element_actions(target,event.globalPosition().toPoint())
        self.update_mask()
        self.update()
        self._press = None
        self._describe()

    def mouseMoveEvent(self, event):
        if self._drag and hasattr(self.source,'request_element'):
            self.source.request_element(event.globalPosition().toPoint())
            if self._generic_target:
                x,y,w,h = self._generic_target['bounds']
                point = event.globalPosition().toPoint()
                observed_point = self._generic_target.get('point')
                if (not QRectF(x,y,w,h).contains(event.globalPosition())
                        or (observed_point is not None
                            and observed_point != (point.x(), point.y()))):
                    self._generic_target = None
                    self._generic_key = None
        # A message hover is only a preview until release. As soon as the
        # pointer leaves the exposed rows, put back the exact saved selection
        # and let the point probe continue over the other application.
        if self._drag and self._drag['moved'] and not self._point_is_over_message(event.position()):
            self._restore_drag_baseline()
        super().mouseMoveEvent(event)
        if self._drag:
            self.show_handle = self._hover < 0
            # A free drag can move without starting another morph animation.
            # Keep the native window shape aligned with every pointer move.
            self.update_mask()
            self.update()
            self._describe()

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
        delta = event.pixelDelta().y() or event.angleDelta().y()
        if delta and hasattr(self.source, 'request_scroll'):
            self.source.request_scroll('down' if delta < 0 else 'up')
            event.accept()
        else:
            event.ignore()

    def closeEvent(self, event):
        # Even a deferred close invalidates an outstanding export request.
        self._export_close_revision += 1
        input_dialog = getattr(self, '_input_permission_dialog', None)
        if input_dialog is not None:
            busy = input_dialog.busy()
            input_dialog.close()
            if busy:
                event.ignore()
                return
        if self.accessibility_window is not None:
            self.accessibility_window.close()
        if self.snapshot_window is not None and not self.snapshot_window.close():
            event.ignore()
            return
        if self.note_editor is not None and self.note_editor.isVisible() and not self.note_editor.close():
            event.ignore();return
        if not self.notes_window.close():
            event.ignore();return
        queued = self._pending_count()
        if queued and not self.flush_pending():
            if self._spool is not None and self._spool_warning_state == 'journal' and self._pending_count() is not None:
                QMessageBox.warning(None, 'Backup recovery pending',
                    f'{self._pending_count()} observation(s) remain in the private local recovery queue. '
                    'Spellcursor will retry them the next time it starts.')
            else:
                QMessageBox.warning(None, 'Backup queue unavailable',
                    'Spellcursor could not verify the pending recovery queue. The latest visible snapshot '
                    'may not have been retained.')
        self._startup_timer.stop()
        self._cancel()
        self.animation.stop()
        self.feedback.stop()
        self._toolbar_delay.stop()
        self._toolbar_fade.stop()
        self.shade.animation.stop()
        self.source.stop()
        if self.running:
            self.running = False
            self.finish_capture_session('Spellcursor closed; automatic resume enabled')
        if self.tray is not None:
            self.tray.hide()
        self._disconnect_source()
        self.history.close()
        self.shade.close()
        if self._owns_journal:
            self.journal.close()
            QApplication.instance().quit()
        if self._spool is not None:
            self._spool.close()
        event.accept()
