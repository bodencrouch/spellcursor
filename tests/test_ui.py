"""Synthetic pixels only: native event, clipboard and ownership regression checks."""
import os
import time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtCore import QObject, QPoint, Qt, Signal
from qtpy.QtGui import QAccessible, QFont, QImage, QPainter
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QMessageBox, QPushButton, QToolButton
from spellcursor.app import SpellcursorController
from spellcursor.model import PixelRect, RecognizedRow

APP = QApplication.instance() or QApplication([])


class Capture(QObject):
    image_ready = Signal(QImage)
    cancelled = Signal()
    failed = Signal(str)
    calls = 0

    def capture(self):
        self.calls += 1

    def cancel(self):
        self.cancelled.emit()


class Ocr(QObject):
    recognized = Signal(int, object)
    failed = Signal(int, str)
    cancelled = Signal(int)

    def cancel(self):
        pass

    def recognize(self, image, capture_id, crop, generation):
        self.job = (image, capture_id, crop, generation)


def make_window():
    window = SpellcursorController(Capture(), Ocr())
    window.show()
    image = QImage(800, 600, QImage.Format_RGB32)
    image.fill(Qt.white)
    window.set_snapshot(image)
    APP.processEvents()
    return window


def test_embedded_snapshot_close_does_not_quit_desktop(monkeypatch):
    calls = []
    monkeypatch.setattr(APP, 'quit', lambda: calls.append('quit'))
    window = SpellcursorController(Capture(), Ocr(), standalone=False)
    window.close()
    assert not calls


def test_move_handle_dispatches_native_request_on_press_without_capture(monkeypatch):
    window = SpellcursorController(Capture(), Ocr())
    window.show()
    APP.processEvents()
    calls = []
    monkeypatch.setattr(window.windowHandle(), "startSystemMove", lambda: calls.append("move") or False)
    grip = window.move_handle
    assert grip.isVisible() and grip.accessibleName() == "Move Spellcursor"
    QTest.mousePress(grip, Qt.LeftButton, pos=grip.rect().center())
    assert calls == ["move"]  # Dispatch only: offscreen cannot prove compositor movement.
    QTest.mouseMove(grip, grip.rect().center() + QPoint(24, 0))
    QTest.mouseRelease(grip, Qt.LeftButton, pos=grip.rect().center() + QPoint(24, 0))
    QTest.qWait(220)
    assert window.capture.calls == 0 and not window._capturing
    assert not window.windowFlags() & Qt.FramelessWindowHint
    dispose(window)


def test_controller_native_controls_are_named_focusable_and_keyboard_operable():
    window = SpellcursorController(Capture(), Ocr())
    window.show()
    APP.processEvents()
    controls = window.findChildren(QPushButton)
    assert {b.text() for b in controls} == {"Capture screen", "Open snapshot", "Collection (0)", "Clear", "Quit"}
    for control in controls:
        interface = QAccessible.queryAccessibleInterface(control)
        assert interface.role() == QAccessible.Button
        assert interface.text(QAccessible.Name) == control.text()
        assert control.focusPolicy() & Qt.TabFocus and control.isVisible()
    collection = window.collection_button
    collection.setFocus()
    QTest.keyClick(collection, Qt.Key_Space)
    assert window.review.isVisible() and window.review.tabs.currentIndex() == 1
    click(window, "Open snapshot")
    assert window.review.tabs.currentIndex() == 0
    click(window, "Capture screen")
    deadline = time.monotonic() + 2.0
    while window.capture.calls < 1 and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(0.01)
    assert window.capture.calls == 1
    window.capture.cancelled.emit()
    dispose(window)


