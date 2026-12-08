"""Opt-in X11 region stream. Import/construction never capture screen pixels."""
from qtpy.QtCore import QObject, QRect, QTimer, Signal
from qtpy.QtGui import QGuiApplication
from spellcursor.capture.screen_capture import CaptureCapability, x11_capability


class LiveX11Region(QObject):
    excludes_overlay = False
    frame = Signal(object)
    stopped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setInterval(200)  # Maximum five synchronous grabs per second.
        self.timer.timeout.connect(self._tick)
        self.region = QRect()
        self.screen = None
        self.blocked = None

    def capability(self):
        eligibility = x11_capability()
        return CaptureCapability(
            'x11-region', eligibility.implemented, 'selected-screen-rectangle',
            'Explicit live X11 region capture, up to 5 fps, without a system picker. '
            'The viewer cannot overlap its source.' if eligibility.implemented
            else eligibility.detail,
            continuous=True, desktop_coordinates=True,
        )

    def is_active(self):
        return self.timer.isActive()

    def start(self, region, *, explicitly_approved=False, blocked=None):
        self.stop('Stopped')
        if not explicitly_approved:
            return False
        capability = self.capability()
        if not capability.implemented:
            self.stopped.emit(capability.detail)
            return False
        screen = QGuiApplication.screens()[0]
        # Restrict initial implementation to unscaled pixels rather than guess.
        if screen.devicePixelRatio() != 1:
            self.stopped.emit('Live mode currently requires 100% screen scale.')
            return False
        region = QRect(region)
        if (region.width() < 16 or region.height() < 16 or
                region.width() * region.height() > 2_000_000 or
                not screen.geometry().contains(region)):
            self.stopped.emit('Choose a 16px or larger region inside one screen (maximum 2 megapixels).')
            return False
        self.region, self.screen, self.blocked = region, screen, blocked
        self.geometry = QRect(screen.geometry())
        self.timer.start()  # No immediate grab: allow the consent dialog to vanish.
        return True

    def stop(self, reason='Stopped; pixels cleared'):
        self.timer.stop()
        self.screen = None
        self.region = QRect()
        self.blocked = None
        self.stopped.emit(reason)

    def _tick(self):
        if not self.timer.isActive():
            return
        try:
            capability = self.capability()
            screens = QGuiApplication.screens()
            if (not capability.implemented or len(screens) != 1 or
                    screens[0] is not self.screen or
                    self.screen.geometry() != self.geometry or
                    self.screen.devicePixelRatio() != 1):
                self.stop('Display changed; select a region and approve again.')
                return
            if self.blocked and self.blocked(self.region):
                self.stop('Spellcursor overlaps the source or is hidden. Move it aside, then Start again.')
                return
            local = self.region.translated(-self.geometry.topLeft())
            # Root-window REGION capture, not a full-desktop image then a crop.
            pixmap = self.screen.grabWindow(0, local.x(), local.y(), local.width(), local.height())
            if pixmap.isNull():
                self.stop('X11 returned no pixels; live capture stopped.')
                return
            self.frame.emit(pixmap)
        except (RuntimeError, ValueError) as error:
            self.stop('Live capture stopped: ' + str(error))

