"""Frozen launch contracts. These do not claim a real PyInstaller build."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest
from spellcursor.extensions import isolated_worker as runtime
from qtpy.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/spellcursor_extensions/selected_text.py'


def frozen_layout(tmp_path, monkeypatch, executable=True):
    gui = tmp_path / 'usr/lib/spellcursor/spellcursor'
    gui.parent.mkdir(parents=True)
    gui.write_text('GUI fixture, never executed')
    exe = 'spellcursor-extension-worker.exe' if os.name == 'nt' else 'spellcursor-extension-worker'
    worker = gui.parent.parent / 'spellcursor-extension-worker' / exe
    worker.parent.mkdir()
    worker.write_text('Worker fixture, never executed')
    worker.chmod(0o700 if executable else 0o600)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(gui))
    return gui, worker


def test_source_launch_still_uses_isolated_python():
    assert runtime._worker_command() == [sys.executable, '-I', '-S',
        str(Path(runtime.__file__).with_name('_isolated_worker_main.py'))]


def test_frozen_uses_fixed_sibling_not_gui_or_path(tmp_path, monkeypatch):
    gui, worker = frozen_layout(tmp_path, monkeypatch)
    monkeypatch.setenv('SPELLCURSOR_PYTHON', '/untrusted/python')
    monkeypatch.setenv('PATH', '/untrusted')
    assert runtime._worker_command() == [str(worker)]
    assert runtime.runtime_available()


def test_missing_worker_fails_before_consent_and_data(tmp_path, monkeypatch):
    _, worker = frozen_layout(tmp_path, monkeypatch)
    worker.unlink()
    called = []
    with pytest.raises(RuntimeError, match='frozen builds'):
        runtime.run_extension(SOURCE, approve=lambda review: called.append('consent'),
            selected_text_provider=lambda: called.append('data'))
    assert not called
    assert not runtime.runtime_available()


@pytest.mark.skipif(os.name != 'posix', reason='Windows does not enforce POSIX executable mode bits')
def test_nonexecutable_worker_is_unavailable(tmp_path, monkeypatch):
    frozen_layout(tmp_path, monkeypatch, executable=False)
    assert not runtime.runtime_available()


def test_frozen_denial_never_launches_or_reads_data(tmp_path, monkeypatch):
    frozen_layout(tmp_path, monkeypatch)
    with patch.object(runtime.subprocess, 'Popen') as launch:
        result = runtime.run_extension(SOURCE, approve=lambda review: None,
            selected_text_provider=lambda: pytest.fail('data read before consent'))
    assert result.status == 'denied'
    launch.assert_not_called()


def test_frozen_launch_preserves_protocol_and_sanitized_environment(tmp_path, monkeypatch):
    actual_python = sys.executable
    actual_popen = subprocess.Popen
    source_worker = Path(runtime.__file__).with_name('_isolated_worker_main.py')
    _, worker = frozen_layout(tmp_path, monkeypatch)
    monkeypatch.setenv('_PYI_APPLICATION_HOME_DIR', '/wrong/gui/libraries')
    monkeypatch.setenv('LD_LIBRARY_PATH', '/wrong/gui/libraries')
    monkeypatch.setenv('PYTHONPATH', '/wrong/imports')
    launched = []
    def source_standin(command, **kwargs):
        # Only substitute execution in this contract test; the requested frozen
        # command and environment remain observable. No fake frozen-build claim.
        launched.append((command, kwargs))
        return actual_popen([actual_python, '-I', '-S', str(source_worker)], **kwargs)
    with patch.object(runtime.subprocess, 'Popen', source_standin):
        result = runtime.run_extension(SOURCE,
            approve=lambda r: runtime.Approval(r.source_sha256, True,
                frozenset({runtime.SELECTION_READ_TEXT})),
            requested_capabilities=(runtime.SELECTION_READ_TEXT,),
            selected_text_provider=lambda: 'Only synthetic approved text')
    assert result.status == 'ok'
    assert result.text == 'Only synthetic approved text'
    assert launched[0][0] == [str(worker)]
    env = launched[0][1]['env']
    assert env == runtime._worker_env()
    for blocked in ('LD_LIBRARY_PATH', '_PYI_APPLICATION_HOME_DIR', 'PYTHONPATH'):
        assert blocked not in env
    if os.name == 'posix':
        assert launched[0][1]['start_new_session'] is True
    else:
        assert 'creationflags' in launched[0][1]


def load_build_gate():
    spec = importlib.util.spec_from_file_location('verify_worker', ROOT / 'scripts/verify-frozen-worker.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_gate_protocol_with_source_worker():
    load_build_gate().verify_worker([sys.executable, '-I', '-S',
        str(Path(runtime.__file__).with_name('_isolated_worker_main.py'))], SOURCE, SOURCE)


def test_build_gate_rejects_changed_reviewable_source(tmp_path):
    changed = tmp_path / 'selected_text.py'
    changed.write_text('def run(context): return "different"')
    with patch('subprocess.run') as launch, pytest.raises(RuntimeError, match='differs'):
        load_build_gate().verify_worker(['never-execute'], changed, SOURCE)
    launch.assert_not_called()


def test_build_gate_rejects_failed_worker():
    with patch('subprocess.run', side_effect=subprocess.CalledProcessError(1, 'worker')):
        with pytest.raises(subprocess.CalledProcessError):
            load_build_gate().verify_worker(['worker'], SOURCE, SOURCE)


def test_build_gate_rejects_wrong_protocol():
    with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, b'{"status":"ok","text":"wrong"}', b'')):
        with pytest.raises(RuntimeError, match='unexpected'):
            load_build_gate().verify_worker(['worker'], SOURCE, SOURCE)


def test_frozen_action_available_only_with_worker_and_reviewable_source(tmp_path, monkeypatch):
    from spellcursor.ui.selected_text_action import SelectedTextAction
    frozen_layout(tmp_path, monkeypatch)
    panel = SelectedTextAction()
    panel.set_selection('synthetic')
    assert panel.run_button.isEnabled()
    assert panel._job is None  # Availability never executes extension code.
    panel.close()


def prepare_build(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('build_appimage', ROOT / 'scripts/build-appimage.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    build = tmp_path / 'build'
    appdir = build / 'Spellcursor.AppDir'
    for key, value in {'BUILD': build, 'APPDIR': appdir, 'DIST': appdir / 'usr/lib',
                       'OUTPUT': tmp_path / 'Spellcursor.AppImage', 'PYTHON': Path(sys.executable),
                       'APPIMAGETOOL': Path(sys.executable), 'TESSDATA': tmp_path, 'RUNTIME': None}.items():
        monkeypatch.setattr(module, key, value)
    calls = []
    def run(*args, env=None):
        calls.append(args)
        if 'PyInstaller' in args:
            name = args[args.index('--name') + 1]
            base = module.DIST / name
            base.mkdir(parents=True)
            (base / name).write_text('synthetic build artifact')
            if name == 'spellcursor':
                platforms = base / '_internal/PySide6/Qt/plugins/platforms'
                platforms.mkdir(parents=True)
                (platforms / 'libqoffscreen.so').write_text('fixture')
        elif any(str(appdir / 'spellcursor.png') == str(arg) or str(arg).endswith('spellcursor.svg') for arg in args):
            appdir.mkdir(parents=True, exist_ok=True)
            (appdir / 'spellcursor.png').write_bytes(b'PNG')
    return module, calls, run


def test_build_collects_exact_source_and_separate_worker_then_checks_before_packaging(tmp_path, monkeypatch):
    module, calls, run = prepare_build(tmp_path, monkeypatch)
    monkeypatch.setattr(module, 'run', run)
    module.main()
    builds = [args for args in calls if 'PyInstaller' in args]
    assert len(builds) == 2
    assert f'{ROOT / "src/spellcursor_extensions/selected_text.py"}:spellcursor_extensions' in builds[0]
    assert '--console' in builds[1]
    assert 'src/spellcursor/extensions/_isolated_worker_main.py' in builds[1]
    assert builds[0][builds[0].index('--workpath') + 1] != builds[1][builds[1].index('--workpath') + 1]
    gate = next(i for i, args in enumerate(calls) if 'scripts/verify-frozen-worker.py' in args)
    package = next(i for i, args in enumerate(calls) if '--appimage-extract-and-run' in args)
    assert gate < package
    doc_dir = module.APPDIR / 'usr/share/doc/spellcursor'
    for doc_name in ('LICENSE', 'NOTICE', 'TERMS.md', 'PRIVACY.md', 'SECURITY.md'):
        assert (doc_dir / doc_name).is_file()


def test_failed_build_gate_prevents_appimage_output(tmp_path, monkeypatch):
    module, calls, base_run = prepare_build(tmp_path, monkeypatch)
    def run(*args, env=None):
        base_run(*args, env=env)
        if 'scripts/verify-frozen-worker.py' in args:
            raise RuntimeError('Worker smoke check failed')
    monkeypatch.setattr(module, 'run', run)
    with pytest.raises(RuntimeError, match='smoke check failed'):
        module.main()
    assert not any('--appimage-extract-and-run' in args for args in calls)


def test_missing_reviewable_source_disables_packaged_action(tmp_path, monkeypatch):
    import spellcursor.ui.selected_text_action as action
    frozen_layout(tmp_path, monkeypatch)
    monkeypatch.setattr(action, 'BUNDLED_SOURCE', tmp_path / 'missing-source.py')
    panel = action.SelectedTextAction()
    panel.set_selection('synthetic')
    assert not panel.run_button.isEnabled()
    panel.run_selected()
    assert panel._job is None
    panel.close()


def test_build_can_pin_appimage_runtime_and_configure_language_data(tmp_path, monkeypatch):
    module, calls, run = prepare_build(tmp_path, monkeypatch)
    runtime = tmp_path / "runtime-x86_64"
    runtime.write_bytes(b"fixture")
    monkeypatch.setattr(module, "RUNTIME", str(runtime))
    monkeypatch.setattr(module, "run", run)
    module.main()
    package = next(args for args in calls if "--appimage-extract-and-run" in args)
    assert package[package.index("--runtime-file") + 1] == str(runtime)
    gui = next(args for args in calls if "PyInstaller" in args)
    assert str(tmp_path) + ":tessdata" in gui


def load_atspi_hook(monkeypatch, available):
    import runpy
    import types
    from unittest.mock import Mock
    for name in ('PyInstaller', 'PyInstaller.utils', 'PyInstaller.utils.hooks',
                 'PyInstaller.utils.hooks.gi'):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    info = Mock(available=available)
    info.collect_typelib_data.return_value = (['library'], ['typelib'], ['gi.repository.GObject'])
    factory = Mock(return_value=info)
    sys.modules['PyInstaller.utils.hooks.gi'].GiModuleInfo = factory
    hook = runpy.run_path(str(ROOT / 'packaging/hooks/hook-gi.repository.Atspi.py'))
    return hook['hook'], factory


def test_atspi_hook_collects_library_typelib_and_dependencies(monkeypatch):
    from unittest.mock import Mock
    hook, factory = load_atspi_hook(monkeypatch, True)
    api = Mock()
    hook(api)
    factory.assert_called_once_with('Atspi', '2.0')
    api.add_binaries.assert_called_once_with(['library'])
    api.add_datas.assert_called_once_with(['typelib'])
    api.add_imports.assert_called_once_with('gi.repository.GObject')


def test_atspi_hook_fails_closed_when_namespace_unavailable(monkeypatch):
    from unittest.mock import Mock
    hook, factory = load_atspi_hook(monkeypatch, False)
    with pytest.raises(RuntimeError, match='typelib unavailable'):
        hook(Mock())
    factory.return_value.collect_typelib_data.assert_not_called()


def test_atspi_pre_hook_marks_dynamic_runtime_module():
    import runpy
    from unittest.mock import Mock
    hook = runpy.run_path(str(ROOT / 'packaging/hooks/pre_safe_import_module/hook-gi.repository.Atspi.py'))
    api = Mock(module_name='gi.repository.Atspi')
    hook['pre_safe_import_module'](api)
    api.add_runtime_module.assert_called_once_with('gi.repository.Atspi')