def test_snapshot_stages_controls_and_keeps_collection_explicit():
    window = make_window()
    review = window.review
    assert review.tabs.currentIndex() == 0
    assert not review.recognition_panel.isVisible()
    assert not review.zoom.isVisible() and not review.coordinates["Left"].isVisible()
    for toggle, content in ((review.reading_toggle, review.zoom), (review.crop_toggle, review.coordinates["Left"])):
        assert isinstance(toggle, QToolButton) and toggle.focusPolicy() & Qt.TabFocus
        QTest.keyClick(toggle, Qt.Key_Space)
        APP.processEvents()
        assert toggle.isChecked() and content.isVisible()
        QTest.keyClick(toggle, Qt.Key_Space)
        APP.processEvents()
        assert not content.isVisible()
    supply_rows(window)
    assert review.recognition_panel.isVisible() and review.tabs.currentIndex() == 0
    review.rows.selectAll()
    click(review, "Add selected")
    assert review.tabs.currentIndex() == 0
    assert window.collection_button.text() == "Collection (3)"
    click(window, "Collection (3)")
    assert review.tabs.currentIndex() == 1
    supply_rows(window)
    assert review.tabs.currentIndex() == 1
    window.capture_screen()
    window.capture.image_ready.emit(QImage(800, 600, QImage.Format_RGB32))
    APP.processEvents()
    assert review.tabs.currentIndex() == 0 and review.isVisible()
    assert not review.recognition_panel.isVisible()
    dispose(window)


def dispose(window):
    window.clear()
    window.review.hide()
    window.hide()
    window.review.deleteLater()
    window.deleteLater()
    APP.processEvents()


def click(window, text):
    matches = [b for b in window.findChildren(QPushButton) if b.text() == text]
    assert len(matches) == 1
    assert matches[0].isVisible()
    QTest.mouseClick(matches[0], Qt.LeftButton)
    APP.processEvents()


def supply_rows(window):
    window.recognize()
    generation = window.ocr.job[-1]
    rows = [RecognizedRow(window.capture_id, i, text, PixelRect(30, 30+i*30, 180, 24))
            for i, text in enumerate(("First <row> & text", "Repeated", "Repeated"))]
    window.ocr.recognized.emit(generation, rows)
    APP.processEvents()
    return rows


def test_crop_mouse_resize_numeric_keyboard_and_source_pixels():
    window = make_window()
    canvas = window.review.canvas
    rect = canvas.image_rect()
    def point(x, y):
        return QPoint(round(rect.x()+x*rect.width()/800), round(rect.y()+y*rect.height()/600))
    QTest.mousePress(canvas, Qt.LeftButton, pos=point(100, 100))
    QTest.mouseMove(canvas, point(400, 300))
    QTest.mouseRelease(canvas, Qt.LeftButton, pos=point(400, 300))
    assert abs(canvas.crop.x-100) <= 2 and abs(canvas.crop.width-300) <= 2
    right = canvas.screen_rect(canvas.crop).right()
    center_y = canvas.screen_rect(canvas.crop).center().y()
    old_width = canvas.crop.width
    QTest.mousePress(canvas, Qt.LeftButton, pos=QPoint(round(right), round(center_y)))
    QTest.mouseMove(canvas, QPoint(round(right+30), round(center_y)))
    QTest.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(round(right+30), round(center_y)))
    assert canvas.crop.width > old_width
    QTest.mouseClick(window.review.crop_toggle, Qt.LeftButton)
    window.review.coordinates["Left"].setValue(50)
    QTest.keyClick(canvas, Qt.Key_Right, Qt.ShiftModifier)
    assert canvas.crop.x == 60
    crop = canvas.crop
    canvas.image.setDevicePixelRatio(2)
    assert canvas.selected_image().width() == crop.width
    canvas.resize(900, 600)
    mapped = canvas.source_point(canvas.screen_rect(crop).topLeft())
    assert mapped == (crop.x, crop.y)
    supply_rows(window)
    assert window.model.recognized_rows
    QTest.keyClick(canvas, Qt.Key_Right)
    assert not window.model.recognized_rows and window.review.rows.count() == 0
    assert window.review.recognition_panel.isVisible()  # Keep crop geometry stable during interaction.
    QTest.keyClick(canvas, Qt.Key_Escape)
    assert canvas.crop is None
    dispose(window)


