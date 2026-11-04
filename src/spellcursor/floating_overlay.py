"""Native overlay with a synthetic QWidget-rendered OCR fixture.

The owned target is rendered with QWidget.grab(rect), never QScreen.grabWindow.
This exercises real overlay UI and OCR, not live screen/window capture. Native
window identity and geometry checks only guard stale target selections.
"""
from pathlib import Path
import sys
from qtpy.QtCore import Qt, QPoint, QRect, QTimer, QEvent
from qtpy.QtGui import QPainter, QPainterPath, QColor, QPen, QPixmap
from qtpy.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QFrame, QListWidget, QPlainTextEdit, QSizeGrip, QScrollArea)
from spellcursor.model import SpellcursorModel, PixelRect
from spellcursor.ocr import TesseractOcr
from .overlay_extension_host import OverlayExtensionHost
from .target_snapshot import NativeTargetGeometry, TargetSnapshot

STYLE = """
QWidget {color:#f2f5fa;font-family:'DejaVu Sans';font-size:12px;}
QFrame#pill, QWidget#popup {background:#17222f;border:1px solid #62798f;border-radius:12px;}
QPushButton {background:#273b4e;border:1px solid #566f86;border-radius:7px;padding:7px 12px;}
QPushButton:hover {background:#36566e;}
QPushButton:focus {border:2px solid #a5dcff;}
QPushButton:disabled {color:#8d9caa;background:#22303f;}
QPushButton#primary {background:#a6dcff;color:#102b40;border:0;}
QLabel {background:transparent;}
QListWidget,QPlainTextEdit {background:#101b26;border:1px solid #52667a;border-radius:6px;padding:7px;selection-background-color:#36678c;}
QListWidget::item {padding:6px;}
QCheckBox {background:#17222f;padding:5px;spacing:8px;}
QCheckBox::indicator {width:16px;height:16px;border:1px solid #b3c5d8;border-radius:3px;background:#17222f;}
QCheckBox::indicator:checked {background:#a6dcff;border:3px solid #497a9f;}
"""

class DragHandle(QLabel):
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.offset=event.globalPos()-self.window().pos()
    def mouseMoveEvent(self,event):
        if event.buttons() & Qt.LeftButton and hasattr(self,'offset'):
            self.window().move(event.globalPos()-self.offset)
    def mouseReleaseEvent(self,event):
        if hasattr(self,'offset'): del self.offset

