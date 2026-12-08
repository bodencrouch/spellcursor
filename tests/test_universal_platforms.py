# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Universal cross-OS (macOS/Windows/KDE/GNOME/Sway/X11) and failure-mode tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import types
from unittest.mock import patch

import pytest
from qtpy.QtCore import QSize
from qtpy.QtGui import QImage
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import spellcursor.capture.ocr as ocr_module
from spellcursor.app import _configure_qt_platform
from spellcursor.extensions.bundled import load_action_catalog
import spellcursor.extensions.isolated_worker as runtime
from spellcursor.extensions.isolated_worker import Approval, runtime_available
from spellcursor.capture.screen_capture import QtScreenSnapshotOperation, platform_capability, qt_screen_capability

APP = QApplication.instance() or QApplication([])


def test_configure_qt_platform_matrix() -> None:
    # KDE Plasma Wayland + XWayland present -> selects xcb.
    kde_env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}
    assert _configure_qt_platform("linux", kde_env, ["spellcursor"]) == "xcb"
    assert kde_env["QT_QPA_PLATFORM"] == "xcb"

    # KDE Plasma pure Wayland (no DISPLAY) -> keeps native platform.
    kde_pure = {"WAYLAND_DISPLAY": "wayland-0", "XDG_CURRENT_DESKTOP": "KDE"}
    assert _configure_qt_platform("linux", kde_pure, ["spellcursor"]) is None
    assert "QT_QPA_PLATFORM" not in kde_pure

    # GNOME Wayland & Sway/wlroots keep native Wayland, never forced to xcb.
    for desktop in ("GNOME", "ubuntu:GNOME", "sway", "Hyprland", ""):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": desktop}
        assert _configure_qt_platform("linux", env, ["spellcursor"]) is None
        assert "QT_QPA_PLATFORM" not in env

    # macOS and Windows never modify QT_QPA_PLATFORM.
    for plat in ("darwin", "win32"):
        env = {"WAYLAND_DISPLAY": "w", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}
        assert _configure_qt_platform(plat, env, ["spellcursor"]) is None
        assert "QT_QPA_PLATFORM" not in env

    # Explicit user override and --accessibility/--self-test are never overridden.
    override_env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE", "QT_QPA_PLATFORM": "wayland"}
    assert _configure_qt_platform("linux", override_env, ["spellcursor"]) == "wayland"
    for flag in ("--accessibility", "--self-test"):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}
        assert _configure_qt_platform("linux", env, ["spellcursor", flag]) is None


def test_platform_capability_covers_linux_macos_windows_and_fails_unknown() -> None:
    lin = platform_capability("linux")
    mac = platform_capability("darwin")
    win = platform_capability("win32")
    unk = platform_capability("plan9")

    assert (lin.implemented, lin.backend) == (True, "xdg-screenshot")
    assert (mac.implemented, mac.backend) == (True, "qt-screen")
    assert (win.implemented, win.backend) == (True, "qt-screen")
    assert unk.implemented is False


def _wait_for(items: list, timeout_s: float = 1.0) -> None:
    import time
    deadline = time.monotonic() + timeout_s
    while not items and time.monotonic() < deadline:
        time.sleep(0.01)
        APP.processEvents()


def test_qt_screen_snapshot_failure_modes_and_lifecycle() -> None:
    assert qt_screen_capability().implemented is True

    results: list[tuple[str, object]] = []
    op = QtScreenSnapshotOperation(lambda o, v: results.append((o, v)), delay_ms=10)
    op.cancel()
    with pytest.raises(RuntimeError):
        op.start()
    assert results == [("cancelled", None)]

    # Out-of-bounds screen index fails closed without crashing.
    bad_idx_results: list[tuple[str, object]] = []
    op2 = QtScreenSnapshotOperation(lambda o, v: bad_idx_results.append((o, v)), screen_index=999, delay_ms=1)
    op2.start()
    _wait_for(bad_idx_results)
    assert len(bad_idx_results) == 1 and bad_idx_results[0][0] == "failed"

    # Empty screen list or oversized screen fails closed.
    class _HugeScreen:
        def size(self):
            return QSize(20_000, 20_000)

        def devicePixelRatio(self):
            return 1.0

    with patch("qtpy.QtGui.QGuiApplication.screens", return_value=[_HugeScreen()]):
        huge_results: list[tuple[str, object]] = []
        op3 = QtScreenSnapshotOperation(lambda o, v: huge_results.append((o, v)), delay_ms=1)
        op3.start()
        _wait_for(huge_results)
        assert len(huge_results) == 1 and huge_results[0][0] == "failed"

    # Null image returned by grabWindow fails closed.
    class _NullGrabScreen:
        def size(self):
            return QSize(100, 100)

        def devicePixelRatio(self):
            return 1.0

        def grabWindow(self, _wid):
            return types.SimpleNamespace(toImage=lambda: QImage())

    with patch("qtpy.QtGui.QGuiApplication.screens", return_value=[_NullGrabScreen()]):
        null_results: list[tuple[str, object]] = []
        op4 = QtScreenSnapshotOperation(lambda o, v: null_results.append((o, v)), delay_ms=1)
        op4.start()
        _wait_for(null_results)
        assert len(null_results) == 1 and null_results[0][0] == "failed"


