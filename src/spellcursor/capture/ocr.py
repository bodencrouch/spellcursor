"""Non-blocking local OCR using Tesseract TSV output."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Mapping

from qtpy.QtCore import QCoreApplication, QObject, QProcess, QTimer, Signal
from qtpy.QtGui import QImage

from ..model import PixelRect, RecognizedRow


_RETIRED_READERS = set()


def find_tesseract(platform: str | None = None, env: Mapping[str, str] | None = None) -> str | None:
    """Locate the Tesseract executable across Linux, macOS, and Windows."""
    platform = sys.platform if platform is None else platform
    environ = os.environ if env is None else env
    override = environ.get("SPELLCURSOR_TESSERACT", "").strip()
    if override and Path(override).is_file():
        return override
    found = shutil.which("tesseract")
    if found:
        return found
    candidates: list[Path] = []
    if platform == "darwin":
        candidates.extend((
            Path("/opt/homebrew/bin/tesseract"),
            Path("/usr/local/bin/tesseract"),
        ))
    elif platform == "win32":
        local_app = environ.get("LOCALAPPDATA", "")
        candidates.extend((
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        ))
        if local_app:
            candidates.append(Path(local_app) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


class TesseractOcr(QObject):
    recognized = Signal(int, object)
    cancelled = Signal(int)
    failed = Signal(int, str)

    def __init__(self, *, language: str = "eng", minimum_confidence: float = 0,
                 timeout_ms: int = 30_000, parent=None) -> None:
        super().__init__(parent)
        self.language = language
        self.minimum_confidence = minimum_confidence
        self.timeout_ms = timeout_ms
        self._process: QProcess | None = None
        self._jobs = {}
        self._pending_cleanup = {}
        self._retired = False

    def recognize(self, image: QImage, capture_id: str, source_bounds: PixelRect, generation: int) -> None:
        if self._retired:
            return
        self.cancel()
        executable = find_tesseract()
        if executable is None:
            self.failed.emit(generation, "Text recognition unavailable: Tesseract was not found in PATH")
            return
        if image.isNull():
            self.failed.emit(generation, "Text recognition failed: the selected image is empty")
            return
        temporary = tempfile.TemporaryDirectory(prefix="spellcursor-ocr-")
        input_path = Path(temporary.name) / "selection.png"
        if not image.save(str(input_path), "PNG"):
            temporary.cleanup()
            self.failed.emit(generation, "Text recognition failed: could not prepare the selected image")
            return
        process = QProcess(self)
        self._process = process
        timer = QTimer(self, singleShot=True, interval=self.timeout_ms)
        self._jobs[process] = [temporary, generation, capture_id,
                               (source_bounds.x, source_bounds.y), False, timer]
        process.finished.connect(lambda code, status, job=process: self._finished(job, code, status))
        process.errorOccurred.connect(lambda error, job=process: self._process_error(job, error))
        timer.timeout.connect(lambda job=process: self._timed_out(job))
        process.start(executable, [str(input_path), "stdout", "-l", self.language, "tsv"])
        timer.start()

    def cancel(self) -> None:
        process = self._process
        if process is None:
            return
        job = self._jobs[process]
        job[4] = True
        self._process = None
        process.kill()
        job[5].stop()
        generation = job[1]
        self.cancelled.emit(generation)

    def retire(self) -> None:
        """Cancel and release after native processes stop, not with the UI parent.

        A killed QProcess can still emit error/finished asynchronously. Keep its
        reader alive through those callbacks and temporary-file disposal.
        """
        if self._retired:
            return
        self._retired = True
        self.setParent(None)
        _RETIRED_READERS.add(self)
        application = QCoreApplication.instance()
        if application is not None:
            application.aboutToQuit.connect(self.shutdown)
        self.cancel()
        self._retire_if_idle()

    def _retire_if_idle(self) -> None:
        if self._retired and not self._jobs and not self._pending_cleanup:
            _RETIRED_READERS.discard(self)
            self.deleteLater()

    def shutdown(self) -> None:
        """Drain cancellation during application shutdown while Qt still exists."""
        self.cancel()
        for process in list(self._jobs):
            process.kill()
            process.waitForFinished(1000)
            if process in self._jobs and process.state() == QProcess.NotRunning:
                self._cleanup(process)
        for key in list(self._pending_cleanup):
            self._dispose(key)

    def _finished(self, process: QProcess, exit_code: int, _status) -> None:
        job = self._jobs.get(process)
        if job is None:
            return
        stdout = bytes(process.readAllStandardOutput()).decode("utf-8", "replace")
        stderr = bytes(process.readAllStandardError()).decode("utf-8", "replace").strip()
        temporary, generation, capture_id, offset, terminal, timer = job
        timer.stop()
        self._cleanup(process)
        if terminal:
            return
        if process is self._process:
            self._process = None
        if exit_code:
            self.failed.emit(generation, f"Text recognition failed: {stderr or f'Tesseract exited with code {exit_code}'}")
            return
        rows = parse_tsv(stdout, capture_id, *offset, self.minimum_confidence)
        self.recognized.emit(generation, rows)

    def _process_error(self, process: QProcess, _error) -> None:
        job = self._jobs.get(process)
        if job is None or process.state() != QProcess.NotRunning:
            return
        if job[4]:
            # FailedToStart has no finished signal; cancellation must still
            # remove its input PNG, timer and process bookkeeping.
            if process is self._process:
                self._process = None
            self._cleanup(process)
            return
        job[4] = True
        generation = job[1]
        message = process.errorString()
        if process is self._process:
            self._process = None
        self._cleanup(process)
        self.failed.emit(generation, f"Text recognition failed: {message}")

    def _timed_out(self, process: QProcess) -> None:
        job = self._jobs.get(process)
        if job is None or job[4]:
            return
        job[4] = True
        process.kill()
        if process is self._process:
            self._process = None
        self.failed.emit(job[1], "Text recognition timed out")

    def _cleanup(self, process: QProcess) -> None:
        job = self._jobs.pop(process, None)
        if job is not None:
            job[5].stop()
            job[0].cleanup()
            key = id(process)
            self._pending_cleanup[key] = (process, job[5])
            QTimer.singleShot(0, lambda: self._dispose(key))

    def _dispose(self, key: int) -> None:
        objects = self._pending_cleanup.pop(key, None)
        if objects is None:
            return
        process, timer = objects
        process.finished.disconnect()
        process.errorOccurred.disconnect()
        timer.timeout.disconnect()
        process.deleteLater()
        timer.deleteLater()
        self._retire_if_idle()


def parse_tsv(tsv: str, capture_id: str, offset_x: int = 0, offset_y: int = 0,
              minimum_confidence: float = 0) -> tuple[RecognizedRow, ...]:
    lines: dict[tuple[int, int, int, int], list[tuple[str, int, int, int, int]]] = {}
    for raw in tsv.splitlines()[1:]:
        fields = raw.split("\t", 11)
        if len(fields) != 12:
            continue
        try:
            level, page, block, paragraph, line, _word = map(int, fields[:6])
            left, top, width, height = map(int, fields[6:10])
            confidence = float(fields[10])
        except ValueError:
            continue
        text = fields[11].strip()
        if level != 5 or not text or confidence < minimum_confidence or width <= 0 or height <= 0:
            continue
        lines.setdefault((page, block, paragraph, line), []).append((text, left, top, width, height))
    rows = []
    for row_id, words in enumerate(lines.values()):
        left = min(word[1] for word in words)
        top = min(word[2] for word in words)
        right = max(word[1] + word[3] for word in words)
        bottom = max(word[2] + word[4] for word in words)
        rows.append(RecognizedRow(capture_id, row_id, " ".join(word[0] for word in words),
                                  PixelRect(offset_x + left, offset_y + top, right - left, bottom - top)))
    return tuple(rows)