def test_real_rows_modifiers_duplicates_edit_safety_clipboard(monkeypatch):
    window = make_window()
    supply_rows(window)
    rows = window.review.rows
    def row_click(index, modifiers=Qt.NoModifier):
        QTest.mouseClick(rows.viewport(), Qt.LeftButton, modifiers, rows.visualItemRect(rows.item(index)).center())
    row_click(0)
    row_click(2, Qt.ShiftModifier)
    assert window.model.selected_indices == (0, 1, 2)
    row_click(1, Qt.ControlModifier)
    assert window.model.selected_indices == (0, 2)
    click(window.review, "Add selected")
    assert len(window.model.collection) == 2
    click(window.review, "Add selected")
    assert len(window.model.collection) == 4
    click(window, "Collection (4)")
    window.review.entries.item(1).setSelected(True)
    click(window.review, "Remove selected entries")
    assert len(window.model.collection) == 3
    assert sum(entry.row.text == "Repeated" for entry in window.model.collection) == 1
    window.review.editor.setPlainText("Reviewed <script> & text")
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Cancel)
    click(window, "Open snapshot")
    click(window.review, "Add selected")
    assert window.model.export_text() == "Reviewed <script> & text"
    window.show_collection()
    click(window.review, "Copy text")
    assert APP.clipboard().text() == "Reviewed <script> & text"
    click(window.review, "Copy HTML")
    assert APP.clipboard().mimeData().html() == "<p>Reviewed &lt;script&gt; &amp; text</p>"
    assert APP.clipboard().mimeData().text() == "Reviewed <script> & text"
    click(window, "Open snapshot")
    click(window.review, "Copy image")
    copied = APP.clipboard().image()
    assert copied.size() == window.review.canvas.selected_image().size()
    assert copied.pixelColor(0, 0) == Qt.white
    window.clear()
    assert not window.model.collection and window.review.editor.toPlainText() == ""
    assert APP.clipboard().image().size() == copied.size()
    dispose(window)


def test_capture_restore_cancel_stale_results_and_pin_cleanup():
    window = make_window()
    supply_rows(window)
    window.review.rows.selectAll()
    window.add_selected()
    window.review.editor.setPlainText("Keep this review")
    window.pin_crop()
    assert window.pinned.isVisible()
    window.capture_screen()
    assert not window.isVisible() and not window.review.isVisible() and not window.pinned.isVisible()
    window.capture.cancelled.emit()
    assert window.isVisible() and window.review.isVisible() and window.pinned.isVisible()
    assert window.model.export_text() == "Keep this review"
    window.capture_screen()
    window.capture.failed.emit("Portal unavailable")
    assert window.isVisible() and window.model.export_text() == "Keep this review"
    window.recognize()
    generation = window.ocr.job[-1]
    window.capture_screen()
    window.clear()
    QTest.qWait(220)
    assert window.capture.calls == 0
    assert window.pinned is None and window.review.canvas.image.isNull()
    window.ocr.recognized.emit(generation, [RecognizedRow("late", 0, "stale", PixelRect(0, 0, 5, 5))])
    window.capture.image_ready.emit(QImage(10, 10, QImage.Format_RGB32))
    assert not window.model.recognized_rows and window.review.canvas.image.isNull()
    dispose(window)


def test_row_buttons_keyboard_narrow_layout_and_pin_close():
    window = make_window()
    supply_rows(window)
    rows = window.review.rows
    rows.setCurrentRow(0)
    QTest.keyClick(rows, Qt.Key_Down, Qt.ControlModifier)
    click(window.review, "Extend to focused row")
    assert window.model.selected_indices == (0, 1)
    click(window.review, "Toggle focused row")
    assert window.model.selected_indices == (0,)
    QTest.keyClick(rows, Qt.Key_Space)
    assert window.model.selected_indices == (0, 1)
    window.review.resize(540, 820)
    APP.processEvents()
    assert window.review.splitter.orientation() == Qt.Vertical
    click(window, "Collection (0)")
    for text in ("Copy text", "Copy HTML", "Clear collection"):
        control = next(b for b in window.review.findChildren(QPushButton) if b.text() == text)
        assert window.review.rect().contains(control.mapTo(window.review, control.rect().center()))
    window.pin_crop()
    window.pinned.close()
    APP.processEvents()
    assert window.pinned is None
    dispose(window)


