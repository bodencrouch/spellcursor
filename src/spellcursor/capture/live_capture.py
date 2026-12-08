"""Backend-neutral boundary for explicitly selected live capture sources.

Construction and capability inspection must never read screen pixels. A source
may start only after per-run approval; stop must retire capture and notify the
host to discard displayed pixels. No backend is an automatic fallback.

Methods and signal delivery belong on the GUI thread. `frame` carries a Qt
QPixmap containing only the current approved region; `stopped` carries a reason.
Backends must invalidate pending frames on stop/restart, including queued work,
so an old run can never emit into a newer active run. Source injection is for
trusted host adapters, not executable extension packages or a capture grant.
"""
from __future__ import annotations

from typing import Any, Callable, Protocol

from spellcursor.capture.screen_capture import CaptureCapability


class LiveSignal(Protocol):
    def connect(self, callback: Callable[..., None]) -> Any: ...


class LiveCaptureSource(Protocol):
    frame: LiveSignal
    stopped: LiveSignal
    # True only if this backend can exclude the Spellcursor viewer from capture while
    # it overlaps the source. Always-on-top/transparency alone do not suffice.
    excludes_overlay: bool

    def capability(self) -> CaptureCapability: ...
    def is_active(self) -> bool: ...
    def start(self, region: Any, *, explicitly_approved: bool = False,
              blocked: Callable[[Any], bool] | None = None) -> bool: ...
    def stop(self, reason: str = 'Stopped; pixels cleared') -> None: ...


def create_live_source(backend: str, parent: Any = None) -> LiveCaptureSource:
    """Resolve an explicit backend without capture or a fallback selection."""
    if backend == 'x11-window':
        from spellcursor.capture.live_window_x11 import LiveX11Window
        return LiveX11Window(parent)
    if backend != 'x11-region':
        raise ValueError(f'Live capture backend is not implemented: {backend}')
    from spellcursor.capture.live_x11 import LiveX11Region
    return LiveX11Region(parent)
