"""Named selection geometry for owned-widget capture and frozen review.

Target rectangles are always widget-local logical coordinates, not source
image pixels. Only floating overlays carry native/global geometry; embedded
reviews need neither a window ID nor a fabricated screen position.
"""
from dataclasses import dataclass

from qtpy.QtCore import QPoint, QRect
from qtpy.QtGui import QScreen
from qtpy.QtWidgets import QWidget


@dataclass(frozen=True, eq=False)
class NativeTargetGeometry:
    window_id: int
    screen: QScreen
    target_global_origin: QPoint
    selection_global_bounds: QRect

    def matches(self, other: "NativeTargetGeometry") -> bool:
        return (self.window_id == other.window_id
                and self.screen is other.screen
                and self.target_global_origin == other.target_global_origin
                and self.selection_global_bounds == other.selection_global_bounds)


@dataclass(frozen=True, eq=False)
class TargetSnapshot:
    target: QWidget
    target_local_bounds: QRect
    selection_local_bounds: QRect
    native: NativeTargetGeometry | None = None

    def matches(self, other: "TargetSnapshot") -> bool:
        """Preserve identity and geometry checks before delayed widget capture.

        Qt object identity matters independently of geometry. A native snapshot
        must never match an embedded one, even when their local bounds agree.
        Rectangle/point values are owned copies supplied by snapshot producers.
        """
        return (self.target is other.target
                and self.target_local_bounds == other.target_local_bounds
                and self.selection_local_bounds == other.selection_local_bounds
                and ((self.native is None and other.native is None)
                     or (self.native is not None and other.native is not None
                         and self.native.matches(other.native))))
