"""Offline host: real Spellcursor pixel zoom and Tesseract OCR, then a trusted extension.

No screen capture or desktop integration. Choose an image you intend to process.
The extension receives only separately approved selected OCR text, never pixels.
"""
from pathlib import Path
import sys
import os
import stat

from qtpy.QtCore import QByteArray, QBuffer, QIODevice, Qt
from qtpy.QtGui import QImageReader
from qtpy.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QLabel, QListWidget, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from spellcursor.extensions.isolated_worker import Approval, SELECTION_READ_TEXT, run_extension
from spellcursor.model import SpellcursorModel
from spellcursor.capture.ocr import TesseractOcr
from spellcursor.ui.widgets import SnapshotCanvas

EXTENSION = Path(__file__).resolve().parent / "extensions" / "read_selected_text.py"
MAX_IMAGE_PIXELS = 16_000_000
MAX_IMAGE_BYTES = 32 * 1024 * 1024


class SnapshotExtensionHost(QWidget):
    """Host-owned pixel and OCR UI; not an extension capability or sandbox."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Spellcursor extension starter · offline image")
        self.resize(900, 800)
        self.model = SpellcursorModel()
        self.capture_id = "offline-image"
        layout = QVBoxLayout(self)
        self.open_button = QPushButton("Open local image (no screen capture)")
        self.open_button.clicked.connect(self.open_image)
        layout.addWidget(self.open_button)
        self.zoom = QComboBox()
        self.zoom.addItems(["Fit", "150%", "200%", "300%"])
        self.zoom.setAccessibleName("Frozen image magnification")
        layout.addWidget(self.zoom)
        self.canvas = SnapshotCanvas()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.canvas)
        layout.addWidget(scroll, 2)
        self.zoom.currentIndexChanged.connect(lambda index: self.canvas.set_zoom((1, 1.5, 2, 3)[index]))
        self.recognize_button = QPushButton("Recognize selected pixels locally")
        self.recognize_button.setEnabled(False)
        self.recognize_button.clicked.connect(self.recognize)
        layout.addWidget(self.recognize_button)
        self.rows = QListWidget()
        self.rows.setSelectionMode(QListWidget.ExtendedSelection)
        self.rows.setAccessibleName("Review and select OCR rows to share")
        layout.addWidget(self.rows)
        self.run_button = QPushButton("Review and run trusted selected-text extension")
        self.run_button.clicked.connect(self.run_selected)
        layout.addWidget(self.run_button)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setAccessibleName("Extension result, plain text")
        layout.addWidget(self.result)
        self.status = QLabel("Open a local image, select pixels, recognize, then review rows.")
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.ocr = TesseractOcr(parent=self)
        self.canvas.crop_changed.connect(self.invalidate)
        self.ocr.recognized.connect(self.recognized)
        self.ocr.failed.connect(self.failed)

    def invalidate(self, crop):
        self.model.begin_recognition()
        self.ocr.cancel()
        self.rows.clear()
        self.result.clear()
        self.recognize_button.setEnabled(crop is not None)

    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an image for local OCR")
        if not path:
            return
        try:
            # Snapshot a bounded regular file before invoking any image decoder.
            # O_NONBLOCK prevents a named pipe from hanging before fstat rejects it on POSIX.
            flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
            descriptor = os.open(path, flags)
            with os.fdopen(descriptor, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("image must be a regular file")
                raw = stream.read(MAX_IMAGE_BYTES + 1)
            if len(raw) > MAX_IMAGE_BYTES:
                raise ValueError("image file exceeds 32 MiB")
            buffer = QBuffer()
            buffer.setData(QByteArray(raw))
            buffer.open(QIODevice.ReadOnly)
            reader = QImageReader(buffer)
            size = reader.size()
            if not size.isValid() or size.width() * size.height() > MAX_IMAGE_PIXELS:
                raise ValueError("image dimensions unavailable or exceed 16 million pixels")
            image = reader.read()
            if image.isNull():
                raise ValueError("image could not be decoded")
            # Invalidate even when a replacement has exactly the same crop size.
            self.invalidate(None)
            self.canvas.set_image(image)
            self.recognize_button.setEnabled(self.canvas.crop is not None)
            self.status.setText("Local image loaded. Zoom changes pixels, not OCR text size.")
        except (OSError, ValueError) as error:
            self.status.setText(f"Image load failed: {error}")

    def recognize(self):
        if self.canvas.crop is None:
            return
        self.invalidate(self.canvas.crop)
        generation = self.model.generation
        self.status.setText("Recognizing selected pixels locally with Tesseract…")
        self.ocr.recognize(self.canvas.selected_image(), self.capture_id,
                           self.canvas.crop, generation)

    def recognized(self, generation, rows):
        if not self.model.accept_recognition(generation, rows):
            return
        for row in rows:
            self.rows.addItem(row.text)
        self.status.setText(f"{len(rows)} OCR rows. Review and select only what you intend to share.")

    def failed(self, generation, message):
        if generation == self.model.generation:
            self.status.setText(message)

    def approve(self, review):
        dialog = QDialog(self)
        dialog.setWindowTitle("Review trusted Python execution")
        dialog.resize(760, 650)
        layout = QVBoxLayout(dialog)
        warning = QPlainTextEdit()
        warning.setReadOnly(True)
        warning.setPlainText(review.warning + "\n\nSHA-256: " + review.source_sha256
                             + "\nRequested: " + ", ".join(review.requested_capabilities)
                             + "\n\nExact source:\n" + review.source)
        layout.addWidget(warning)
        code = QCheckBox("I trust this source and approve unsandboxed Python for this run")
        selection = QCheckBox("Share only the OCR rows selected when I clicked Run")
        layout.addWidget(code)
        layout.addWidget(selection)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        code.toggled.connect(buttons.button(QDialogButtonBox.Ok).setEnabled)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.Accepted or not code.isChecked():
            return None
        return Approval(review.source_sha256, True,
                        frozenset({SELECTION_READ_TEXT}) if selection.isChecked() else frozenset())

    def run_selected(self):
        # Freeze the exact reviewed row selection before the modal consent UI.
        selected = sorted(self.rows.selectedIndexes(), key=lambda index: index.row())
        if not selected:
            self.status.setText("Select at least one reviewed OCR row first.")
            return
        text = "\n".join(self.rows.item(index.row()).text() for index in selected)
        self.result.clear()
        try:
            result = run_extension(EXTENSION, approve=self.approve,
                requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=lambda: text)
            self.result.setPlainText(result.text if result.status == "ok" else "")
            self.status.setText(f"Extension: {result.status}" + (f" ({result.error})" if result.error else ""))
        except (OSError, ValueError, RuntimeError) as error:
            self.status.setText(f"Extension failed: {type(error).__name__}")

    def closeEvent(self, event):
        self.model.begin_recognition()
        self.ocr.cancel()
        super().closeEvent(event)


def main():
    application = QApplication(sys.argv)
    host = SnapshotExtensionHost()
    host.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