class BenignTarget(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle('Harmless sample · target only')
        self.resize(900,300); self.move(220,280)
    def paintEvent(self,event):
        p=QPainter(self); p.fillRect(self.rect(),QColor('#f7fafc'))
        p.setPen(QColor('#142536')); f=p.font();f.setPixelSize(30);p.setFont(f)
        p.drawText(35,85,'Spellcursor cloud desktop validation')
        f.setPixelSize(24);p.setFont(f)
        p.drawText(35,140,'Only this harmless sample is shared.')
        f.setPixelSize(14);p.setFont(f);p.setPen(QColor('#547084'))
        p.drawText(35,245,'Synthetic local target. No accounts, messages or private content.')

class TargetScrim(QWidget):
    def __init__(self,spellcursor):
        super().__init__(None,Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput)
        self.spellcursor=spellcursor;self.setAttribute(Qt.WA_TranslucentBackground)
    def paintEvent(self,event):
        p=QPainter(self);area=QPainterPath();area.addRect(0,0,self.width(),self.height())
        r=self.spellcursor.region();r.moveTopLeft(self.mapFromGlobal(self.spellcursor.mapToGlobal(r.topLeft())))
        hole=QPainterPath();hole.addRoundedRect(float(r.x()),float(r.y()),float(r.width()),float(r.height()),10,10)
        p.fillPath(area.subtracted(hole),QColor(20,25,32,90))

class FloatingSpellcursor(OverlayExtensionHost):
    # Reuse exact-source consent and selected-text execution, not dashboard UI.
    def __init__(self,target):
        QWidget.__init__(self)
        self.target=target; self.model=SpellcursorModel(); self.capture_id='synthetic-target-window'
        self.setWindowTitle('Spellcursor · target-only overlay')
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE); self.resize(650,235); self.setMinimumSize(400,155)
        self.last_capture=None; self.capture_bounds=None; self.busy=False
        self._region_drag=None
        self.setMouseTracking(True)
        self._closed=False; self._pending_capture=None; self._capture_serial=0
        self.scrim=TargetScrim(self)
        root=QVBoxLayout(self);root.setContentsMargins(5,0,5,0);root.setSpacing(0)
        bar=QFrame();bar.setObjectName('pill');line=QHBoxLayout(bar);line.setContentsMargins(10,5,6,5);line.setSpacing(6)
        grip=DragHandle('⠿  Spellcursor');grip.setAccessibleName('Drag Spellcursor');grip.setToolTip('Drag to move the spellcursor over the harmless target')
        grip.setFocusPolicy(Qt.StrongFocus);grip.setToolTip('Arrow keys move; Shift moves 10 pixels; Ctrl+arrows resize.');grip.setCursor(Qt.SizeAllCursor);line.addWidget(grip);line.addStretch()
        self.recognize_button=QPushButton('Read');self.recognize_button.setObjectName('primary');self.recognize_button.clicked.connect(self.capture_target)
        line.addWidget(self.recognize_button)
        self.zoom_button=QPushButton('2×');self.zoom_button.setAccessibleName('Magnify captured target pixels');self.zoom_button.setEnabled(False);self.zoom_button.clicked.connect(self.show_zoom);line.addWidget(self.zoom_button)
        text=QPushButton('Text');text.clicked.connect(self.show_text);line.addWidget(text)
        close=QPushButton('×');close.setAccessibleName('Close Spellcursor');close.clicked.connect(self.close);line.addWidget(close)
        root.addWidget(bar,0,Qt.AlignLeft);root.addStretch(1)
        bottom=QHBoxLayout(); self.status=QLabel('Drag inside to move · drag a corner to resize · Read');self.status.setStyleSheet('background:#17222f;border-radius:6px;padding:4px 8px;')
        self.status.setTextFormat(Qt.PlainText);self.status.setMaximumWidth(570);bottom.addWidget(self.status);bottom.addStretch();bottom.addWidget(QSizeGrip(self));root.addLayout(bottom)
        self.popup=QWidget(self,Qt.Tool | Qt.FramelessWindowHint);self.popup.setObjectName('popup');self.popup.setWindowTitle('Spellcursor · selected text');self.popup.resize(390,330);self.popup.setStyleSheet('''QWidget#popup {background:white;border:1px solid #d5dce5;border-radius:18px;} QLabel {color:#263548;background:transparent;font-size:14px;} QPushButton {color:#214e78;background:#eaf1fa;border:1px solid #bdd0e4;border-radius:17px;padding:8px 14px;} QPushButton:disabled {color:#8995a1;background:#f1f4f8;} QListWidget,QPlainTextEdit {background:white;color:#263548;border:0;padding:7px;font-size:14px;selection-background-color:#c2ddf7;selection-color:#153450;} QListWidget::item {padding:8px;}''')
        out=QVBoxLayout(self.popup);out.setContentsMargins(16,16,16,16)
        title=QLabel('Selected text');title.setStyleSheet('font-size:16px;font-weight:600;');out.addWidget(title)
        dismiss=QPushButton('Close');dismiss.clicked.connect(self.popup.hide);out.addWidget(dismiss,0,Qt.AlignRight)
        self.rows=QListWidget();self.rows.setSelectionMode(QListWidget.ExtendedSelection);self.rows.setAccessibleName('Review and select OCR rows to share');out.addWidget(self.rows,1)
        self.selection_hint=QLabel('No text selected');out.addWidget(self.selection_hint)
        self.run_button=QPushButton('Review extension…');self.run_button.setEnabled(False);self.run_button.clicked.connect(self.run_selected);out.addWidget(self.run_button)
        self.result=QPlainTextEdit();self.result.setReadOnly(True);self.result.setMaximumHeight(85);self.result.setPlaceholderText('Selected-text result');self.result.setAccessibleName('Extension result, plain text');self.result.hide();self.result.textChanged.connect(lambda:self.result.setVisible(bool(self.result.toPlainText())));out.addWidget(self.result)
        copy=QPushButton('Copy selected text');copy.clicked.connect(self.copy_selected);out.addWidget(copy)
        self.zoom_popup=QWidget(self,Qt.Tool);self.zoom_popup.setWindowTitle('Spellcursor · magnified target');self.zoom_popup.setStyleSheet(STYLE)
        zoom_layout=QVBoxLayout(self.zoom_popup)
        self.zoom_scroll=QScrollArea();self.zoom_scroll.setWidgetResizable(False)
        self.zoom_scroll.setAccessibleName('Scroll magnified frozen pixels')
        self.zoom_pixels=QLabel();self.zoom_scroll.setWidget(self.zoom_pixels)
        zoom_layout.addWidget(self.zoom_scroll)
        self.rows.itemSelectionChanged.connect(self.selection_changed)
        self.ocr=TesseractOcr(parent=self);self.ocr.recognized.connect(self.recognized);self.ocr.failed.connect(self.failed)
        self.target.installEventFilter(self)
        self.target.destroyed.connect(self.target_destroyed)

    def target_destroyed(self, *args):
        self.target=None
        if not self._closed:self.close()

    def eventFilter(self, watched, event):
        if watched is getattr(self,'target',None) and hasattr(self,'ocr') and not getattr(self,'_closed',True):
            if event.type() in (QEvent.Move,QEvent.Resize,QEvent.Hide,QEvent.Close,QEvent.WinIdChange):
                self._region_drag=None;self.unsetCursor()
                self.invalidate_capture('Target changed · Read to refresh')
                self.scrim.hide()
                if event.type() in (QEvent.Move,QEvent.Resize):self.sync_scrim()
        return super().eventFilter(watched,event)

    def show_zoom(self):
        if self.last_capture is None or self.last_capture.isNull():return
        pixels=QPixmap.fromImage(self.last_capture)
        magnified=pixels.scaled(pixels.width()*2,pixels.height()*2,Qt.KeepAspectRatio,Qt.FastTransformation)
        self.zoom_pixels.setPixmap(magnified);self.zoom_pixels.resize(magnified.size())
        available=self.screen().availableGeometry()
        # Keep actual 2x source pixels; scroll instead of shrinking or allowing
        # their sizeHint to force the window beyond the current screen.
        width=max(1,available.width()-32);height=max(1,available.height()-64)
        self.zoom_popup.setMaximumSize(width,height)
        self.zoom_popup.resize(min(width,magnified.width()+48),min(height,magnified.height()+48))
        self.zoom_scroll.horizontalScrollBar().setValue(0)
        self.zoom_scroll.verticalScrollBar().setValue(0)
        self.zoom_popup.show()
        frame=self.zoom_popup.frameGeometry()
        x=max(available.left(),min(self.x(),available.right()-frame.width()+1))
        y=max(available.top(),min(self.y()+self.height()+10,available.bottom()-frame.height()+1))
        self.zoom_popup.move(x,y);self.zoom_popup.raise_()

    def copy_selected(self):
        indices=sorted(self.rows.selectedIndexes(),key=lambda i:i.row())
        if not indices:return
        QApplication.clipboard().setText('\n'.join(self.rows.item(i.row()).text() for i in indices))
        self.status.setText(f'{len(indices)} selected lines copied')

    def invalidate_capture(self, message=None, *, restore=True):
        """Retire every output and delayed operation associated with a region."""
        was_busy=self.busy
        self._capture_serial += 1
        self._pending_capture=None;self.capture_bounds=None;self.busy=False
        self.model.begin_recognition();self.ocr.cancel()
        self.rows.clear();self.result.clear();self.popup.hide()
        self.last_capture=None;self.zoom_pixels.clear();self.zoom_popup.hide()
        self.zoom_button.setEnabled(False);self.recognize_button.setEnabled(True)
        if message is not None:self.status.setText(message)
        if restore and was_busy and not self._closed:
            self.show();self.raise_()

    def moveEvent(self,event):
        changed = getattr(self,'_observed_position',event.pos()) != event.pos()
        self._observed_position=event.pos()
        if changed and hasattr(self,'ocr'):
            self.invalidate_capture('Position changed · Read to refresh')
        if hasattr(self,"scrim"):self.scrim.update()
        super().moveEvent(event)

    def resizeEvent(self,event):
        changed=getattr(self,'_observed_size',event.size()) != event.size()
        self._observed_size=event.size()
        if changed and hasattr(self,'ocr'):
            self.invalidate_capture('Selection resized · Read to refresh')
        if hasattr(self,'scrim'):self.scrim.update()
        super().resizeEvent(event)

    def region(self):
        return QRect(7,48,self.width()-14,max(1,self.height()-83))

    def region_hit(self, point):
        """Give the visible brackets generous hit targets without extra chrome."""
        r = self.region()
        for name, corner in (("nw", r.topLeft()), ("ne", r.topRight()),
                             ("sw", r.bottomLeft()), ("se", r.bottomRight())):
            if (point - corner).manhattanLength() <= 24:
                return name
        return "move" if r.contains(point) else None

    def mousePressEvent(self, event):
        hit = self.region_hit(event.pos())
        if event.button() == Qt.LeftButton and hit and not self.busy:
            self._region_drag = (hit, event.globalPos(), QRect(self.geometry()))
            self.setFocus(Qt.MouseFocusReason)
            event.accept()
            return
        super().mousePressEvent(event)

    def event(self, event):
        if event.type() in (QEvent.UngrabMouse, QEvent.WindowDeactivate, QEvent.Hide):
            # A lost grab or dismissed target must not leave a latent gesture.
            if getattr(self, "_region_drag", None) is not None:
                self._region_drag = None
                self.unsetCursor()
        return super().event(event)

    def mouseMoveEvent(self, event):
        if self._region_drag is not None and not event.buttons() & Qt.LeftButton:
            self._region_drag = None
        drag = self._region_drag
        if drag is not None and event.buttons() & Qt.LeftButton:
            hit, origin, initial = drag
            delta = event.globalPos() - origin
            rect = QRect(initial)
            if hit == "move":
                rect.translate(delta)
            else:
                # Clamp the moving edge, preserving the opposite corner even
                # when the pointer crosses it. Never invert the selection.
                if "w" in hit:
                    rect.setLeft(min(initial.left() + delta.x(),
                                     initial.right() - self.minimumWidth() + 1))
                if "e" in hit:
                    rect.setRight(max(initial.right() + delta.x(),
                                      initial.left() + self.minimumWidth() - 1))
                if "n" in hit:
                    rect.setTop(min(initial.top() + delta.y(),
                                    initial.bottom() - self.minimumHeight() + 1))
                if "s" in hit:
                    rect.setBottom(max(initial.bottom() + delta.y(),
                                       initial.top() + self.minimumHeight() - 1))
            self.setGeometry(rect)
            event.accept()
            return
        hit = self.region_hit(event.pos())
        cursor = {"nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor,
                  "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
                  "move": Qt.SizeAllCursor}.get(hit, Qt.ArrowCursor)
        self.setCursor(cursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._region_drag is not None:
            self._region_drag = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);r=self.region();n=23
        # Four white rounded corner brackets, not an enclosing rectangle.
        corners=[[(r.left(),r.top()+n),(r.left(),r.top()),(r.left()+n,r.top())],
                 [(r.right()-n,r.top()),(r.right(),r.top()),(r.right(),r.top()+n)],
                 [(r.left(),r.bottom()-n),(r.left(),r.bottom()),(r.left()+n,r.bottom())],
                 [(r.right()-n,r.bottom()),(r.right(),r.bottom()),(r.right(),r.bottom()-n)]]
        for color,width in [('#728394',6),('#ffffff',4)]:
            pen=QPen(QColor(color),width,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin);p.setPen(pen)
            for points in corners:
                p.drawLine(QPoint(*points[0]),QPoint(*points[1]));p.drawLine(QPoint(*points[1]),QPoint(*points[2]))

    def sync_scrim(self):
        if self._closed or self.busy or not self.isVisible():return
        try:
            if self.target is None or not self.target.isVisible():
                self.scrim.hide();return
            self.scrim.setGeometry(QRect(self.target.mapToGlobal(QPoint(0,0)),self.target.size()))
            self.scrim.show();self.scrim.update();self.raise_()
        except RuntimeError:
            # A queued callback may outlive the owned native widget.
            self.target_destroyed()

    def showEvent(self,event):
        super().showEvent(event)
        QTimer.singleShot(0,self.sync_scrim)

    def target_snapshot(self) -> TargetSnapshot | None:
        """Read existing native identity without creating/recreating a window."""
        target=self.target
        if target is None or not target.isVisible() or target.isMinimized():return None
        window_id=int(target.effectiveWinId())
        screen=target.screen()
        if not window_id or screen is None:return None
        origin=target.mapToGlobal(QPoint(0,0))
        source_rect=QRect(target.rect())
        spellcursor_rect=QRect(self.mapToGlobal(self.region().topLeft()),self.region().size())
        bounds=QRect(spellcursor_rect);bounds.translate(-origin)
        if bounds.isEmpty() or not source_rect.contains(bounds):return None
        return TargetSnapshot(
            target=target, target_local_bounds=source_rect, selection_local_bounds=bounds,
            native=NativeTargetGeometry(window_id=window_id, screen=screen,
                target_global_origin=origin, selection_global_bounds=spellcursor_rect))

    def capture_target(self):
        if self.busy or self._closed:return
        self.invalidate_capture(restore=False)
        try:snapshot=self.target_snapshot()
        except RuntimeError:snapshot=None
        if snapshot is None:
            self.status.setText('Keep the entire outline inside the visible sample target.');return
        serial=self._capture_serial
        self.capture_bounds=QRect(snapshot.selection_local_bounds);self.busy=True
        self._pending_capture=(serial,self.model.generation,snapshot)
        self.recognize_button.setEnabled(False)
        self.hide();self.scrim.hide();self.target.raise_()
        QTimer.singleShot(150,lambda:self.capture_now(serial))

    def grab_target(self,snapshot):
        return snapshot.target.grab(snapshot.selection_local_bounds)  # Render only our owned QWidget, not screen pixels.

    def capture_now(self,serial=None):
        pending=self._pending_capture
        if self._closed or not self.busy or pending is None:return
        expected,generation,snapshot=pending
        if serial is not None and serial != expected:return
        if expected != self._capture_serial or generation != self.model.generation:return
        try:
            current=self.target_snapshot()
            # Identity, display, target bounds and spellcursor screen position must all
            # still describe exactly the user's requested target-only rectangle.
            valid=current is not None and current.matches(snapshot)
            if not valid:
                self.invalidate_capture('Target or selection changed · Read again');return
            pixmap=self.grab_target(current)
            image=pixmap.toImage()
        except (RuntimeError,ValueError,OSError):
            self.invalidate_capture('Target-only capture unavailable.');return
        if image.isNull():
            self.invalidate_capture('Target-only capture unavailable.');return
        self._pending_capture=None;self.busy=False
        self.last_capture=image;self.zoom_button.setEnabled(True)
        self.recognize_button.setEnabled(True);self.show();self.raise_()
        self.status.setText('Reading target locally…')
        r=current.selection_local_bounds
        self.ocr.recognize(image,self.capture_id,PixelRect(r.x(),r.y(),image.width(),image.height()),generation)

    def failed(self,generation,message):
        if generation == self.model.generation:
            self.invalidate_capture(message)

    def recognized(self,generation,rows):
        if not self.model.accept_recognition(generation,rows):return
        self.rows.addItems([row.text for row in rows]);self.status.setText(f'{len(rows)} lines · Text to review')
        if rows:self.show_text()

    def show_text(self):
        screen=self.screen().availableGeometry();x=min(self.x()+self.width()+10,screen.right()-self.popup.width());y=min(self.y(),screen.bottom()-self.popup.height())
        self.popup.move(max(screen.left(),x),max(screen.top(),y));self.popup.show();self.popup.raise_()

    def closeEvent(self,event):
        self._region_drag=None
        self._closed=True;self.invalidate_capture(restore=False)
        self.popup.close();self.zoom_popup.close();self.scrim.close();event.accept()

    def keyPressEvent(self,event):
        steps={Qt.Key_Left:(-1,0),Qt.Key_Right:(1,0),Qt.Key_Up:(0,-1),Qt.Key_Down:(0,1)}
        if event.key() in steps:
            dx,dy=steps[event.key()];amount=10 if event.modifiers() & Qt.ShiftModifier else 1
            if event.modifiers() & Qt.ControlModifier:self.resize(self.width()+dx*amount,self.height()+dy*amount)
            else:self.move(self.x()+dx*amount,self.y()+dy*amount)
            event.accept();return
        if event.key()==Qt.Key_Escape:
            if self._region_drag is not None:
                initial=self._region_drag[2]
                self._region_drag=None;self.setGeometry(initial);self.unsetCursor()
                event.accept();return
            if self.popup.isVisible():self.popup.hide()
            else:self.close()
        else:super().keyPressEvent(event)


def main():
    app=QApplication(sys.argv);target=BenignTarget();target.show();spellcursor=FloatingSpellcursor(target)
    def place():
        origin=target.mapToGlobal(QPoint(16,-5));spellcursor.move(origin);spellcursor.show()
    QTimer.singleShot(150,place)
    return app.exec()

if __name__=='__main__':raise SystemExit(main())

