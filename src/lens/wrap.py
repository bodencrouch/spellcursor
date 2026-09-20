"""Software-painted selection over explicit frozen pixels and owner-supplied IDs."""
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal, QVariantAnimation
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import QWidget


class WrapCanvas(QWidget):
    selection_changed = Signal(object)
    copy_requested = Signal()
    activated = Signal(str)

    def __init__(self, parent=None, *, reduced_motion=False):
        super().__init__(parent)
        self.image = QImage()
        self.targets = []
        self._selected = []
        self._order = []
        self._focus = -1
        self._anchor = -1
        self._drag = None
        self._preview = QRectF()
        self.reduced_motion = reduced_motion
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(160)
        self.animation.valueChanged.connect(self._animate)
        self.setMinimumSize(240, 180)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName('Frozen message selection')
        self.setToolTip('Drag the circle onto a message. Ctrl toggles; Shift selects a range. Arrows navigate; Ctrl+arrows move focus. Ctrl+A selects all; Ctrl+C copies. Escape cancels a drag.')
        self._describe()

    @property
    def selected_ids(self):
        return tuple(i for i in self._order if i in self._selected)

    def set_source(self, image, targets):
        ids = [t['id'] for t in targets]
        if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('Targets require unique nonempty stable string IDs')
        for target in targets:
            r = self._rect(target['bounds'])
            if r.isEmpty() or r.left() < 0 or r.top() < 0 or r.right() > image.width() or r.bottom() > image.height():
                raise ValueError('Target bounds must fit the source image')
        focus = self.targets[self._focus]['id'] if 0 <= self._focus < len(self.targets) else None
        self._cancel()
        self.image = image.copy()
        self.image.setDevicePixelRatio(1)
        self.targets = [dict(t) for t in targets]
        self._order.extend(i for i in ids if i not in self._order)
        self._focus = ids.index(focus) if focus in ids else (0 if ids else -1)
        self._anchor = self._focus
        self._describe()
        self.update()

    def set_selected(self, ids):
        ids = list(dict.fromkeys(ids))
        self._order.extend(i for i in ids if i not in self._order)
        before = self.selected_ids
        self._selected = ids
        if self.selected_ids != before:
            self.selection_changed.emit(self.selected_ids)
        self._describe()
        self.update()

    @staticmethod
    def _rect(bounds):
        return QRectF(bounds) if isinstance(bounds, (QRect, QRectF)) else QRectF(bounds.x, bounds.y, bounds.width, bounds.height)

    def image_rect(self):
        if self.image.isNull():
            return QRectF()
        scale = min(self.width()/self.image.width(), self.height()/self.image.height())
        return QRectF((self.width()-self.image.width()*scale)/2, (self.height()-self.image.height()*scale)/2, self.image.width()*scale, self.image.height()*scale)

    def screen_rect(self, bounds):
        if self.image.isNull():
            return QRectF()
        r, source = self.image_rect(), self._rect(bounds)
        scale = r.width()/self.image.width()
        return QRectF(r.x()+source.x()*scale, r.y()+source.y()*scale, source.width()*scale, source.height()*scale)

    def source_point(self, point):
        r = self.image_rect()
        if r.isEmpty():
            return QPointF()
        return QPointF((point.x()-r.x())*self.image.width()/r.width(), (point.y()-r.y())*self.image.height()/r.height())

    def handle_rect(self):
        return QRectF(12, 12, 28, 28)

    def selected_runs(self):
        runs = []
        for i, target in enumerate(self.targets):
            if target['id'] in self._selected:
                if runs and runs[-1][-1] == i-1:
                    runs[-1].append(i)
                else:
                    runs.append([i])
        return runs

    def edge_handles(self):
        handles = []
        for run in self.selected_runs():
            for index, side in ((run[0], 'start'), (run[-1], 'end')):
                r = self.screen_rect(self.targets[index]['bounds'])
                y = r.top() if side == 'start' else r.bottom()
                handles.append((QRectF(r.center().x()-6, y-6, 12, 12), run[0], run[-1], side))
        return handles

    def _describe(self):
        focused = self.targets[self._focus].get('text', '') if 0 <= self._focus < len(self.targets) else 'No message'
        self.setAccessibleDescription(f'{len(self._selected)} selected. Focus: {focused}. {self.toolTip()}')

    def _animate(self, value):
        self._preview = value
        self.update()

    def _morph(self, rect):
        if rect == self._preview:
            return
        self.animation.stop()
        if self.reduced_motion:
            self._animate(rect)
        else:
            self.animation.setStartValue(self._preview if not self._preview.isEmpty() else self.handle_rect())
            self.animation.setEndValue(rect)
            self.animation.start()

    def _hit(self, point):
        return next((i for i, t in enumerate(self.targets) if self.screen_rect(t['bounds']).contains(point)), -1)

    def _choose(self, index, modifiers):
        if index < 0:
            return
        ctrl, shift = bool(modifiers & Qt.ControlModifier), bool(modifiers & Qt.ShiftModifier)
        target = self.targets[index]['id']
        if shift:
            anchor = self._anchor if self._anchor >= 0 else index
            ids = [t['id'] for t in self.targets[min(anchor, index):max(anchor, index)+1]]
            self.set_selected(list(self.selected_ids)+ids if ctrl else ids)
        elif ctrl:
            self.set_selected([i for i in self.selected_ids if i != target] if target in self._selected else list(self.selected_ids)+[target])
            self._anchor = index
        else:
            self.set_selected([target])
            self._anchor = index
        self._focus = index
        self._describe()
        self.update()

    def _cancel(self):
        if self._drag:
            self.set_selected(self._drag['before'])
        self._drag = None
        self.animation.stop()
        self._preview = QRectF()
        self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.setFocus()
        edge = next((h for h in self.edge_handles() if h[0].contains(event.position())), None)
        self._drag = dict(before=self.selected_ids, edge=edge, modifiers=event.modifiers(), target=self._hit(event.position()))
        self._preview = self.handle_rect() if self.handle_rect().contains(event.position()) else QRectF()

    def mouseMoveEvent(self, event):
        if not self._drag:
            return
        index = self._hit(event.position())
        self._drag['target'] = index
        if index >= 0:
            self._morph(self.screen_rect(self.targets[index]['bounds']))
        else:
            self._morph(QRectF(event.position().x()-14, event.position().y()-14, 28, 28))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self._drag:
            return
        drag, index = self._drag, self._hit(event.position())
        self._drag = None
        self.animation.stop()
        self._preview = QRectF()
        if index >= 0 and drag['edge']:
            _, start, end, side = drag['edge']
            old_run = {t['id'] for t in self.targets[start:end+1]}
            fixed = end if side == 'start' else start
            new_run = [t['id'] for t in self.targets[min(fixed, index):max(fixed, index)+1]]
            self.set_selected([i for i in drag['before'] if i not in old_run]+new_run)
            self._focus, self._anchor = index, fixed
            self._describe()
        elif index >= 0:
            self._choose(index, drag['modifiers'])
        self.update()

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        if key == Qt.Key_Escape:
            self._cancel()
        elif key == Qt.Key_C and mods & Qt.ControlModifier:
            self.copy_requested.emit()
        elif key == Qt.Key_A and mods & Qt.ControlModifier:
            self.set_selected([t['id'] for t in self.targets])
        elif self.targets and key in (Qt.Key_Up, Qt.Key_Left, Qt.Key_Down, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            index = 0 if key == Qt.Key_Home else len(self.targets)-1 if key == Qt.Key_End else max(0, min(len(self.targets)-1, self._focus+(-1 if key in (Qt.Key_Up, Qt.Key_Left) else 1)))
            if mods & Qt.ControlModifier and not mods & Qt.ShiftModifier:
                self._focus = index
                self._describe()
                self.update()
            else:
                self._choose(index, mods)
        elif self._focus >= 0 and key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self._choose(self._focus, mods)
            if key != Qt.Key_Space:
                self.activated.emit(self.targets[self._focus]['id'])
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor('#10151c'))
        if not self.image.isNull():
            painter.drawImage(self.image_rect(), self.image)
        painter.setBrush(Qt.NoBrush)
        for run in self.selected_runs():
            path = QPainterPath()
            for index in run:
                part = QPainterPath()
                part.addRoundedRect(self.screen_rect(self.targets[index]['bounds']), 8, 8)
                path = path.united(part)
            for width, alpha in ((10, 35), (6, 70), (2, 255)):
                painter.setPen(QPen(QColor(92, 223, 238, alpha), width))
                painter.drawPath(path)
        if self.hasFocus() and self._focus >= 0:
            painter.setPen(QPen(QColor('#ffc966'), 2, Qt.DashLine))
            painter.drawRoundedRect(self.screen_rect(self.targets[self._focus]['bounds']).adjusted(-3, -3, 3, 3), 8, 8)
        painter.setPen(QPen(QColor('#092b32'), 2))
        painter.setBrush(QColor('#6ed8ed'))
        painter.drawEllipse(self.handle_rect())
        for rect, *_ in self.edge_handles():
            painter.drawEllipse(rect)
        if not self._preview.isEmpty():
            painter.setBrush(Qt.NoBrush)
            for width, alpha in ((10, 35), (6, 70), (2, 255)):
                painter.setPen(QPen(QColor(92, 223, 238, alpha), width))
                painter.drawRoundedRect(self._preview, min(14, self._preview.height()/2), min(14, self._preview.height()/2))
