# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Compliance-default checks for opt-in capture, app-agnostic bundling, and read-only scope."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtCore import QCoreApplication, QObject, QSettings, Signal
from qtpy.QtWidgets import QApplication

import spellcursor_extensions
from spellcursor.ui.desktop import DesktopSpellcursor
from spellcursor.storage.journal import Journal

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class _CountingSource(QObject):
    snapshot_ready = Signal(object)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.started = 0

    def start(self) -> None:
        self.started += 1

    def stop(self) -> None:
        pass

    def request_scroll(self, direction) -> None:
        pass


class _DummyProvider:
    key = "example-chat"
    display_name = "ExampleChat"
    source_name = "example-chat-accessibility"
    identity_name = "example-message-id"


def test_desktop_capture_is_paused_by_default(tmp_path) -> None:
    QSettings().remove("captureEnabled")
    journal = Journal(tmp_path / "optin.sqlite3")
    source = _CountingSource()
    surface = DesktopSpellcursor(journal=journal, source=source, provider=_DummyProvider())
    QCoreApplication.sendPostedEvents()
    APP.processEvents()
    assert not surface.running
    assert source.started == 0
    surface.close()
    journal.close()


def test_core_is_app_agnostic_and_read_only() -> None:
    assert spellcursor_extensions.DEFAULT_MESSAGE_ADAPTER is None
    assert spellcursor_extensions.bundled_message_adapters() == ()

    bundled_dirs = sorted(
        p.name for p in (ROOT / "src/spellcursor_extensions/bundled/extensions").iterdir() if p.is_dir()
    )
    assert bundled_dirs == ["spellcursor.accessibility"]

    src_stems = [p.stem for p in (ROOT / "src/spellcursor").rglob("*.py")]
    for forbidden_part in ("_input", "input_", "movement", "l_dbus"):
        assert not any(forbidden_part in stem for stem in src_stems), forbidden_part

    capture_src = (ROOT / "src/spellcursor/capture/portal.py").read_text(encoding="utf-8")
    assert 'f"spellcursor_{uuid.uuid4().hex}"' in capture_src