def test_zoom_increases_rendered_source_and_strip_moves_without_pointer():
    window = make_window()
    canvas = window.review.canvas
    QTest.mouseClick(window.review.reading_toggle, Qt.LeftButton)
    APP.processEvents()
    fit = canvas.image_rect().width()
    widths = []
    for index in (1, 2, 3):
        window.review.zoom.setCurrentIndex(index)
        APP.processEvents()
        widths.append(canvas.image_rect().width())
    assert fit < widths[0] < widths[1] < widths[2]
    window.review.zoom.setCurrentIndex(0)
    APP.processEvents()
    assert abs(canvas.image_rect().width()-fit) < 3
    window.review.focus_check.setChecked(True)
    window.review.focus_position.setValue(75)
    assert canvas.focus_y == canvas.height() * .75
    canvas._drag = (1, 1, "", canvas.crop)
    canvas.set_image(canvas.image)
    assert canvas._drag is None
    dispose(window)


def test_generated_image_runs_real_ocr_through_review_and_export():
    from spellcursor.capture.ocr import TesseractOcr
    import time
    window = SpellcursorController(Capture(), TesseractOcr())
    image = QImage(1000, 180, QImage.Format_RGB32)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.setPen(Qt.black)
    painter.setFont(QFont("DejaVu Sans", 32))
    painter.drawText(40, 105, "Please bring notes to the meeting")
    painter.end()
    window.set_snapshot(image)
    window.recognize()
    deadline = time.monotonic() + 10
    while not window.model.recognized_rows and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(.01)
    assert any("meeting" in row.text for row in window.model.recognized_rows)
    window.review.rows.selectAll()
    window.add_selected()
    window.copy_text()
    assert "meeting" in APP.clipboard().text()
    dispose(window)


def test_escape_cancels_drawing_and_resizing_until_mouse_release():
    from spellcursor.ui.widgets import SnapshotCanvas
    canvas = SnapshotCanvas()
    canvas.resize(800, 600)
    canvas.set_image(QImage(800, 600, QImage.Format_RGB32))
    canvas.show()
    APP.processEvents()
    for crop, start in ((None, QPoint(100, 100)), (PixelRect(100, 100, 100, 100), QPoint(200, 150))):
        canvas.set_crop(crop)
        QTest.mousePress(canvas, Qt.LeftButton, pos=start)
        QTest.mouseMove(canvas, QPoint(250, 250))
        assert canvas.crop is not None
        QTest.keyClick(canvas, Qt.Key_Escape)
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(250, 250))
        assert canvas.crop is None and canvas._drag is None
    canvas.hide()
    canvas.deleteLater()


def test_overlapping_handles_resize_only_nearest_edge_per_axis():
    from spellcursor.ui.widgets import SnapshotCanvas
    canvas = SnapshotCanvas()
    canvas.resize(800, 600)
    canvas.set_image(QImage(800, 600, QImage.Format_RGB32))
    canvas.show()
    APP.processEvents()
    for crop, start, end, expected in (
        (PixelRect(100, 100, 10, 50), QPoint(110, 125), QPoint(150, 125), PixelRect(100, 100, 50, 50)),
        (PixelRect(100, 100, 50, 10), QPoint(125, 110), QPoint(125, 150), PixelRect(100, 100, 50, 50)),
        (PixelRect(100, 100, 10, 10), QPoint(105, 105), QPoint(80, 80), PixelRect(80, 80, 30, 30)),
    ):
        canvas.set_crop(crop)
        QTest.mousePress(canvas, Qt.LeftButton, pos=start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=end)
        assert canvas.crop == expected
    canvas.hide()
    canvas.deleteLater()
