"""Selection inside an owned frozen-image widget, including native Wayland.

The selection is a child, not an independently positioned desktop overlay.
All selection geometry is target-local; FrozenSpellcursor still copies the original
QImage pixels and owns OCR, selected-text consent, and output invalidation.
"""
import math

from qtpy.QtCore import QEvent, QPoint, QRect, Qt
from qtpy.QtGui import QPixmap
from qtpy.QtWidgets import QSizeGrip

from spellcursor.ui.floating_overlay import DragHandle
from spellcursor.ui.frozen_overlay import FrozenSpellcursor


# Bound the new 2x raster before converting or scaling source pixels. At the
# usual 32-bit pixel depth this is at most 64 MB, excluding the existing crop.
_MAX_ZOOM_PIXELS = 16_000_000
_MAX_ZOOM_DIMENSION = 16_384


class EmbeddedFrozenSpellcursor(FrozenSpellcursor):
    """A frozen-image review that does not require top-level positioning."""

    def __init__(self, target, request_id, *, backend="portal"):
        super().__init__(target, request_id, backend=backend)
        self.setParent(target, Qt.Widget)
        self.scrim.setParent(self, Qt.Widget)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Select frozen image pixels inside this review")
        # DragHandle.window() and QSizeGrip both operate on the top-level
        # window. Neither may move/resize the target after we become its child.
        self._local_handles = self.findChildren(DragHandle)
        for handle in self._local_handles:
            handle.installEventFilter(self)
            handle.setText("⠿")
            handle.setToolTip(
                "Drag inside the frozen image. Arrow keys move; Shift moves "
                "10 pixels; Ctrl+arrows resize.")
        # The toolbar is clipped to this child, unlike a floating window.
        # Keep its controls usable even when a tall image is only 200px wide.
        self.recognize_button.setText("Read")
        self.recognize_button.setAccessibleName("Read selected frozen pixels locally")
        bar = self.recognize_button.parentWidget()
        bar.setStyleSheet("QPushButton {padding:5px 4px;}")
        bar.layout().setContentsMargins(4, 5, 4, 5)
        bar.layout().setSpacing(2)
        self.setMinimumWidth(max(150, bar.minimumSizeHint().width() + 10))
        for grip in self.findChildren(QSizeGrip):
            grip.hide()
            grip.setEnabled(False)
        self.sync_scrim()

    def sync_scrim(self):
        # An independent dimmer would again need desktop-relative placement.
        # The inherited object remains hidden and is closed by FrozenSpellcursor.
        if hasattr(self, "scrim"):
            self.scrim.hide()

    def _bounded_geometry(self, rect):
        """Keep the controls and region in the owned parent's client area."""
        area = self.target.rect()
        width = min(area.width(), max(self.minimumWidth(), rect.width()))
        height = min(area.height(), max(self.minimumHeight(), rect.height()))
        x = max(0, min(rect.x(), area.width() - width))
        y = max(0, min(rect.y(), area.height() - height))
        return QRect(x, y, width, height)

    def place_in_view(self):
        if self._closed or self.target is None or self.target.image.isNull():
            return
        self._region_drag = None
        self.unsetCursor()
        self.invalidate_capture("Frozen view changed · move the outline, then Read")
        visible = self.target.image_rect().intersected(self.target.viewport_rect())
        # region() leaves 7px at either side, 48px for the toolbar and 35px
        # below. Intersect with those child-local margins, not screen edges.
        left = max(7, math.ceil(visible.x()))
        top = max(48, math.ceil(visible.y()))
        right = min(self.target.width() - 7, math.floor(visible.x() + visible.width()))
        bottom = min(self.target.height() - 35, math.floor(visible.y() + visible.height()))
        width = min(650, max(self.minimumWidth(), right - left + 14))
        height = min(235, max(self.minimumHeight(), bottom - top + 83))
        self.setGeometry(self._bounded_geometry(QRect(left - 7, top - 48, width, height)))
        self.show()
        self.sync_scrim()
        self.raise_()

    def target_snapshot(self):
        """Keep the snapshot tuple contract without a native/global mapping.

        The identity is the owned widget, screen metadata is unnecessary, and
        both rectangle slots describe target-local coordinates. FrozenSpellcursor
        uses the final rectangle to map through FrozenImageTarget.source_bounds.
        """
        target = self.target
        if (target is None or self._closed or self.parentWidget() is not target
                or not target.isVisible() or target.isMinimized()
                or target.image.isNull()):
            return None
        source_rect = QRect(target.rect())
        bounds = self.region().translated(self.pos())
        if bounds.isEmpty() or not source_rect.contains(bounds):
            return None
        return (target, id(target), None, QPoint(), source_rect, QRect(bounds), bounds)

    def _begin_drag(self, hit, point):
        self._region_drag = (hit, point, QRect(self.geometry()))
        self.setFocus(Qt.MouseFocusReason)

    def _continue_drag(self, point):
        hit, origin, initial = self._region_drag
        delta = point - origin
        rect = QRect(initial)
        area = self.target.rect()
        if hit == "move":
            rect.translate(delta)
        else:
            # Clamp the moving edges while preserving the opposite corner.
            if "w" in hit:
                rect.setLeft(max(0, min(initial.left() + delta.x(),
                                       initial.right() - self.minimumWidth() + 1)))
            if "e" in hit:
                rect.setRight(min(area.right(), max(initial.right() + delta.x(),
                                                   initial.left() + self.minimumWidth() - 1)))
            if "n" in hit:
                rect.setTop(max(0, min(initial.top() + delta.y(),
                                      initial.bottom() - self.minimumHeight() + 1)))
            if "s" in hit:
                rect.setBottom(min(area.bottom(), max(initial.bottom() + delta.y(),
                                                     initial.top() + self.minimumHeight() - 1)))
        self.setGeometry(self._bounded_geometry(rect))

    def eventFilter(self, watched, event):
        if watched in getattr(self, "_local_handles", ()):
            kind = event.type()
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                if not self.busy and not self._closed:
                    self._begin_drag("move", watched.mapTo(self.target, event.pos()))
                return True
            if kind == QEvent.MouseMove:
                if self._region_drag is not None:
                    if event.buttons() & Qt.LeftButton:
                        self._continue_drag(watched.mapTo(self.target, event.pos()))
                    else:
                        self._region_drag = None
                return True
            if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._region_drag = None
                self.unsetCursor()
                return True
            if kind == QEvent.KeyPress and event.key() in (
                    Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Escape):
                self.keyPressEvent(event)
                return True
            if kind in (QEvent.UngrabMouse, QEvent.WindowDeactivate, QEvent.Hide):
                self._region_drag = None
                self.unsetCursor()
        if watched is getattr(self, "target", None) and event.type() == QEvent.WindowDeactivate:
            self._region_drag = None
            self.unsetCursor()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        hit = self.region_hit(event.pos())
        if event.button() == Qt.LeftButton and hit and not self.busy:
            self._begin_drag(hit, self.mapTo(self.target, event.pos()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._region_drag is not None:
            if event.buttons() & Qt.LeftButton:
                self._continue_drag(self.mapTo(self.target, event.pos()))
                event.accept()
                return
            self._region_drag = None
        # With no active drag, the inherited handler only updates the cursor.
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        steps = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0),
                 Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if event.key() in steps:
            if self.busy or self._closed or self.target is None:
                event.accept()
                return
            dx, dy = steps[event.key()]
            amount = 10 if event.modifiers() & Qt.ShiftModifier else 1
            rect = QRect(self.geometry())
            if event.modifiers() & Qt.ControlModifier:
                rect.setWidth(min(self.target.width() - rect.x(),
                                  max(self.minimumWidth(), rect.width() + dx * amount)))
                rect.setHeight(min(self.target.height() - rect.y(),
                                   max(self.minimumHeight(), rect.height() + dy * amount)))
            else:
                rect.translate(dx * amount, dy * amount)
            self.setGeometry(self._bounded_geometry(rect))
            event.accept()
            return
        # Escape still cancels the local gesture, dismisses text, exits the
        # target's fullscreen mode, or closes the review as in FrozenSpellcursor.
        super().keyPressEvent(event)

    def show_text(self):
        # The compositor may place tool windows; their location is never used
        # to infer the selected source pixels.
        self.popup.show()
        self.popup.raise_()

    def show_zoom(self):
        if self._closed or self.last_capture is None or self.last_capture.isNull():
            return
        # Drop an earlier zoom without invalidating OCR or selected-text
        # approval. A failed display allocation must not execute or re-approve
        # any extension, or leave stale magnified pixels on screen.
        self.zoom_popup.hide()
        self.zoom_pixels.clear()
        zoom_width = self.last_capture.width() * 2
        zoom_height = self.last_capture.height() * 2
        if (max(zoom_width, zoom_height) > _MAX_ZOOM_DIMENSION
                or zoom_width * zoom_height > _MAX_ZOOM_PIXELS):
            self.status.setText("FROZEN · 2× zoom is too large · select a smaller region")
            return
        try:
            pixels = QPixmap.fromImage(self.last_capture)
            if pixels.isNull():
                raise ValueError("Could not allocate source pixmap")
            magnified = pixels.scaled(zoom_width, zoom_height,
                                     Qt.KeepAspectRatio, Qt.FastTransformation)
            if magnified.isNull():
                raise ValueError("Could not allocate magnified pixmap")
        except (MemoryError, RuntimeError, ValueError):
            self.status.setText("FROZEN · zoom unavailable · try a smaller region")
            return
        self.zoom_pixels.setPixmap(magnified)
        self.zoom_pixels.resize(magnified.size())
        available = self.screen().availableGeometry()
        width = max(1, available.width() - 32)
        height = max(1, available.height() - 64)
        self.zoom_popup.setMaximumSize(width, height)
        self.zoom_popup.resize(min(width, magnified.width() + 48),
                               min(height, magnified.height() + 48))
        self.zoom_scroll.horizontalScrollBar().setValue(0)
        self.zoom_scroll.verticalScrollBar().setValue(0)
        self.zoom_popup.show()
        self.zoom_popup.raise_()
        self.status.setText("FROZEN · showing selected source pixels at 2×")
