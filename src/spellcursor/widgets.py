"""Native snapshot selection in physical source-image pixels."""
import math

from PySide6.QtCore import (Property, QEasingCurve, QPropertyAnimation, QPointF,
                            QRectF, QSize, Qt, Signal)
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget, QListWidget
from .model import PixelRect


class SnapshotCanvas(QWidget):
    crop_changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QImage()
        self.crop = None
        self.zoom = 1.0
        self.focus_height = 0
        self.focus_y = 0
        self.row_bounds = []
        self._drag = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Frozen snapshot selection")
        self.setToolTip("Drag a region or its edges. Arrow keys move one source pixel; Shift moves ten. Escape cancels the crop.")
        self.setMinimumSize(240, 180)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(600, 440)

    def image_rect(self):
        if self.image.isNull():
            return QRectF()
        scale = min(self.width() / self.image.width(), self.height() / self.image.height())
        return QRectF((self.width() - self.image.width() * scale) / 2,
                      (self.height() - self.image.height() * scale) / 2,
                      self.image.width() * scale, self.image.height() * scale)

    def source_point(self, position):
        rect = self.image_rect()
        if rect.isEmpty():
            return (0, 0)
        return (max(0, min(self.image.width(), round((position.x() - rect.x()) * self.image.width() / rect.width()))),
                max(0, min(self.image.height(), round((position.y() - rect.y()) * self.image.height() / rect.height()))))

    def screen_rect(self, bounds):
        rect = self.image_rect()
        scale = rect.width() / self.image.width()
        return QRectF(rect.x() + bounds.x * scale, rect.y() + bounds.y * scale,
                      bounds.width * scale, bounds.height * scale)

    def set_image(self, image):
        self._drag = None
        self.image = image.copy()
        self.image.setDevicePixelRatio(1)
        self.row_bounds = []
        self.set_crop(PixelRect(0, 0, image.width(), image.height()) if not image.isNull() else None)
        self.update()

    def set_crop(self, crop):
        if crop != self.crop:
            self.crop = crop
            self.row_bounds = []
            self.crop_changed.emit(crop)
        self.update()

    def set_zoom(self, zoom):
        self.zoom = zoom
        viewport = self.parentWidget()
        width = viewport.width() if viewport else 600
        height = viewport.height() if viewport else 440
        self.setMinimumSize(240 if zoom == 1 else round(width * zoom),
                            180 if zoom == 1 else round(height * zoom))
        self.update()

    def selected_image(self):
        if self.crop is None:
            return QImage()
        r = self.crop
        return self.image.copy(r.x, r.y, r.width, r.height)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#10151C"))
        if self.image.isNull():
            painter.setPen(QColor("#BCCCD8"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Capture a screen to begin")
            return
        painter.drawImage(self.image_rect(), self.image)
        if self.focus_height:
            y = self.focus_y
            painter.fillRect(QRectF(0, 0, self.width(), max(0, y - self.focus_height / 2)), QColor(0, 0, 0, 170))
            painter.fillRect(QRectF(0, y + self.focus_height / 2, self.width(), self.height()), QColor(0, 0, 0, 170))
        painter.setPen(QPen(QColor("#F7CD75"), 2, Qt.DashLine))
        for bounds in self.row_bounds:
            painter.drawRect(self.screen_rect(bounds))
        if self.crop:
            rect = self.screen_rect(self.crop)
            painter.setPen(QPen(QColor("#6ED8ED"), 3))
            painter.drawRect(rect)
            for point in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight(),
                          QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()),
                          QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y())):
                painter.fillRect(QRectF(point.x() - 5, point.y() - 5, 10, 10), QColor("#6ED8ED"))

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self.image.isNull():
            return
        self.setFocus()
        x, y = self.source_point(event.position())
        edges = ""
        if self.crop:
            r = self.screen_rect(self.crop)
            p = event.position()
            if r.adjusted(-12, -12, 12, 12).contains(p):
                for pair in ((("l", abs(p.x()-r.left())), ("r", abs(p.x()-r.right()))),
                             (("t", abs(p.y()-r.top())), ("b", abs(p.y()-r.bottom())))):
                    key, distance = min(pair, key=lambda edge: edge[1])
                    if distance <= 12:
                        edges += key
        self._drag = (x, y, edges, self.crop)

    def mouseMoveEvent(self, event):
        self.focus_y = event.position().y()
        self.update()
        if not self._drag:
            return
        x, y = self.source_point(event.position())
        sx, sy, edges, old = self._drag
        if edges and old:
            left, top, right, bottom = old.x, old.y, old.x + old.width, old.y + old.height
            left = x if "l" in edges else left
            right = x if "r" in edges else right
            top = y if "t" in edges else top
            bottom = y if "b" in edges else bottom
        else:
            left, top, right, bottom = sx, sy, x, y
        try:
            self.set_crop(PixelRect.from_corners(left, top, right, bottom, self.image.width(), self.image.height()))
        except ValueError:
            pass

    def mouseReleaseEvent(self, event):
        if self._drag:
            self.mouseMoveEvent(event)
        self._drag = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._drag = None
            self.set_crop(None)
            return
        moves = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if event.key() in moves and self.crop:
            dx, dy = moves[event.key()]
            step = 10 if event.modifiers() & Qt.ShiftModifier else 1
            r = self.crop
            self.set_crop(PixelRect(max(0, min(self.image.width()-r.width, r.x+dx*step)),
                                    max(0, min(self.image.height()-r.height, r.y+dy*step)), r.width, r.height))
            return
        super().keyPressEvent(event)


