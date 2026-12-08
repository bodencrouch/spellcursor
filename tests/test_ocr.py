import shutil
import time

from qtpy.QtCore import QCoreApplication
from qtpy.QtGui import QColor, QFont, QImage, QPainter
from qtpy.QtWidgets import QApplication

from spellcursor.model import PixelRect
from spellcursor.capture.ocr import TesseractOcr, parse_tsv

APP = QApplication.instance() or QApplication([])


def wait_until(predicate, timeout=10):
    app = QCoreApplication.instance() or QCoreApplication([])
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert predicate()


def test_tsv_is_conservative_groups_lines_preserves_tabs_and_offsets() -> None:
    tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    tsv += "5\t1\t1\t1\t1\t1\t3\t4\t10\t8\t96\tHello\n"
    tsv += "5\t1\t1\t1\t1\t2\t15\t4\t12\t8\t88\twide\ttext\n"
    tsv += "5\t1\t1\t1\t2\t1\t2\t20\t8\t7\t4\tignored\n"
    tsv += "5\tbad row\n5\t1\t1\t1\t3\t1\t2\t30\t8\t7\t99\t   \n"
    rows = parse_tsv(tsv, "capture", 100, 200, minimum_confidence=50)
    assert [(row.text, row.source_bounds) for row in rows] == [
        ("Hello wide\ttext", PixelRect(103, 204, 24, 8))
    ]


def test_missing_tesseract_has_useful_error(monkeypatch) -> None:
    import spellcursor.capture.ocr as ocr_module
    monkeypatch.setattr(ocr_module, "find_tesseract", lambda *_args, **_kwargs: None)
    service = TesseractOcr()
    errors = []
    service.failed.connect(lambda generation, message: errors.append((generation, message)))
    service.recognize(QImage(2, 2, QImage.Format_RGB32), "c", PixelRect(0, 0, 2, 2), 7)
    assert errors == [(7, "Text recognition unavailable: Tesseract was not found in PATH")]


def test_real_tesseract_round_trip_and_private_temp_cleanup() -> None:
    image = QImage(1100, 180, QImage.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(QColor("black"))
    painter.setFont(QFont("DejaVu Sans", 60, QFont.Bold))
    painter.drawText(20, 115, "SPELLCURSOR TEST")
    painter.end()

    service = TesseractOcr()
    results = []
    errors = []
    service.recognized.connect(lambda generation, rows: results.append((generation, rows)))
    service.failed.connect(lambda generation, message: errors.append((generation, message)))
    service.recognize(image, "known", PixelRect(11, 13, 1100, 180), 4)
    temp_path = next(iter(service._jobs.values()))[0].name
    wait_until(lambda: results or errors)
    assert not errors
    assert results[0][0] == 4
    assert "SPELLCURSOR TEST" in " ".join(row.text for row in results[0][1]).upper()
    assert all(row.source_bounds.x >= 11 and row.source_bounds.y >= 13 for row in results[0][1])
    assert not __import__("os").path.exists(temp_path)


def test_failing_tesseract_reports_error_and_cleans_temp() -> None:
    image = QImage(20, 20, QImage.Format_RGB32)
    image.fill(QColor("white"))
    service = TesseractOcr(language="spellcursor-language-that-does-not-exist")
    errors = []
    service.failed.connect(lambda generation, message: errors.append((generation, message)))
    service.recognize(image, "bad-language", PixelRect(0, 0, 20, 20), 9)
    temp_path = next(iter(service._jobs.values()))[0].name
    wait_until(lambda: bool(errors))
    assert errors[0][0] == 9
    assert errors[0][1].startswith("Text recognition failed:")
    assert not __import__("os").path.exists(temp_path)


def test_finished_qt_jobs_are_released_after_callback() -> None:
    image = QImage(20, 20, QImage.Format_RGB32)
    image.fill(QColor("white"))
    service = TesseractOcr(language="spellcursor-language-that-does-not-exist")
    errors = []
    service.failed.connect(lambda *_args: errors.append(True))
    service.recognize(image, "one", PixelRect(0, 0, 20, 20), 1)
    wait_until(lambda: bool(errors))
    wait_until(lambda: not service._pending_cleanup)
    APP.sendPostedEvents()
    assert not service._jobs
    assert not service._pending_cleanup