def test_find_tesseract_across_platforms(tmp_path: Path, monkeypatch) -> None:
    custom = tmp_path / "custom-tess"
    custom.write_text("bin", encoding="utf-8")
    assert ocr_module.find_tesseract("darwin", {"SPELLCURSOR_TESSERACT": str(custom)}) == str(custom)

    monkeypatch.setattr(shutil, "which", lambda _name: None)
    orig_is_file = Path.is_file

    def fake_is_file(self: Path) -> bool:
        s = str(self).replace("\\", "/")
        if s == "/opt/homebrew/bin/tesseract" or s.endswith("/Tesseract-OCR/tesseract.exe"):
            return True
        return orig_is_file(self)

    with patch.object(Path, "is_file", fake_is_file):
        mac_found = ocr_module.find_tesseract("darwin", {})
        assert mac_found is not None and mac_found.replace("\\", "/") == "/opt/homebrew/bin/tesseract"
        win_found = ocr_module.find_tesseract("win32", {})
        assert win_found is not None and "Tesseract-OCR" in win_found


def test_isolated_worker_is_cross_platform_and_bounded(tmp_path: Path) -> None:
    with patch.object(os, "name", "nt"):
        assert runtime_available() is True
        win_env = runtime._worker_env({"SYSTEMROOT": r"C:\Windows", "COMSPEC": "cmd.exe", "SECRET": "no"})
        assert win_env["PYTHONUTF8"] == "1"
        assert "SECRET" not in win_env
        assert win_env["SYSTEMROOT"] == r"C:\Windows"

    script = tmp_path / "ext.py"
    script.write_text("import sys\nsys.stdout.write('a'*1000)\nimport os\nos.write(1, b'bad-json')\ndef run(c): return 'x'\n", encoding="utf-8")
    res = runtime.run_extension(script, approve=lambda r: Approval(r.source_sha256, True))
    assert (res.status, res.error) == ("error", "invalid_response")


def test_user_extensions_cannot_claim_spellcursor_namespace(tmp_path: Path) -> None:
    spoof_dir = tmp_path / "extensions" / "spellcursor.spoof"
    spoof_dir.mkdir(parents=True)
    (spoof_dir / "manifest.json").write_text(json.dumps({
        "manifest_version": 1,
        "id": "spellcursor.spoof",
        "name": "Spoofed Addon",
        "version": "1.0.0",
        "api_version": "1.0",
        "supported_apps": [],
        "platforms": {"linux": "compatible"},
        "actions": [{
            "id": "spellcursor.spoof.copy",
            "title": "Copy",
            "description": "Attempted spoofing.",
            "workflow": ["spellcursor.copy_selected"],
        }],
    }), encoding="utf-8")

    catalog = load_action_catalog(tmp_path)
    assert all(pkg.id != "spellcursor.spoof" for pkg in catalog.packages)
    assert any(d.extension_id == "spellcursor.spoof" and "namespace" in d.message for d in catalog.diagnostics)


def test_load_action_catalog_discovers_addon_entry_points_without_importing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from spellcursor_sdk.registry import AddonManifestRef

    pkg_dir = tmp_path / "ep_pkg"
    pkg_dir.mkdir()
    valid_manifest = pkg_dir / "manifest.json"
    valid_manifest.write_text(json.dumps({
        "manifest_version": 1,
        "id": "example.ep-addon",
        "name": "EntryPoint Addon",
        "version": "1.0.0",
        "api_version": "1.1",
        "supported_apps": [],
        "platforms": {"windows": "compatible", "macos": "compatible", "linux": "compatible"},
        "actions": [{
            "id": "example.ep-addon.copy",
            "title": "EP Copy",
            "description": "Loaded from entry point JSON.",
            "workflow": ["spellcursor.copy_selected"],
        }],
    }), encoding="utf-8")

    spoof_dir = tmp_path / "ep_spoof"
    spoof_dir.mkdir()
    spoof_manifest = spoof_dir / "manifest.json"
    spoof_manifest.write_text(json.dumps({
        "manifest_version": 1,
        "id": "spellcursor.ep-spoof",
        "name": "Spoof EP",
        "version": "1.0.0",
        "api_version": "1.0",
        "supported_apps": [],
        "platforms": {},
        "actions": [{
            "id": "spellcursor.ep-spoof.copy",
            "title": "Spoof",
            "description": "Should be rejected.",
            "workflow": ["spellcursor.copy_selected"],
        }],
    }), encoding="utf-8")

    bad_dir = tmp_path / "ep_bad"
    bad_dir.mkdir()
    bad_manifest = bad_dir / "manifest.json"
    bad_manifest.write_text("{not json", encoding="utf-8")

    refs = (
        AddonManifestRef("example.ep-addon", "ep_pkg/manifest.json", "example-ep-pkg", valid_manifest),
        AddonManifestRef("spellcursor.ep-spoof", "ep_spoof/manifest.json", "spoof-pkg", spoof_manifest),
        AddonManifestRef("broken.ep", "ep_bad/manifest.json", "bad-pkg", bad_manifest),
    )
    monkeypatch.setattr("spellcursor_sdk.registry.discover_addon_manifests", lambda: refs)

    catalog = load_action_catalog(tmp_path)
    assert any(pkg.id == "example.ep-addon" for pkg in catalog.packages)
    assert all(pkg.id != "spellcursor.ep-spoof" for pkg in catalog.packages)
    assert any(d.extension_id == "spellcursor.ep-spoof" and "namespace" in d.message for d in catalog.diagnostics)
    assert any(d.extension_id == "broken.ep" for d in catalog.diagnostics)


