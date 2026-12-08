"""Floating Spellcursor on an explicitly requested, frozen portal image.

No continuous capture, global-to-desktop pixel inference, or startup capture.
The review window owns the frozen pixels; overlay gestures select those pixels.
"""
import math
import sys
from pathlib import Path
from qtpy.QtCore import Qt, QPoint, QRect, QRectF, QTimer, Signal
from qtpy.QtGui import QImage, QImageReader, QPainter, QColor
from qtpy.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollBar, QComboBox, QFileDialog, QInputDialog, QSizePolicy
from spellcursor.model import PixelRect
from spellcursor.capture.screen_capture import (CaptureCapability, CaptureSession, PortalScreenshotOperation,
                                      QtScreenSnapshotOperation, X11ScreenshotOperation,
                                      qt_screen_capability, x11_capability)
from spellcursor.ui.selected_text_action import SelectedTextAction
from spellcursor.ui.floating_overlay import FloatingSpellcursor, DragHandle, STYLE


class FrozenImageTarget(QWidget):
    closing = Signal()
    mapping_changed = Signal()
    view_mode_changed = Signal()

    def __init__(self, image):
        super().__init__()
        if image.isNull():
            raise ValueError("The screenshot image is empty")
        self.image = image.copy()
        self.image.setDevicePixelRatio(1)
        self.setWindowTitle("Spellcursor · FROZEN screenshot · drag Spellcursor over this image")
        self.setAccessibleName("Frozen screenshot review, not the live desktop")
        self.resize(960, 680)
        self.setMinimumSize(200, 160)
        self.horizontal = QScrollBar(Qt.Horizontal, self)
        self.vertical = QScrollBar(Qt.Vertical, self)
        self.horizontal.setAccessibleName("Pan frozen image horizontally")
        self.vertical.setAccessibleName("Pan frozen image vertically")
        self.horizontal.valueChanged.connect(self.mapping_updated)
        self.vertical.valueChanged.connect(self.mapping_updated)
        self.fullscreen_button = QPushButton('Full-screen overlay', self)
        self.fullscreen_button.setAccessibleName('Show frozen screenshot as a full-screen overlay')
        self.fullscreen_button.setStyleSheet('background:#17222f;color:white;padding:5px;border:1px solid #91e9ff;')
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)
        self.update_scrollbars()

    def viewport_rect(self):
        if self.isFullScreen():
            return QRectF(self.rect())
        return QRectF(self.rect()).adjusted(12, 42, -28, -28)

    def image_scale(self):
        available = self.viewport_rect()
        if self.image.isNull() or available.isEmpty():
            return 0
        if self.isFullScreen():
            return min(available.width() / self.image.width(), available.height() / self.image.height())
        # Extremely tall/wide images must still admit a usable Spellcursor region.
        # Excess content is explicitly pannable, not distorted or discarded.
        return max(min(available.width() / self.image.width(), available.height() / self.image.height()),
                   200 / self.image.width(), 100 / self.image.height())

    def image_rect(self):
        available = self.viewport_rect()
        if self.image.isNull() or available.isEmpty():
            return QRectF()
        scale = self.image_scale()
        width, height = self.image.width() * scale, self.image.height() * scale
        return QRectF(available.x() + max(0, (available.width() - width) / 2) - self.horizontal.value(),
                      available.y() + max(0, (available.height() - height) / 2) - self.vertical.value(), width, height)

    def update_scrollbars(self):
        if not hasattr(self, "horizontal"):
            return
        self.fullscreen_button.setGeometry(max(0, self.width() - 190), 6, 180, 30)
        rect = self.viewport_rect()
        self.horizontal.setGeometry(12, self.height() - 23, max(1, self.width() - 40), 16)
        self.vertical.setGeometry(self.width() - 23, 42, 16, max(1, self.height() - 70))
        scale = self.image_scale()
        for bar, excess, page in ((self.horizontal, self.image.width() * scale - rect.width(), rect.width()),
                                  (self.vertical, self.image.height() * scale - rect.height(), rect.height())):
            bar.setPageStep(max(1, int(page)))
            bar.setRange(0, max(0, math.ceil(excess)))
            bar.setVisible(excess > 0)
        self.mapping_updated()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen_button.setText('Full-screen overlay')
        else:
            self.showFullScreen()
            self.fullscreen_button.setText('Exit full screen (Esc)')
        self.update_scrollbars()
        # Native fullscreen geometry can settle after the state transition.
        QTimer.singleShot(0, self.view_mode_changed.emit)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self.toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def mapping_updated(self, *_):
        self.mapping_changed.emit()
        self.update()

    def resizeEvent(self, event):
        self.update_scrollbars()
        super().resizeEvent(event)
        # Some Qt platforms deliver native fullscreen sizing after a zero-delay
        # callback. Re-place against the final viewport, not the previous size.
        self.view_mode_changed.emit()

    def moveEvent(self, event):
        super().moveEvent(event)
        # The window manager can place a newly shown target after its resize.
        self.view_mode_changed.emit()

    def source_bounds(self, local_region):
        """Map a fully contained review-window rectangle to original pixels."""
        rect = self.image_rect()
        selection = QRectF(local_region)
        if (rect.isEmpty() or selection.isEmpty() or not rect.contains(selection)
                or not self.viewport_rect().contains(selection)):
            return None
        sx, sy = self.image.width() / rect.width(), self.image.height() / rect.height()
        left = max(0, math.floor((selection.x() - rect.x()) * sx))
        top = max(0, math.floor((selection.y() - rect.y()) * sy))
        right = min(self.image.width(), math.ceil((selection.x() + selection.width() - rect.x()) * sx))
        bottom = min(self.image.height(), math.ceil((selection.y() + selection.height() - rect.y()) * sy))
        return PixelRect(left, top, right - left, bottom - top)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#10151c"))
        painter.save()
        painter.setClipRect(self.viewport_rect())
        if not self.image.isNull():
            painter.drawImage(self.image_rect(), self.image)
        painter.restore()
        if self.isFullScreen():
            painter.fillRect(QRect(8, 6, min(490, max(0, self.width() - 210)), 30), QColor('#17222f'))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QRect(12, 7, max(0, self.width() - 210), 28), Qt.AlignLeft | Qt.AlignVCenter,
                         "FROZEN screenshot · move the Spellcursor outline, then Read" if self.isFullScreen()
                         else "FROZEN screenshot · scrollbars pan · source pixels unchanged")

    def closeEvent(self, event):
        self.image = QImage()
        self.closing.emit()
        super().closeEvent(event)


