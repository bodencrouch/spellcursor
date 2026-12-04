"""Software-painted selection over explicit frozen pixels and owner-supplied IDs."""
import time
from qtpy.QtCore import QPointF, QRect, QRectF, QEvent, QTimer, Qt, Signal, QVariantAnimation, QEasingCurve
from qtpy.QtGui import QColor, QImage, QPainter, QPen
from qtpy.QtWidgets import QApplication, QWidget
from .appearance import APPEARANCE as A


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
        self._lost_grab_drag = None
        self._lost_grab_timer = QTimer(self, singleShot=True)
        self._lost_grab_timer.timeout.connect(self._finish_lost_grab)
        self._preview = QRectF()
        self._hover = -1
        self._committed_rect = QRectF()
        self._visual_mode = 'committed'
        self._free_center = None
        self._radius = A['circleSize']/2
        self._background_alpha = 255.0
        self._glyph_alpha = 1.0
        self._style_start = (self._radius, self._background_alpha, self._glyph_alpha)
        self._style_end = self._style_start
        self._feedback = 1.0
        self._feedback_kind = ''
        self.reduced_motion = reduced_motion
        self.transparent_background = False
        self.show_handle = True
        self.handle_position = QPointF(12, 12)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(A['morphMs'])
        curve = QEasingCurve(QEasingCurve.BezierSpline)
        curve.addCubicBezierSegment(QPointF(*A['morphCurve'][:2]), QPointF(*A['morphCurve'][2:]), QPointF(1,1))
        self._morph_curve = curve
        self._style_curve = QEasingCurve(QEasingCurve.BezierSpline)
        self._style_curve.addCubicBezierSegment(QPointF(.25,.1), QPointF(.25,1), QPointF(1,1))
        self._ease_out = QEasingCurve(QEasingCurve.BezierSpline)
        self._ease_out.addCubicBezierSegment(QPointF(0,0), QPointF(.58,1), QPointF(1,1))
        self.animation.setEasingCurve(curve)
        self.animation.valueChanged.connect(self._animate)
        self.feedback = QVariantAnimation(self)
        self.feedback.setStartValue(0.0)
        self.feedback.setEndValue(1.0)
        self.feedback.setEasingCurve(self._ease_out)
        self.feedback.valueChanged.connect(self._feedback_frame)
        self.setMinimumSize(240, 180)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName('Message selection wand')
        self.setToolTip('Drag the wand onto a message. Ctrl toggles; Shift selects a range. Dropping in empty space keeps the current selection. Arrows navigate; Ctrl+arrows move focus. Ctrl+A selects all; Ctrl+C copies. Escape cancels a drag.')
        self._describe()

    @property
    def selected_ids(self):
        return tuple(i for i in self._order if i in self._selected)

    @property
    def selection_visibility(self):
        visible = {target['id'] for target in self.targets}
        visible_count = sum(ident in visible for ident in self.selected_ids)
        return visible_count, len(self.selected_ids) - visible_count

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
        self.refresh_active_geometry()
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
        if not self._drag:
            self.refresh_active_geometry()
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
        return QRectF(self.handle_position.x(), self.handle_position.y(), A['circleSize'], A['circleSize'])

    def selected_runs(self):
        runs = []
        for i, target in enumerate(self.targets):
            if target['id'] in self._selected:
                if runs and runs[-1][-1] == i-1:
                    runs[-1].append(i)
                else:
                    runs.append([i])
        return runs

    def active_run(self):
        runs = self.selected_runs()
        return (next((run for run in runs if self._focus in run), None)
                or next((run for run in runs if any(self.targets[i]['id'] == self._anchor for i in run)), None)
                or (runs[0] if runs else []))

    def active_rect(self):
        if self._drag and not self._preview.isEmpty():
            return QRectF(self._preview)
        run = self.active_run()
        return self.run_rect(run) if run else self.handle_rect()

    def refresh_active_geometry(self):
        run = self.active_run()
        self._visual_mode = 'committed'
        self._free_center = None
        self._morph(self.run_rect(run) if run else self.handle_rect(), wrapped=bool(run))

    def edge_handles(self):
        handles = []
        active = self.active_run()
        for run in self.selected_runs():
            for index, side in ((run[0], 'start'), (run[-1], 'end')):
                r = (self.active_rect() if run == active and not self._drag
                     and self.animation.state() == QVariantAnimation.Running else self.run_rect(run))
                y = r.top() if side == 'start' else r.bottom()
                handles.append((QRectF(r.center().x()-A['edgeWidth']/2, y-A['edgeHeight']/2, A['edgeWidth'], A['edgeHeight']), run[0], run[-1], side))
        return handles

    def run_rect(self, run):
        rect = QRectF()
        for index in run:
            rect = rect.united(self.screen_rect(self.targets[index]['bounds']))
        return rect.adjusted(-A['paddingX'], -A['paddingY'], A['paddingX'], A['paddingY'])

    def _describe(self):
        focused = self.targets[self._focus].get('text', '') if 0 <= self._focus < len(self.targets) else 'No message'
        visible, retained = self.selection_visibility
        summary = f'{len(self.selected_ids)} selected; {visible} visible'
        if retained:
            summary += f'; {retained} temporarily offscreen and retained by Spellcursor'
        self.setAccessibleDescription(f'{summary}. Focus: {focused}. {self.toolTip()}')

    def _animate(self, value):
        rect = QRectF(value)
        if self._free_center is not None:
            rect.moveCenter(self._free_center)
        if self._visual_mode == 'drag':
            self._preview = rect
        else:
            self._committed_rect = rect
        elapsed = self.animation.currentTime()
        progress = 1.0 if self.reduced_motion else min(1, elapsed/A['morphMs'])
        amount = self._style_curve.valueForProgress(progress)
        self._radius = self._style_start[0]+(self._style_end[0]-self._style_start[0])*amount
        self._background_alpha = self._style_start[1]+(self._style_end[1]-self._style_start[1])*amount
        glyph_amount = self._style_curve.valueForProgress(min(1, elapsed/90)) if not self.reduced_motion else 1
        self._glyph_alpha = self._style_start[2]+(self._style_end[2]-self._style_start[2])*glyph_amount
        self.update()

    def _feedback_frame(self, value):
        self._feedback = value
        self.update()

    def _start_feedback(self, kind):
        self.feedback.stop()
        self._feedback_kind = kind
        self._feedback = 1.0
        if not self.reduced_motion:
            self.feedback.setDuration(A['catchMs'] if kind == 'catch' else A['closureMs'])
            self.feedback.start()

    def _morph(self, rect, *, wrapped=True):
        current = self._preview if self._visual_mode == 'drag' else self._committed_rect
        if current.isEmpty():
            current = self.handle_rect()
        end_style = (A['wrapRadius'], 0.0, 0.0) if wrapped else (A['circleSize']/2, 255.0, 1.0)
        if rect == current and end_style == (self._radius, self._background_alpha, self._glyph_alpha):
            return
        if (self._free_center is not None and self.animation.state() == QVariantAnimation.Running
                and self.animation.endValue().size() == rect.size() and self._style_end == end_style):
            self._preview.moveCenter(self._free_center)
            self.update()
            return
        self.animation.stop()
        self._style_start = (self._radius, self._background_alpha, self._glyph_alpha)
        self._style_end = end_style
        if self.reduced_motion:
            self._animate(rect)
        else:
            self.animation.setEasingCurve(self._style_curve if self._free_center is not None else self._morph_curve)
            self.animation.setStartValue(current)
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
        self.refresh_active_geometry()
        self._start_feedback('closure')
        self._describe()
        self.update()

    def _cancel(self):
        if self._drag:
            self._focus = self._drag['focus']
            self._anchor = self._drag['anchor']
            self._keyboard_focus = self._drag['keyboard_focus']
            self.handle_position = QPointF(self._drag['rest'])
            self.set_selected(self._drag['before'])
        self._drag = None
        self._clear_lost_grab()
        self.animation.stop()
        self.feedback.stop()
        self._feedback = 1.0
        self._hover = -1
        self._preview = QRectF()
        self.setCursor(Qt.OpenHandCursor)
        self.refresh_active_geometry()
        self.update()

    def event(self, event):
        # KWin may deactivate a Qt.Tool overlay when the pointer crosses into
        # another app. Keep an in-flight drag alive so its AT-SPI point probe can
        # recognize that app; pinned selection IDs remain committed throughout.
        cross_app_drag = bool(self._drag and self._drag['moved']
                              and event.type() == QEvent.WindowDeactivate)
        if event.type() == QEvent.UngrabMouse and not cross_app_drag and self._drag:
            # Qt can report the release before delivering mouseReleaseEvent.
            # Defer cancellation one event turn so a normal release can commit.
            drag = self._drag
            self._defer_lost_grab(drag)
        elif (event.type() == QEvent.WindowDeactivate and not cross_app_drag
              and self._drag and not QApplication.mouseButtons() & Qt.LeftButton):
            self._cancel()
        return super().event(event)

    def _defer_lost_grab(self, drag):
        self._lost_grab_drag = drag
        self._lost_grab_timer.start(0)

    def _clear_lost_grab(self):
        self._lost_grab_timer.stop()
        self._lost_grab_drag = None

    def _finish_lost_grab(self):
        drag, self._lost_grab_drag = self._lost_grab_drag, None
        self._cancel_lost_grab(drag)

    def _cancel_lost_grab(self, drag):
        grabber = QWidget.mouseGrabber()
        owns_grab = grabber is self or (grabber is not None and self.isAncestorOf(grabber))
        if self._drag is drag and drag is not None and (
                not QApplication.mouseButtons() & Qt.LeftButton or not owns_grab):
            self._cancel()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self._clear_lost_grab()
        previous_keyboard_focus = self._keyboard_focus
        self.setFocus()
        self._keyboard_focus = False
        edge = next((h for h in self.edge_handles() if h[0].contains(event.position())), None)
        self._hover = next((i for i,t in enumerate(self.targets) if len(self._selected) == 1 and t['id'] in self._selected), -1)
        self._drag = dict(before=self.selected_ids, edge=edge, modifiers=event.modifiers(), moved=False,
                          origin=QPointF(event.position()), focus=self._focus, anchor=self._anchor,
                          keyboard_focus=previous_keyboard_focus, rest=QPointF(self.handle_position))
        run = next((run for run in self.selected_runs() if self.run_rect(run).adjusted(-4,-4,4,4).contains(event.position())), None)
        self.animation.stop()
        self._visual_mode = 'drag'
        self._free_center = None
        self._preview = self.run_rect(run) if run else self.active_rect()
        if self._preview.isEmpty():
            self._preview = self.handle_rect()
        self._radius = A['wrapRadius'] if run else A['circleSize']/2
        self._background_alpha = 0.0 if run else 255.0
        self._glyph_alpha = 0.0 if run else 1.0
        self.setCursor(Qt.ClosedHandCursor)

    def _drag_index(self, point):
        if self._drag['edge'] and self.targets:
            nearest = min(range(len(self.targets)), key=lambda i:
                          abs(self.screen_rect(self.targets[i]['bounds']).center().y()-point.y()))
            if self.screen_rect(self.targets[nearest]['bounds']).adjusted(
                    -A['acquirePx'], -A['acquirePx'], A['acquirePx'], A['acquirePx']).contains(point):
                return nearest
            return -1
        if self._hover >= 0 and self.screen_rect(self.targets[self._hover]['bounds']).adjusted(-A['releasePx'],-A['releasePx'],A['releasePx'],A['releasePx']).contains(point):
            return self._hover
        return next((i for i,t in enumerate(self.targets)
                     if self.screen_rect(t['bounds']).adjusted(-A['acquirePx'],-A['acquirePx'],A['acquirePx'],A['acquirePx']).contains(point)), -1)

    def mouseMoveEvent(self, event):
        if not self._drag:
            return
        if not self._drag['moved'] and (event.position()-self._drag['origin']).manhattanLength() < QApplication.startDragDistance():
            return
        self._drag['moved'] = True
        index = self._drag_index(event.position())
        if index >= 0 and index != self._hover and not self._drag['edge']:
            self._start_feedback('catch')
        self._hover = index
        if index >= 0:
            self._focus = index
            if not self._drag['edge']:
                self._anchor = self.targets[index]['id']
            run = [index]
            if self._drag['edge']:
                _, start, end, side = self._drag['edge']
                fixed = end if side == 'start' else start
                run = range(min(fixed,index), max(fixed,index)+1)
            self._free_center = None
            self._morph(self.run_rect(run))
        else:
            self._free_center = QPointF(event.position())
            self._preview.moveCenter(self._free_center)
            radius = A['circleSize']/2
            self._morph(QRectF(event.position().x()-radius, event.position().y()-radius,
                               A['circleSize'], A['circleSize']), wrapped=False)

    def resize_run(self, start, end, side, index, before=None, *, move_cursor=True):
        old_run = {t['id'] for t in self.targets[start:end+1]}
        fixed = end if side == 'start' else start
        new_run = [t['id'] for t in self.targets[min(fixed, index):max(fixed, index)+1]]
        if move_cursor:
            self._focus = index
        self.set_selected([i for i in (self.selected_ids if before is None else before)
                           if i not in old_run]+new_run)
        self.refresh_active_geometry()
        self._start_feedback('closure')
        self._describe()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self._drag:
            return
        drag = self._drag
        index = self._drag_index(event.position()) if drag['moved'] else self._hit(event.position())
        self._drag = None
        self._clear_lost_grab()
        self.animation.stop()
        self._committed_rect = QRectF(self._preview)
        self._preview = QRectF()
        self._visual_mode = 'committed'
        self._free_center = None
        self.setCursor(Qt.OpenHandCursor)
        if index >= 0 and drag['edge']:
            _, start, end, side = drag['edge']
            self.resize_run(start, end, side, index, drag['before'])
        elif index >= 0:
            self._choose(index, Qt.NoModifier if drag['moved'] else drag['modifiers'])
        elif drag['moved']:
            self._focus = drag['focus']
            self._anchor = drag['anchor']
            self._keyboard_focus = drag['keyboard_focus']
            self.set_selected(drag['before'])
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
                self.refresh_active_geometry()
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
                    self.refresh_active_geometry()
                    self._describe()
                    self.update()
                    break
        else:
            super().keyPressEvent(event)

    def provisional_selection_ids(self):
        selected = set(self._selected)
        if self._drag and self._drag['moved']:
            selected = set()
            if self._hover >= 0:
                if self._drag['edge']:
                    _, start, end, side = self._drag['edge']
                    fixed = end if side == 'start' else start
                    old = {self.targets[i]['id'] for i in range(start,end+1)}
                    selected.update(i for i in self._drag['before'] if i not in old)
                    selected.update(self.targets[i]['id'] for i in range(min(fixed,self._hover),max(fixed,self._hover)+1))
                else:
                    selected.add(self.targets[self._hover]['id'])
        return selected

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.transparent_background:
            painter.fillRect(self.rect(), QColor('#10151c'))
        if not self.image.isNull():
            painter.drawImage(self.image_rect(), self.image)
        active = self.active_run()
        keep_selection_pin = bool(self._drag and self._drag['moved'] and self._hover < 0)
        for run in self.selected_runs() if self._drag else []:
            if keep_selection_pin:
                pin = QColor(A['accent'])
                pin.setAlpha(180)
                self._paint_border(painter, self.run_rect(run), pin)
                continue
            if self._drag and self._drag['moved']:
                if not self._drag['edge'] or run[0] == self._drag['edge'][1]:
                    continue
            if run != active or self._drag:
                self._paint_border(painter, self.run_rect(run), QColor(A['accent']))
        fill_ids = self.provisional_selection_ids()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(184,229,210,10))
        for target in self.targets:
            if target['id'] in fill_ids:
                painter.drawRoundedRect(self.screen_rect(target['bounds']),11,11)
        if not self._drag:
            for run in self.selected_runs():
                self._paint_border(painter, self.run_rect(run), QColor(A['committed']))
            if self.show_handle:
                self._paint_handle(painter, self.handle_rect())
        if self.hasFocus() and self._keyboard_focus and self._focus >= 0:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(184,229,210,136), 1, Qt.DashLine))
            painter.drawRoundedRect(self.screen_rect(self.targets[self._focus]['bounds']).adjusted(2,2,-2,-2), 11, 11)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#c4f2dc'))
        if not self._drag:
            for rect, *_ in self.edge_handles():
                painter.drawRoundedRect(QRectF(rect.center().x()-A['barWidth']/2, rect.center().y()-A['barHeight']/2, A['barWidth'], A['barHeight']), 2, 2)
        if not self._preview.isEmpty():
            rect = QRectF(self._preview)
            if self._feedback_kind == 'catch' and self._hover >= 0 and not self._drag['edge']:
                # CSS ease-out progress, peaking at the 40% keyframe.
                t = self.feedback.currentTime()/A['catchMs'] if not self.reduced_motion else 1
                fraction = self._ease_out.valueForProgress(min(1,t/.4)) if t <= .4 else 1-self._ease_out.valueForProgress(min(1,(t-.4)/.6))
                amount = (1-A['catchScale'])*fraction/2
                rect.adjust(rect.width()*amount,rect.height()*amount,-rect.width()*amount,-rect.height()*amount)
            self._paint_shape(painter, rect, QColor(A['provisional'] if self._hover >= 0 or self._drag['edge'] else A['accent']))
        elif self._feedback_kind == 'closure' and self._feedback < 1 and active:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(184,229,210,round(77*(1-self._feedback))), A['borderWidth']))
            amount = 8*self._feedback
            painter.drawRoundedRect(self.active_rect().adjusted(-amount,-amount,amount,amount),
                                    self._radius+amount,self._radius+amount)

    def _paint_shape(self, painter, rect, color):
        circle_amount = self._background_alpha/255
        if circle_amount:
            glow = QColor(A['accent'])
            glow.setAlpha(round(7*circle_amount))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(glow, 10))
            painter.drawRoundedRect(rect, self._radius, self._radius)
        self._paint_border(painter, rect, color, self._radius, glow_amount=1-circle_amount)
        background = QColor(A['circleBackground'])
        background.setAlpha(round(self._background_alpha))
        painter.setPen(Qt.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect.adjusted(1,1,-1,-1), self._radius, self._radius)
        glyph = QColor(A['glyph'])
        glyph.setAlpha(round(255*self._glyph_alpha))
        self._paint_wand(painter, rect, glyph)

    @staticmethod
    def _paint_handle(painter, rect):
        painter.setBrush(QColor(A['circleBackground']))
        painter.setPen(QPen(QColor(184,229,210,7), 10))
        painter.drawRoundedRect(rect, A['circleSize']/2, A['circleSize']/2)
        painter.setPen(QPen(QColor(A['accent']), A['borderWidth']))
        painter.drawRoundedRect(rect, A['circleSize']/2, A['circleSize']/2)
        WrapCanvas._paint_wand(painter, rect, QColor(A['glyph']))

    @staticmethod
    def _paint_wand(painter, rect, color):
        """Paint a restrained wand: tapered wood, a warm tip, and one glint."""
        if color.alpha() == 0:
            return
        painter.save()
        painter.setOpacity(painter.opacity() * color.alphaF())
        color = QColor(color)
        color.setAlpha(255)
        size = A['circleSize']
        diameter = min(size, rect.width(), rect.height())
        scale = diameter/size
        origin = rect.center() - QPointF(diameter/2, diameter/2)
        point = lambda x, y: origin + QPointF(x*scale, y*scale)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(A.get('wandShaft', color.name())))
        painter.drawPolygon([point(13.8, 31.6), point(13.2, 29.8), point(29.8, 13.2),
                             point(32.0, 12.8), point(31.6, 15.0), point(15.0, 31.6)])
        painter.setPen(QPen(QColor(A.get('wandHighlight', color.name())), .8*scale,
                            Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(point(15.2, 29.3), point(28.9, 15.6))
        painter.setPen(Qt.NoPen)
        tip = QColor(A.get('wandTip', A['glyph']))
        painter.setBrush(tip)
        painter.drawEllipse(point(32, 13.2), 1.7*scale, 1.7*scale)
        painter.setPen(QPen(tip, 1.2*scale, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(point(18.5, 27.5), point(20.5, 29.5))
        # One quiet four-ray glint near the tip reads as a wand without a
        # mascot-like starburst. Keep it as ordinary painter geometry for GPU-free hosts.
        painter.setBrush(color)
        painter.drawPolygon([point(37, 7), point(37.8, 9.2), point(40, 10),
                             point(37.8, 10.8), point(37, 13), point(36.2, 10.8),
                             point(34, 10), point(36.2, 9.2)])
        painter.restore()

    @staticmethod
    def _paint_border(painter, rect, color, radius=None, *, glow_amount=1):
        radius = A['wrapRadius'] if radius is None else radius
        painter.setBrush(Qt.NoBrush)
        for width, alpha in ((16,2),(12,3),(8,5),(6,11)):
            glow = QColor(A['accent'])
            glow.setAlpha(round(alpha*glow_amount))
            painter.setPen(QPen(glow, width))
            painter.drawRoundedRect(rect, radius, radius)
        painter.setPen(QPen(color, A['borderWidth']))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)