class RowList(QListWidget):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space and self.currentItem():
            item = self.currentItem()
            item.setSelected(not item.isSelected())
            return
        super().keyPressEvent(event)


class MoveHandle(QWidget):
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()


class SpellcursorDial(QWidget):
    """CPU-painted compact controller; interaction expands only when requested."""
    action = Signal(str)
    expanded_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._reveal = 0.0
        self._expanded = False
        self._press = None
        self._dragging = False
        self.collection_count = 0
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Spellcursor quick-access dial")
        self.setToolTip("Click to open actions. Drag over content and release to capture a snapshot. Enter captures; Escape collapses.")
        self.animation = QPropertyAnimation(self, b"reveal", self)
        self.animation.setDuration(170)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)

    def sizeHint(self):
        return QSize(232, 232)

    def get_reveal(self):
        return self._reveal

    def set_reveal(self, value):
        self._reveal = float(value)
        self.update()

    reveal = Property(float, get_reveal, set_reveal)

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        if self._expanded == expanded:
            return
        self._expanded = expanded
        self.animation.stop()
        self.animation.setStartValue(self._reveal)
        self.animation.setEndValue(1.0 if expanded else 0.0)
        self.animation.start()
        self.expanded_changed.emit(expanded)

    def _center(self):
        return QPointF(self.width() / 2, self.height() / 2)

    def _action_at(self, point):
        center = self._center()
        dx, dy = point.x() - center.x(), point.y() - center.y()
        radius = math.hypot(dx, dy)
        if radius < 44 or radius > 112 or self._reveal < .45:
            return None
        angle = (math.degrees(math.atan2(dy, dx)) + 450) % 360
        if angle < 120:
            return "capture"
        if angle < 240:
            return "review"
        return "clear"

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        center = self._center()
        radius = 31 + self._reveal * 7
        if self._reveal:
            alpha = round(215 * self._reveal)
            for start, name, color in ((-30, "CAPTURE", "#6ED8ED"), (90, "REVIEW", "#365565"), (210, "CLEAR", "#68434C")):
                painter.setBrush(QColor(color))
                painter.setPen(QPen(QColor(110, 216, 237, alpha), 1.5))
                outer = QRectF(center.x() - 108, center.y() - 108, 216, 216)
                painter.drawPie(outer, start * 16, 100 * 16)
                angle = math.radians(start + 50)
                point = QPointF(center.x() + math.cos(angle) * 76, center.y() - math.sin(angle) * 76)
                painter.setPen(QColor("#EDF5FA"))
                painter.drawText(QRectF(point.x() - 34, point.y() - 12, 68, 24), Qt.AlignCenter, name)
        if self._dragging:
            painter.setPen(QPen(QColor("#6ED8ED"), 3))
            painter.setBrush(QColor(110, 216, 237, 45))
            painter.drawEllipse(center, radius + 12, radius + 12)
        painter.setPen(QPen(QColor("#6ED8ED"), 2))
        painter.setBrush(QColor("#232D3A"))
        painter.drawEllipse(center, radius, radius)
        painter.setPen(QColor("#EDF5FA"))
        painter.drawText(QRectF(center.x() - 27, center.y() - 18, 54, 26), Qt.AlignCenter, "SPELLCURSOR")
        if self.collection_count:
            painter.setBrush(QColor("#6ED8ED"))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(center.x() + radius * .67, center.y() - radius * .67), 12, 12)
            painter.setPen(QColor("#171D26"))
            painter.drawText(QRectF(center.x() + radius * .67 - 10, center.y() - radius * .67 - 9, 20, 18), Qt.AlignCenter, str(self.collection_count))
        if self.hasFocus():
            painter.setPen(QPen(QColor("#F7CD75"), 2, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(center, radius + 5, radius + 5)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setFocus()
            self._press = event.position()
            self._dragging = False

    def mouseMoveEvent(self, event):
        if self._press and (event.position() - self._press).manhattanLength() > 10:
            self._dragging = True
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press is None:
            return
        dragged = self._dragging
        self._press = None
        self._dragging = False
        selected = self._action_at(event.position())
        self.update()
        if dragged:
            self.set_expanded(False)
            self.action.emit("capture")
        elif selected:
            self.set_expanded(False)
            self.action.emit(selected)
        else:
            self.set_expanded(not self._expanded)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.action.emit("capture")
        elif event.key() in (Qt.Key_Space, Qt.Key_Select):
            self.set_expanded(not self._expanded)
        elif event.key() == Qt.Key_Escape:
            self.set_expanded(False)
        else:
            super().keyPressEvent(event)