class FrozenSpellcursor(FloatingSpellcursor):
    """Reviewed gestures over a frozen image, with native extension consent."""
    closing = Signal()

    def __init__(self, target, request_id, *, backend="portal"):
        super().__init__(target)
        self.capture_id = f"{backend}-frozen-{request_id}"
        self.setWindowTitle("Spellcursor · frozen screenshot selection")
        self.recognize_button.setText("Read frozen pixels")
        self.zoom_button.setAccessibleName("Magnify selected frozen source pixels")
        self.zoom_popup.setWindowTitle("Spellcursor · magnified frozen source pixels")
        self.popup.setWindowTitle("Spellcursor · selected frozen-image text")
        self.status.setText("FROZEN · drag inside or resize corners, then Read")
        self.setMinimumSize(150, 125)
        # Replace the old example action with the native background action.
        self.run_button.hide()
        self.result.hide()
        self.action = SelectedTextAction(self.popup)
        self.popup.layout().addWidget(self.action)
        self.popup.resize(430, 520)
        target.closing.connect(self.close)
        target.mapping_changed.connect(lambda: self.invalidate_capture("Image view changed · Read again"))
        target.view_mode_changed.connect(self.place_in_view)

    def place_in_view(self):
        if self._closed or self.target.image.isNull():
            return
        self.invalidate_capture('Frozen view changed · move the outline, then Read')
        rect = self.target.image_rect().intersected(self.target.viewport_rect())
        width = min(650, max(150, int(rect.width())))
        height = min(235, max(125, int(rect.height()) + 83))
        self.resize(width, height)
        # Keep the toolbar visible when the frozen image reaches the screen edge.
        x = max(0, math.ceil(rect.x()) - 7)
        y = max(0, math.ceil(rect.y()) - 48)
        self.setGeometry(QRect(self.target.mapToGlobal(QPoint(x, y)), self.size()))
        self.show()
        self.sync_scrim()
        self.raise_()

    def keyPressEvent(self, event):
        if (event.key() == Qt.Key_Escape and self.target.isFullScreen()
                and self._region_drag is None and not self.popup.isVisible()):
            self.target.toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def selection_changed(self):
        if not hasattr(self, "action"):
            return
        indices = sorted(self.rows.selectedIndexes(), key=lambda index: index.row())
        text = "\n".join(self.rows.item(index.row()).text() for index in indices)
        self.selection_hint.setText(f"{len(indices)} OCR rows selected")
        self.action.set_selection(text)

    def run_selected(self):
        if hasattr(self, "action"):
            self.action.run_selected()

    def invalidate_capture(self, message=None, *, restore=True):
        super().invalidate_capture(message, restore=restore)
        if hasattr(self, "action"):
            self.action.invalidate()
        # Inherited gestures can update status; always identify frozen content.
        if message and hasattr(self, "status"):
            self.status.setText("FROZEN · " + message)

    def capture_target(self):
        if self.busy or self._closed:
            return
        self.invalidate_capture(restore=False)
        try:
            snapshot = self.target_snapshot()
            bounds = self.target.source_bounds(snapshot[-1]) if snapshot is not None else None
            if bounds is None:
                self.status.setText("FROZEN · keep the outline entirely inside the displayed image")
                return
            image = self.target.image.copy(bounds.x, bounds.y, bounds.width, bounds.height)
            if image.isNull():
                raise ValueError("Frozen selection is empty")
        except (RuntimeError, ValueError, AttributeError):
            self.invalidate_capture("Frozen image unavailable")
            return
        # No hide/raise/delay or screen read: copy original frozen pixels only.
        self.capture_bounds = bounds
        self.last_capture = image
        self.zoom_button.setEnabled(True)
        self.status.setText("FROZEN · reading selected source pixels locally…")
        self.ocr.recognize(image, self.capture_id, bounds, self.model.generation)

    def recognized(self, generation, rows):
        super().recognized(generation, rows)
        if generation == self.model.generation:
            self.status.setText(f"FROZEN · {len(rows)} lines · Text to review")

    def closeEvent(self, event):
        if self._closed:
            event.accept()
            return
        if hasattr(self, "action"):
            self.action.invalidate()
        super().closeEvent(event)
        self.ocr.retire()
        self.closing.emit()


