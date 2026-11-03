"""Small opt-in live magnifier. No desktop reads until Start + confirmation."""
import sys
from qtpy.QtCore import Qt, QRect, Signal
from qtpy.QtGui import QColor, QPainter, QPen
from qtpy.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QVBoxLayout,
                            QHBoxLayout, QMessageBox, QScrollArea)
from spellcursor.live_capture import LiveCaptureSource, create_live_source


class RegionPicker(QWidget):
    selected = Signal(object)

    def __init__(self, screen):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setGeometry(screen.geometry())
        self.origin = None
        self.region = QRect()
        self.setCursor(Qt.CrossCursor)
        self.setWindowTitle('Select live Spellcursor region • Escape cancels')

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 75))
        painter.setPen(QPen(QColor('#91e9ff'), 3))
        painter.drawRect(self.region)
        painter.setPen(Qt.white)
        painter.drawText(24, 36, 'Drag a region. No pixels are captured yet. Escape cancels.')

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.origin = event.pos()

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.region = QRect(self.origin, event.pos()).normalized().intersected(self.rect())
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.origin is not None:
            region = QRect(self.origin, event.pos()).normalized().intersected(self.rect())
            region.translate(self.geometry().topLeft())
            self.hide()
            self.selected.emit(region)
            self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()


class LiveSpellcursor(QWidget):
    closed = Signal()

    def __init__(self, *, source: LiveCaptureSource | None = None):
        super().__init__(None, Qt.WindowStaysOnTopHint)
        self.setWindowTitle('Spellcursor • LIVE X11 magnifier • stopped')
        self.resize(460, 360)
        self.region = QRect()
        self.picker = None
        self._closed = False
        layout = QVBoxLayout(self)
        self.notice = QLabel('Opt-in live X11 pixels, 5 fps. Anything visible in the selected area may appear here. No saving, OCR or upload.')
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        row = QHBoxLayout()
        self.choose = QPushButton('Choose area…')
        self.start_button = QPushButton('Start live…')
        self.stop_button = QPushButton('Stop / clear')
        for button in (self.choose, self.start_button, self.stop_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.status = QLabel('Stopped. Choose an area; selection alone does not start capture.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.scope = QLabel('No region selected')
        layout.addWidget(self.scope)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        scroll = QScrollArea()
        scroll.setWidget(self.preview)
        scroll.setWidgetResizable(False)
        layout.addWidget(scroll)
        self.stream = source if source is not None else create_live_source('x11-region', self)
        self.stream.frame.connect(self.show_frame)
        self.stream.stopped.connect(self.clear_frame)
        self.choose.clicked.connect(self.choose_area)
        self.start_button.clicked.connect(self.start_live)
        self.stop_button.clicked.connect(lambda: self.stream.stop())
        self.start_button.setEnabled(False)
        capability = self.stream.capability()
        if not capability.implemented:
            self.choose.setEnabled(False)
            self.status.setText(capability.detail)

    def choose_area(self):
        self.stream.stop()
        if self.picker is not None:
            return
        self.picker = RegionPicker(QApplication.screens()[0])
        self.picker.selected.connect(self.set_region)
        self.picker.destroyed.connect(self.picker_closed)
        self.hide()
        self.picker.show()
        self.picker.activateWindow()

    def picker_closed(self):
        self.picker = None
        if not self._closed:
            self.show()

    def set_region(self, region):
        self.region = QRect(region)
        self.scope.setText(f'Source: x={region.x()}, y={region.y()}, {region.width()} × {region.height()} px; 2× view')
        self.start_button.setEnabled(region.width() >= 16 and region.height() >= 16)

    def start_live(self):
        self.stream.stop()
        if self.region.isEmpty():
            return
        if self.source_overlaps_viewer(self.region):
            self.status.setText('Move this Spellcursor window outside the selected source area first.')
            return
        answer = QMessageBox.question(
            self, 'Allow live X11 pixels?',
            'Start reading the selected screen rectangle up to five times per second? '
            'There is no system permission picker. Private messages, passwords or anything '
            'else appearing in that rectangle can become visible in Spellcursor. '
            'Only the newest frame is retained in memory. Stop/clear or closing Spellcursor stops capture. '
            'Choose No if you do not want ongoing capture.',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes or self._closed:
            return
        if self.stream.start(self.region, explicitly_approved=True, blocked=self.blocked):
            self.start_button.setEnabled(False)
            self.status.setText('LIVE • 5 fps • Stop / clear ends capture')
            self.setWindowTitle('Spellcursor • LIVE X11 magnifier • CAPTURING')

    def blocked(self, region):
        return (self._closed or not self.isVisible() or self.isMinimized() or
                self.source_overlaps_viewer(region))

    def source_overlaps_viewer(self, region):
        return (not self.stream.excludes_overlay and
                self.frameGeometry().intersects(region))

    def show_frame(self, pixmap):
        if self._closed or not self.stream.is_active():
            return
        enlarged = pixmap.scaled(pixmap.width() * 2, pixmap.height() * 2,
                                 Qt.KeepAspectRatio, Qt.FastTransformation)
        self.preview.setPixmap(enlarged)
        self.preview.resize(enlarged.size())

    def clear_frame(self, reason):
        self.preview.clear()
        self.preview.resize(1, 1)
        self.status.setText(reason)
        self.setWindowTitle('Spellcursor • LIVE X11 magnifier • stopped')
        self.start_button.setEnabled(not self.region.isEmpty())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.stream.stop()
        else:
            super().keyPressEvent(event)

    def hideEvent(self, event):
        self.stream.stop('Hidden; capture stopped and pixels cleared')
        super().hideEvent(event)

    def closeEvent(self, event):
        if self._closed:
            event.accept()
            return
        self._closed = True
        self.stream.stop()
        if self.picker is not None:
            self.picker.close()
        event.accept()
        self.closed.emit()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    spellcursor = LiveSpellcursor()
    app.aboutToQuit.connect(spellcursor.stream.stop)
    spellcursor.closed.connect(app.quit)
    spellcursor.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())

