"""Software-painted selection over explicit frozen pixels and owner-supplied IDs."""
import math
import time
from PySide6.QtCore import QPointF, QRect, QRectF, QEvent, Qt, Signal, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget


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
        self._anchor = None
        self._keyboard_focus = False
        self._typed = ''
        self._typed_at = 0
        self._drag = None
        self._preview = QRectF()
        self._hover = -1
        self._feedback = 1.0
        self._feedback_kind = ''
        self.reduced_motion = reduced_motion
        self.transparent_background = False
        self.show_handle = True
        self.handle_position = QPointF(12, 12)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(190)
        curve = QEasingCurve(QEasingCurve.BezierSpline)
        curve.addCubicBezierSegment(QPointF(.2,.8), QPointF(.2,1), QPointF(1,1))
        self.animation.setEasingCurve(curve)
        self.animation.valueChanged.connect(self._animate)
        self.feedback = QVariantAnimation(self)
        self.feedback.setStartValue(0.0)
        self.feedback.setEndValue(1.0)
        self.feedback.valueChanged.connect(self._feedback_frame)
        self.setMinimumSize(240, 180)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName('Frozen message selection')
        self.setToolTip('Drag the circle onto a message. Ctrl toggles; Shift selects a range. Arrows navigate; Ctrl+arrows move focus. Ctrl+A selects all; Ctrl+C copies. Escape cancels a drag.')
        self._describe()

    @property
    def selected_ids(self):
        return tuple(i for i in self._order if i in self._selected)

    def set_source(self, image, targets, *, reset=False):
        ids = [t['id'] for t in targets]
        if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('Targets require unique nonempty stable string IDs')
        for target in targets:
            r = self._rect(target['bounds'])
            if r.isEmpty() or r.left() < 0 or r.top() < 0 or r.right() > image.width() or r.bottom() > image.height():
                raise ValueError('Target bounds must fit the source image')
        focus = self.targets[self._focus]['id'] if 0 <= self._focus < len(self.targets) else None
        self._cancel()
        if reset:
            self._order = []
            self._selected = []
            self._anchor = None
            focus = None
        self.image = image.copy()
        self.image.setDevicePixelRatio(1)
        self.targets = [dict(t) for t in targets]
        self._order.extend(i for i in ids if i not in self._order)
        if self._order and all(i.isdigit() for i in self._order):
            self._order.sort(key=int)
        self._focus = ids.index(focus) if focus in ids else (0 if ids else -1)
        self._describe()
        self.update()

    def set_selected(self, ids):
        ids = list(dict.fromkeys(ids))
        self._order.extend(i for i in ids if i not in self._order)
        if self._order and all(i.isdigit() for i in self._order):
            self._order.sort(key=int)
        before = self.selected_ids
        self._selected = ids
        if self.selected_ids != before:
            self.selection_changed.emit(self.selected_ids)
            self._start_feedback('closure')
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
        return QRectF(self.handle_position.x(), self.handle_position.y(), 46, 46)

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
                r = self.run_rect(run)
                y = r.top() if side == 'start' else r.bottom()
                handles.append((QRectF(r.center().x()-18, y-8, 36, 16), run[0], run[-1], side))
        return handles

    def run_rect(self, run):
        rect = QRectF()
        for index in run:
            rect = rect.united(self.screen_rect(self.targets[index]['bounds']))
        return rect.adjusted(-4, -3, 4, 3)

    def _describe(self):
        focused = self.targets[self._focus].get('text', '') if 0 <= self._focus < len(self.targets) else 'No message'
        self.setAccessibleDescription(f'{len(self._selected)} selected. Focus: {focused}. {self.toolTip()}')

    def _animate(self, value):
        self._preview = value
        self.update()

    def _feedback_frame(self, value):
        self._feedback = value
        self.update()

    def _start_feedback(self, kind):
        self.feedback.stop()
        self._feedback_kind = kind
        self._feedback = 1.0
        if not self.reduced_motion:
            self.feedback.setDuration(220 if kind == 'catch' else 360)
            self.feedback.start()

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
            anchor = self._order.index(self._anchor) if self._anchor in self._order else self._order.index(target)
            end = self._order.index(target)
            ids = self._order[min(anchor, end):max(anchor, end)+1]
            self.set_selected(list(self.selected_ids)+ids if ctrl else ids)
        elif ctrl:
            self.set_selected([i for i in self.selected_ids if i != target] if target in self._selected else list(self.selected_ids)+[target])
            self._anchor = target
        else:
            self.set_selected([target])
            self._anchor = target
        self._focus = index
        self._describe()
        self.update()

    def _cancel(self):
        if self._drag:
            self.set_selected(self._drag['before'])
        self._drag = None
        self.animation.stop()
        self.feedback.stop()
        self._feedback = 1.0
        self._hover = -1
        self._preview = QRectF()
        self.update()

    def event(self, event):
        if event.type() in (QEvent.WindowDeactivate, QEvent.UngrabMouse) and getattr(self, '_drag', None):
            self._cancel()
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.setFocus()
        self._keyboard_focus = False
        edge = next((h for h in self.edge_handles() if h[0].contains(event.position())), None)
        self._hover = -1
        self._drag = dict(before=self.selected_ids, edge=edge, modifiers=event.modifiers(), moved=False, origin=QPointF(event.position()))
        self._preview = self.handle_rect() if self.handle_rect().contains(event.position()) else QRectF()

    def _drag_index(self, point):
        if self._drag['edge'] and self.targets:
            return min(range(len(self.targets)), key=lambda i:
                       abs(self.screen_rect(self.targets[i]['bounds']).center().y()-point.y()))
        if self._hover >= 0 and self.screen_rect(self.targets[self._hover]['bounds']).adjusted(-30,-30,30,30).contains(point):
            return self._hover
        return next((i for i,t in enumerate(self.targets)
                     if self.screen_rect(t['bounds']).adjusted(-3,-3,3,3).contains(point)), -1)

    def mouseMoveEvent(self, event):
        if not self._drag:
            return
        if not self._drag['moved'] and (event.position()-self._drag['origin']).manhattanLength() < QApplication.startDragDistance():
            return
        self._drag['moved'] = True
        index = self._drag_index(event.position())
        if index >= 0 and index != self._hover:
            self._start_feedback('catch')
        self._hover = index
        if index >= 0:
            run = [index]
            if self._drag['edge']:
                _, start, end, side = self._drag['edge']
                fixed = end if side == 'start' else start
                run = range(min(fixed,index), max(fixed,index)+1)
            self._morph(self.run_rect(run))
        else:
            self._morph(QRectF(event.position().x()-23, event.position().y()-23, 46, 46))

    def resize_run(self, start, end, side, index, before=None):
        old_run = {t['id'] for t in self.targets[start:end+1]}
        fixed = end if side == 'start' else start
        new_run = [t['id'] for t in self.targets[min(fixed, index):max(fixed, index)+1]]
        self._focus, self._anchor = index, self.targets[fixed]['id']
        self.set_selected([i for i in (self.selected_ids if before is None else before)
                           if i not in old_run]+new_run)
        self._describe()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self._drag:
            return
        drag = self._drag
        index = self._drag_index(event.position()) if drag['moved'] else self._hit(event.position())
        self._drag = None
        self.animation.stop()
        self._preview = QRectF()
        if index >= 0 and drag['edge']:
            _, start, end, side = drag['edge']
            self.resize_run(start, end, side, index, drag['before'])
        elif index >= 0:
            self._choose(index, drag['modifiers'])
        elif drag['moved']:
            self.set_selected([])
        self.update()

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        if key == Qt.Key_Escape:
            if self._drag:
                self._cancel()
            else:
                self.set_selected([])
                self._anchor = None
        elif key == Qt.Key_C and mods & Qt.ControlModifier:
            self.copy_requested.emit()
        elif key == Qt.Key_A and mods & Qt.ControlModifier:
            self.set_selected(self._order)
        elif self.targets and key in (Qt.Key_Up, Qt.Key_Left, Qt.Key_Down, Qt.Key_Right, Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown):
            self._keyboard_focus = True
            if key == Qt.Key_Home:
                index = 0
            elif key == Qt.Key_End:
                index = len(self.targets)-1
            else:
                step = -1 if key in (Qt.Key_Up, Qt.Key_Left, Qt.Key_PageUp) else 1
                if key in (Qt.Key_PageUp, Qt.Key_PageDown):
                    step *= max(1, len(self.targets)-1)
                index = max(0, min(len(self.targets)-1, self._focus+step))
            if mods & Qt.ControlModifier and not mods & Qt.ShiftModifier:
                self._focus = index
                self._describe()
                self.update()
            else:
                self._choose(index, mods)
        elif self._focus >= 0 and key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self._keyboard_focus = True
            self._choose(self._focus, mods | Qt.ControlModifier if key == Qt.Key_Space and not mods & Qt.ShiftModifier else mods)
            if key != Qt.Key_Space:
                self.activated.emit(self.targets[self._focus]['id'])
        elif event.text().isprintable() and not mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            now = time.monotonic()
            self._typed = (self._typed if now-self._typed_at < .7 else '') + event.text().casefold()
            self._typed_at = now
            for offset in range(1,len(self.targets)+1):
                index = (self._focus+offset) % len(self.targets)
                if self._typed in self.targets[index].get('text','').casefold():
                    self._focus = index
                    self._keyboard_focus = True
                    self._describe()
                    self.update()
                    break
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.transparent_background:
            painter.fillRect(self.rect(), QColor('#10151c'))
        if not self.image.isNull():
            painter.drawImage(self.image_rect(), self.image)
        for run in self.selected_runs():
            if self._drag and self._drag['moved']:
                if not self._drag['edge'] or run[0] == self._drag['edge'][1]:
                    continue
            self._paint_border(painter, self.run_rect(run), QColor('#c2f0d9'))
        if self.hasFocus() and self._keyboard_focus and self._focus >= 0:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(184,229,210,136), 1, Qt.DashLine))
            painter.drawRoundedRect(self.screen_rect(self.targets[self._focus]['bounds']).adjusted(2,2,-2,-2), 11, 11)
        if self.show_handle and not self._drag:
            self._paint_handle(painter, self.handle_rect())
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#c4f2dc'))
        if not self._drag:
            for rect, *_ in self.edge_handles():
                painter.drawRoundedRect(QRectF(rect.center().x()-11.5, rect.center().y()-2, 23, 4), 2, 2)
        if not self._preview.isEmpty():
            rect = QRectF(self._preview)
            if self._feedback_kind == 'catch':
                amount = .007*math.sin(math.pi*self._feedback)
                rect.adjust(rect.width()*amount,rect.height()*amount,-rect.width()*amount,-rect.height()*amount)
            if self._hover >= 0:
                self._paint_border(painter, rect, QColor('#90b6a5'))
            else:
                self._paint_handle(painter, rect)
        elif self._feedback_kind == 'closure' and self._feedback < 1:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(184,229,210,round(77*(1-self._feedback))), 1))
            for run in self.selected_runs():
                amount = 8*self._feedback
                painter.drawRoundedRect(self.run_rect(run).adjusted(-amount,-amount,amount,amount),14+amount,14+amount)

    @staticmethod
    def _paint_handle(painter, rect):
        painter.setBrush(QColor('#293e34'))
        painter.setPen(QPen(QColor(184,229,210,7), 10))
        painter.drawRoundedRect(rect, 23, 23)
        painter.setPen(QPen(QColor('#b8e5d2'), 1))
        painter.drawRoundedRect(rect, 23, 23)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#dcf8e9'))
        for offset in (-6, 0, 6):
            painter.drawEllipse(rect.center()+QPointF(offset,0), 1.5, 1.5)

    @staticmethod
    def _paint_border(painter, rect, color, radius=14):
        painter.setBrush(Qt.NoBrush)
        for width, alpha in ((16,2),(12,3),(8,5),(6,11)):
            glow = QColor('#b8e5d2')
            glow.setAlpha(alpha)
            painter.setPen(QPen(glow, width))
            painter.drawRoundedRect(rect, radius, radius)
        painter.setPen(QPen(color, 1))
        painter.setBrush(QColor(184,229,210,5))
        painter.drawRoundedRect(rect, radius, radius)