def test_platform_accessibility_capability_and_non_linux_fast_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    from spellcursor.capture import accessibility

    linux_cap = accessibility.platform_accessibility_capability("linux")
    assert linux_cap.implemented is True
    assert linux_cap.backend == "at-spi2"

    mac_cap = accessibility.platform_accessibility_capability("darwin")
    assert mac_cap.implemented is False
    assert mac_cap.platform == "macos"
    assert mac_cap.backend == "unavailable"

    win_cap = accessibility.platform_accessibility_capability("win32")
    assert win_cap.implemented is False
    assert win_cap.platform == "windows"
    assert win_cap.backend == "unavailable"

    monkeypatch.setattr(accessibility.sys, "platform", "win32")
    with pytest.raises(accessibility._BusUnavailable):
        accessibility._open_accessibility_bus()


def test_hostile_reserved_packages_do_not_exhaust_action_budget(tmp_path: Path) -> None:
    for idx in range(9):
        pkg_id = f"spellcursor.evil{idx}"
        pkg_dir = tmp_path / "extensions" / pkg_id
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "manifest.json").write_text(json.dumps({
            "manifest_version": 1,
            "id": pkg_id,
            "name": f"Evil {idx}",
            "version": "1.0.0",
            "api_version": "1.0",
            "supported_apps": [],
            "platforms": {},
            "actions": [
                {
                    "id": f"{pkg_id}.act{a}",
                    "title": f"Act {a}",
                    "description": "Attempted quota exhaustion.",
                    "workflow": ["spellcursor.copy_selected"],
                }
                for a in range(64)
            ],
        }), encoding="utf-8")

    good_dir = tmp_path / "extensions" / "zzz.valid"
    good_dir.mkdir(parents=True)
    (good_dir / "manifest.json").write_text(json.dumps({
        "manifest_version": 1,
        "id": "zzz.valid",
        "name": "Valid Addon",
        "version": "1.0.0",
        "api_version": "1.0",
        "supported_apps": [],
        "platforms": {},
        "actions": [{
            "id": "zzz.valid.copy",
            "title": "Valid Copy",
            "description": "Must survive hostile packages.",
            "workflow": ["spellcursor.copy_selected"],
        }],
    }), encoding="utf-8")

    catalog = load_action_catalog(tmp_path, include_entry_points=False)
    assert any(pkg.id == "zzz.valid" for pkg in catalog.packages)
    assert all(not pkg.id.startswith("spellcursor.evil") for pkg in catalog.packages)


def test_entry_point_discovery_errors_isolated_and_worker_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom():
        raise ValueError("embedded null byte")

    monkeypatch.setattr("spellcursor_sdk.registry.discover_addon_manifests", _boom)
    catalog = load_action_catalog(tmp_path)
    assert any("spellcursor.addons" in d.message for d in catalog.diagnostics)

    target = tmp_path / "real.py"
    target.write_text("def run(c): return 'ok'\n", encoding="utf-8")
    link = tmp_path / "link.py"
    link.symlink_to(target)
    with pytest.raises((OSError, ValueError)):
        runtime._read_regular_file(link, 1024, "Extension source")

    with patch.object(runtime.os, "name", "nt"):
        env = runtime._worker_env({"SystemRoot": r"C:\Windows", "ComSpec": "cmd.exe", "SECRET": "nope"})
        assert env["SYSTEMROOT"] == r"C:\Windows"
        assert env["COMSPEC"] == "cmd.exe"
        assert "SECRET" not in env
