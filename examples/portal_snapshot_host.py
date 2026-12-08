"""Explicit one-shot desktop snapshot review; never a continuous live overlay.

Run only when you intend to request screen capture from the desktop portal.
Launch itself does not request capture. Platform capability checks do not capture.
"""
import sys
from qtpy.QtWidgets import QApplication, QPushButton, QLabel
from snapshot_extension_host import SnapshotExtensionHost
from spellcursor.capture.screen_capture import CaptureSession, PortalScreenshotOperation


class PortalSnapshotHost(SnapshotExtensionHost):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Spellcursor · explicit desktop snapshot review")
        self.capture_id = "portal-snapshot"
        warning = QLabel("One screenshot, not a live stream. The portal may return the whole desktop, including surrounding private content. No capture on launch.")
        warning.setWordWrap(True)
        self.layout().insertWidget(0, warning)
        self.capture_button = QPushButton("Request desktop screenshot…")
        self.cancel_button = QPushButton("Cancel screenshot request")
        self.layout().insertWidget(1, self.capture_button)
        self.layout().insertWidget(2, self.cancel_button)
        self.session = CaptureSession(
            lambda result: PortalScreenshotOperation(result, parent=self),
            self.capture_changed,
        )
        self.capture_button.setEnabled(self.session.capability.implemented)
        self.cancel_button.setEnabled(False)
        self.capture_button.clicked.connect(lambda: self.session.request(user_initiated=True))
        self.cancel_button.clicked.connect(self.session.cancel)
        self.status.setText(self.session.capability.detail)

    def capture_changed(self, state):
        self.invalidate(None)
        # Empty QImage releases the previous displayed source as well as OCR.
        from qtpy.QtGui import QImage
        self.canvas.set_image(QImage())
        pending = state == "pending"
        self.capture_button.setEnabled(not pending and state != "closed" and self.session.capability.implemented)
        self.cancel_button.setEnabled(pending)
        self.open_button.setEnabled(not pending)
        if state == "ready":
            self.canvas.set_image(self.session.frame.image)
            self.capture_id = f"portal-snapshot-{self.session.frame.request_id}"
            self.recognize_button.setEnabled(self.canvas.crop is not None)
        self.status.setText(self.session.message)

    def open_image(self):
        # Retire portal pixels before switching provenance to a local file.
        self.session.cancel()
        self.capture_id = "offline-image"
        super().open_image()

    def closeEvent(self, event):
        self.session.close()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    host = PortalSnapshotHost()
    host.show()
    sys.exit(app.exec_())