class _WrappedNoticeLabel(QLabel):
    """Reserve the full styled, wrapped text height at the actual width."""

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        if self.wordWrap() and self.width() > 0:
            size.setHeight(max(size.height(), self.heightForWidth(self.width())))
        return size

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()


class FloatingPortalSpellcursor(QWidget):
    """Compact control that owns both the portal request and frozen review."""
    closed = Signal()

    def __init__(self, operation_factory=None, *, backend="portal"):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Spellcursor · accessibility tools")
        self.setObjectName("frozenCaptureControl")
        # A custom top-level QWidget must paint its own background. Otherwise
        # light desktop palettes can leave the inherited white text unreadable.
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(STYLE + """
            QWidget#frozenCaptureControl {background:#17222f;border:1px solid #62798f;}
            QLabel#capturePrivacyWarning {background:#fff3dc;color:#57390a;
                border:1px solid #e8c483;border-radius:8px;padding:10px;}
            QLabel#captureStatus {background:#17222f;color:#f2f5fa;padding:4px;}
        """)
        self._closed = False
        self._retiring = False
        self.target = self.spellcursor = None
        self.live_window = None
        self._opening_image = False
        self._local_image_serial = 0
        self._native_screen = None
        if backend not in ('portal', 'x11', 'choose', 'live-x11', 'live-window-x11', 'native-screen', 'qt-screen'):
            raise ValueError('Choose an explicit supported capture mode')
        self.backend = backend
        factory = self.snapshot_operation
        self.session = CaptureSession(operation_factory or factory, self.capture_changed,
                                      CaptureCapability(backend, x11_capability().implemented, 'named-window-region' if backend == 'live-window-x11' else 'screen-region', 'Open a stopped viewer. Single-screen X11 at 100% scale; named-window mode also requires XComposite and python-xlib. Start requires separate confirmation.') if backend in ('live-x11', 'live-window-x11') else
                                      self.native_capability() if backend == 'native-screen' else
                                      qt_screen_capability() if backend == 'qt-screen' else
                                      x11_capability() if backend == 'x11' else
                                      CaptureCapability('choose', False, 'none', 'Choose a capture method. Opening Spellcursor does not capture.') if backend == 'choose' else None)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        handle = DragHandle("⠿ Spellcursor · accessibility")
        handle.setAccessibleName("Move screenshot control")
        bar.addWidget(handle)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        bar.addWidget(close)
        layout.addLayout(bar)
        warning = self.privacy_warning = _WrappedNoticeLabel("Screenshot may include the whole desktop and private content.\nDefault modes review a frozen image; opt-in live X11 modes require separate confirmation. Nothing captures on launch.")
        if backend == 'x11':
            warning.setText("X11: captures the FULL desktop, including all visible private content, without a system picker.\nOne frozen image only. Nothing captures until you click Capture full X11 desktop.")
        warning.setObjectName("capturePrivacyWarning")
        warning.setAccessibleName("Screenshot privacy warning")
        warning.setWordWrap(True)
        # Consent must not shrink to a single clipped line in a compact window.
        warning.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        layout.addWidget(warning)
        self.backend_choice = QComboBox()
        self.backend_choice.setAccessibleName("Accessibility mode and capture method")
        self.backend_choice.addItem("Choose capture method…", "choose")
        self.backend_choice.addItem("Desktop portal (system-managed screenshot)", "portal")
        self.backend_choice.addItem("Full X11 desktop (no system picker)", "x11")
        self.backend_choice.addItem("Live X11 region magnifier (confirmation required)", "live-x11")
        self.backend_choice.addItem("Live X11 named-window spellcursor (includes covered content)", "live-window-x11")
        self.backend_choice.addItem("Native screen snapshot (Qt6; temporary stream)", "native-screen")
        self.backend_choice.addItem("Desktop screen snapshot (Windows / macOS / X11)", "qt-screen")
        self.backend_choice.setCurrentIndex({'choose': 0, 'portal': 1, 'x11': 2, 'live-x11': 3, 'live-window-x11': 4, 'native-screen': 5, 'qt-screen': 6}[backend])
        layout.addWidget(self.backend_choice)
        self.capture_button = QPushButton("Capture full X11 desktop" if backend == 'x11' else "Request screenshot…")
        self.capture_button.clicked.connect(self.request_capture)
        self.capture_button.setEnabled(self.session.capability.implemented)
        layout.addWidget(self.capture_button)
        self.open_image_button = QPushButton('Open image… (no screen capture)')
        self.open_image_button.clicked.connect(self.open_image)
        layout.addWidget(self.open_image_button)
        self.cancel_button = QPushButton("Cancel screenshot request")
        self.cancel_button.clicked.connect(lambda: self.session.cancel())
        self.cancel_button.setEnabled(False)
        layout.addWidget(self.cancel_button)
        self.status = _WrappedNoticeLabel(self.session.capability.detail)
        self.status.setObjectName("captureStatus")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        layout.addWidget(self.status)
        self.resize(410, 210)
        self.backend_choice.currentIndexChanged.connect(self.choose_backend)
        if backend in ('live-x11', 'live-window-x11'):
            self.capture_button.setText('Open live magnifier…')
            self.privacy_warning.setText('LIVE mode can repeatedly show private content in a chosen screen region. Opening it captures nothing. Choose an area, then Start and confirm; Stop / clear ends capture.')
        if backend == 'live-window-x11':
            self.privacy_warning.setText('WINDOW mode reads a chosen application window, including covered content. Select a window and area, then Start with fresh confirmation. No capture on opening.')

        if backend == 'native-screen':
            self.native_warning()

    @staticmethod
    def native_capability():
        from spellcursor.capture.native_screen_capture import native_screen_capability
        return native_screen_capability()

    def native_warning(self):
        self.capture_button.setText('Capture one native screen frame…')
        self.privacy_warning.setText('NATIVE snapshot temporarily opens a screen stream and stops after one frame. The selected source may include private content and Spellcursor itself. System permission may be required. No saving, upload or live overlay.')

    def snapshot_operation(self, result):
        if self.backend == 'native-screen':
            from spellcursor.capture.native_screen_capture import NativeScreenScreenshotOperation
            return NativeScreenScreenshotOperation(result, screen=self._native_screen, parent=self)
        if self.backend == 'qt-screen':
            return QtScreenSnapshotOperation(result)
        if self.backend == 'x11':
            return X11ScreenshotOperation(result)
        if self.backend == 'portal':
            return PortalScreenshotOperation(result, parent=self)
        raise RuntimeError('This mode cannot start a snapshot operation; use its explicit UI controls.')

    def open_image(self):
        if self._closed or self._opening_image or self.session.state == 'pending':
            return
        # Do not leave an ongoing live source running behind the file picker.
        self.retire_live()
        self._opening_image = True
        self.open_image_button.setEnabled(False)
        try:
            path, _ = QFileDialog.getOpenFileName(
                self, 'Open an image for local Spellcursor review', '',
                'Images (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff)')
            if not path or self._closed or self.session.state == 'pending':
                return
            try:
                if not Path(path).is_file():
                    raise ValueError('Choose a regular image file.')
                if Path(path).stat().st_size > 64 * 1024 * 1024:
                    raise ValueError('Choose an image file no larger than 64 MiB.')
                reader = QImageReader(path)
                if bytes(reader.format()).lower() not in (b'png', b'jpeg', b'bmp', b'webp', b'tiff'):
                    raise ValueError('Choose a supported PNG, JPEG, BMP, WebP or TIFF image.')
                size = reader.size()
                if (not size.isValid() or size.isEmpty() or
                        max(size.width(), size.height()) > 16384 or
                        size.width() * size.height() > 32_000_000):
                    raise ValueError('Image dimensions must be at most 16,384 per side and 32 megapixels.')
                reader.setAutoTransform(True)
                image = reader.read()
                if image.isNull():
                    raise ValueError('The image could not be decoded. Choose another file.')
                if max(image.width(), image.height()) > 16384 or image.width() * image.height() > 32_000_000:
                    raise ValueError('Decoded image exceeds the supported dimensions.')
            except OSError:
                self.status.setText('The image file could not be opened. The current review is unchanged.')
                return
            except ValueError as error:
                self.status.setText(str(error) + ' The current review is unchanged.')
                return
            # Retire the previous capture only after a valid replacement exists.
            self.session.cancel()
            self._local_image_serial += 1
            if self.show_review(image, self._local_image_serial, backend='local-image'):
                self.status.setText('Local image ready. No screen capture or upload. Read performs local OCR.')
        finally:
            self._opening_image = False
            if not self._closed:
                self.open_image_button.setEnabled(self.session.state != 'pending')

    def choose_backend(self, index):
        backend = self.backend_choice.itemData(index)
        if backend == self.backend:
            return
        self.retire_live()
        self.retire_review()
        self.session.close()
        self.backend = backend
        factory = self.snapshot_operation
        self.session = CaptureSession(factory, self.capture_changed,
                                      CaptureCapability(backend, x11_capability().implemented, 'named-window-region' if backend == 'live-window-x11' else 'screen-region', 'Open a stopped viewer. Single-screen X11 at 100% scale; named-window mode also requires XComposite and python-xlib. Start requires separate confirmation.') if backend in ('live-x11', 'live-window-x11') else
                                      self.native_capability() if backend == 'native-screen' else
                                      qt_screen_capability() if backend == 'qt-screen' else
                                      x11_capability() if backend == 'x11' else
                                      CaptureCapability('choose', False, 'none', 'Choose a capture method. Opening Spellcursor does not capture.') if backend == 'choose' else None)
        self.capture_button.setText('Open live magnifier…' if backend in ('live-x11', 'live-window-x11') else 'Capture full X11 desktop' if backend == 'x11' else 'Request screenshot…')
        self.capture_button.setEnabled(self.session.capability.implemented)
        self.cancel_button.setEnabled(False)
        self.privacy_warning.setText(
            'LIVE mode can repeatedly show private content in a chosen screen region. Opening it captures nothing. Choose an area, then Start and confirm; Stop / clear ends capture.'
            if backend in ('live-x11', 'live-window-x11') else
            'X11: captures the FULL desktop, including all visible private content, without a system picker.\nOne frozen image only. Nothing captures until you click Capture full X11 desktop.'
            if backend == 'x11' else
            'Screenshot may include the whole desktop and private content.\nReview a frozen image, not a live magnifier. Nothing captures on launch.')
        if backend == 'live-window-x11':
            self.privacy_warning.setText('WINDOW mode reads a specifically chosen application window, including content covered by Spellcursor or other windows. Choose a window and area, then Start with fresh confirmation. No capture on opening.')
        if backend == 'native-screen':
            self.native_warning()
        self._native_screen = None
        self.status.setText(self.session.capability.detail)

    def open_live(self):
        if self._closed:
            return
        if self.live_window is None:
            from spellcursor.ui.live_overlay import LiveSpellcursor
            window = self.live_window = LiveSpellcursor(mode='window-region' if self.backend == 'live-window-x11' else 'screen-region')
            window.closed.connect(lambda: setattr(self, 'live_window', None))
            window.closed.connect(window.deleteLater)
        self.live_window.show()
        self.live_window.raise_()

    def retire_live(self):
        if self.live_window is not None:
            self.live_window.close()

    def request_capture(self):
        if self._closed or self.session.state == "pending":
            return
        if self.backend in ('live-x11', 'live-window-x11'):
            self.open_live()
            return
        if self.backend == 'native-screen':
            from spellcursor.capture.native_screen_capture import native_uses_portal_picker
            self._native_screen = None
            if not self.session.capability.implemented:
                self.status.setText(self.session.capability.detail)
                return
            if not native_uses_portal_picker():
                screens = list(QApplication.screens())
                if not screens:
                    self.status.setText('No screen is available for capture.')
                    return
                labels = [f'{i + 1}: {screen.name()} ({screen.size().width()} × {screen.size().height()})'
                          for i, screen in enumerate(screens)]
                label, accepted = QInputDialog.getItem(self, 'Capture one screen frame',
                    'Choose the full screen to capture, including visible private content.\n'
                    'Qt briefly starts a stream and stops after the first frame:', labels, 0, False)
                if not accepted or self._closed:
                    return
                self._native_screen = screens[labels.index(label)]
        self.retire_review()
        if self.backend == 'x11' and self.session.capability.implemented:
            self.hide()
        self.session.request(user_initiated=True)

    def retire_review(self):
        self._retiring = True
        spellcursor, target = self.spellcursor, self.target
        self.spellcursor = self.target = None
        try:
            if spellcursor is not None:
                spellcursor.close()
                spellcursor.deleteLater()
            if target is not None:
                target.close()
                target.deleteLater()
        finally:
            self._retiring = False

    def review_closed(self):
        if not self._retiring and not self._closed:
            self.session.cancel()

    def capture_changed(self, state):
        if self._closed:
            return
        self.retire_review()
        if self.backend == 'x11' and state != 'pending':
            self.show()
        pending = state == "pending"
        self.capture_button.setEnabled(not pending and self.session.capability.implemented)
        self.open_image_button.setEnabled(not pending and not self._opening_image)
        self.cancel_button.setEnabled(pending)
        self.backend_choice.setEnabled(not pending)
        self.status.setText(self.session.message)
        if state != "ready":
            return
        frame = self.session.frame
        self.show_review(frame.image, frame.request_id, backend=self.backend)

    def show_review(self, image, request_id, *, backend):
        self.retire_review()
        try:
            target = self.target = FrozenImageTarget(image)
            target.closing.connect(self.review_closed)
            target.show()
            spellcursor_type = FrozenSpellcursor
            if QApplication.platformName().lower().startswith('wayland'):
                from spellcursor.ui.embedded_frozen_review import EmbeddedFrozenSpellcursor
                spellcursor_type = EmbeddedFrozenSpellcursor
            spellcursor = self.spellcursor = spellcursor_type(target, request_id, backend=backend)
            spellcursor.closing.connect(self.review_closed)
            spellcursor.place_in_view()
            self.status.setText("Frozen image ready. Drag Spellcursor over its review window; Read performs local OCR.")
            return True
        except (ImportError, AttributeError, RuntimeError, ValueError) as error:
            self.retire_review()
            self.session.cancel()
            self.status.setText("Frozen review unavailable: " + str(error))
            return False

    def closeEvent(self, event):
        if self._closed:
            event.accept()
            return
        self._closed = True
        self.retire_live()
        self.session.close()
        self.retire_review()
        super().closeEvent(event)
        self.closed.emit()


def main():
    args = sys.argv[1:]
    if args not in ([], ['--x11']):
        raise SystemExit('Usage: floating_portal_spellcursor.py [--x11]')
    app = QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    control = FloatingPortalSpellcursor(backend='x11' if args else 'portal')
    control.closed.connect(app.quit)
    control.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

