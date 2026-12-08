import hashlib
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from spellcursor.extensions.isolated_worker import (
    Approval, MAX_RESULT_BYTES, MAX_SELECTION_BYTES, MAX_SOURCE_BYTES,
    SELECTION_READ_TEXT, TRUST_WARNING, run_extension,
)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.source = Path(self.directory.name) / "extension.py"

    def write(self, source):
        self.source.write_text(source, encoding="utf-8")

    def approve(self, request):
        self.assertEqual(request.warning, TRUST_WARNING)
        self.assertEqual(request.api_version, "0.1")
        self.assertEqual(request.source_sha256, hashlib.sha256(request.source.encode()).hexdigest())
        return Approval(request.source_sha256, True, frozenset(request.requested_capabilities))

    def run_code(self, source, **kwargs):
        self.write(source)
        return run_extension(self.source, approve=self.approve, **kwargs)

    def test_explicit_approval_runs_and_returns_plain_text(self):
        result = self.run_code("def run(context): return '<script>not executable</script>'")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.text, "<script>not executable</script>")

    def test_no_approval_means_no_import_or_data_access(self):
        marker = Path(self.directory.name) / "executed"
        self.write(f"open({str(marker)!r}, 'w').write('bad')\ndef run(context): return 'bad'")
        provider = Mock(return_value="private")
        for answer in (None, True, Approval("wrong", True), Approval("wrong", False)):
            with self.subTest(answer=answer):
                result = run_extension(self.source, approve=lambda review: answer,
                    requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=provider)
                self.assertEqual(result.status, "denied")
        provider.assert_not_called()
        self.assertFalse(marker.exists())

    def test_allow_code_must_be_exact_true(self):
        self.write("def run(context): return 'bad'")
        result = run_extension(self.source, approve=lambda r: Approval(r.source_sha256, 1))
        self.assertEqual(result.status, "denied")

    def test_selected_text_only_requested_after_specific_grant(self):
        events = []
        self.write("def run(context): return context.read_selection_text().upper()")

        def approval(review):
            events.append("approved")
            return self.approve(review)

        def provider():
            events.append("read")
            return "hello"

        result = run_extension(self.source, approve=approval,
            requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=provider)
        self.assertEqual(result.text, "HELLO")
        self.assertEqual(events, ["approved", "read"])

    def test_denied_data_grant_does_not_supply_data(self):
        self.write("def run(context): return context.read_selection_text()")
        provider = Mock(return_value="private")
        result = run_extension(self.source,
            approve=lambda r: Approval(r.source_sha256, True),
            requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=provider)
        provider.assert_not_called()
        self.assertEqual((result.status, result.error), ("error", "PermissionError"))

    def test_unrequested_grant_is_denied(self):
        self.write("def run(context): return 'no'")
        provider = Mock(return_value="private")
        result = run_extension(self.source,
            approve=lambda r: Approval(r.source_sha256, True, frozenset({SELECTION_READ_TEXT})),
            selected_text_provider=provider)
        self.assertEqual((result.status, result.error), ("denied", "invalid_grant"))
        provider.assert_not_called()

    def test_every_run_requires_new_approval(self):
        self.write("def run(context): return 'ok'")
        # Explicit callbacks, with no runtime cache to reuse the first grant.
        self.assertEqual(run_extension(self.source, approve=self.approve).status, "ok")
        deny = Mock(return_value=None)
        self.assertEqual(run_extension(self.source, approve=deny).status, "denied")
        deny.assert_called_once()

    def test_replacement_during_review_cannot_change_executed_snapshot(self):
        self.write("def run(context): return 'reviewed'")

        def approval(review):
            self.write("def run(context): return 'replacement'")
            return self.approve(review)

        result = run_extension(self.source, approve=approval)
        self.assertEqual(result.text, "reviewed")

    def test_unknown_capabilities_fail_before_review(self):
        self.write("def run(context): return 'no'")
        approve = Mock()
        for requested in (("filesystem.read",), (SELECTION_READ_TEXT,) * 2, [SELECTION_READ_TEXT]):
            with self.assertRaises(ValueError):
                run_extension(self.source, approve=approve, requested_capabilities=requested)
        approve.assert_not_called()

    def test_input_bounds_and_missing_provider(self):
        code = "def run(context): return context.read_selection_text()"
        result = self.run_code(code, requested_capabilities=(SELECTION_READ_TEXT,))
        self.assertEqual(result.error, "selection_unavailable")
        result = self.run_code(code, requested_capabilities=(SELECTION_READ_TEXT,),
            selected_text_provider=lambda: "é" * (MAX_SELECTION_BYTES // 2 + 1))
        self.assertEqual(result.error, "selection_too_large")
        with self.assertRaises(TypeError):
            self.run_code(code, requested_capabilities=(SELECTION_READ_TEXT,),
                selected_text_provider=lambda: None)

    def test_source_bound_and_regular_file_requirement(self):
        self.write("#" * (MAX_SOURCE_BYTES + 1))
        approve = Mock()
        with self.assertRaises(ValueError):
            run_extension(self.source, approve=approve)
        subdir = Path(self.directory.name) / "subdir"
        subdir.mkdir()
        with self.assertRaises((ValueError, OSError)):
            run_extension(subdir, approve=approve)
        if hasattr(os, "mkfifo"):
            fifo = Path(self.directory.name) / "fifo"
            os.mkfifo(fifo)
            with self.assertRaises(ValueError):
                run_extension(fifo, approve=approve)
        approve.assert_not_called()

    def test_errors_do_not_disclose_exception_message(self):
        for code, error in (
            ("raise ValueError('private content')", "ValueError"),
            ("def run(context): return 42", "TypeError"),
            ("nothing = 1", "TypeError"),
            ("this is ! invalid", "SyntaxError"),
            ("raise SystemExit('private content')", "SystemExit"),
        ):
            with self.subTest(error=error):
                result = self.run_code(code)
                self.assertEqual((result.status, result.error, result.text), ("error", error, ""))

    def test_result_limit_is_utf8_bytes(self):
        result = self.run_code(f"def run(context): return 'é' * {MAX_RESULT_BYTES // 2}")
        self.assertEqual(result.status, "ok")
        result = self.run_code(f"def run(context): return 'é' * {MAX_RESULT_BYTES // 2 + 1}")
        self.assertEqual(result.status, "output_limit")

    def test_incidental_printing_is_not_a_result(self):
        result = self.run_code("print('debug')\ndef run(context):\n print('more debug')\n return 'result'")
        self.assertEqual(result.text, "result")

    def test_stdout_and_stderr_floods_are_bounded(self):
        for fd in (1, 2):
            result = self.run_code(f"import os\nwhile True: os.write({fd}, b'x' * 8192)", timeout=3)
            self.assertEqual(result.status, "output_limit")

    def test_timeout_kills_long_running_code(self):
        start = time.monotonic()
        result = self.run_code("while True: pass", timeout=0.15)
        self.assertEqual(result.status, "timeout")
        self.assertLess(time.monotonic() - start, 2)

    def test_inherited_pipe_cannot_hold_runner_indefinitely(self):
        result = self.run_code("import subprocess, sys\n"
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            "def run(context): return 'child still holds pipe'", timeout=0.2)
        self.assertEqual(result.status, "timeout")

    def test_crash_and_invalid_protocol_are_isolated(self):
        self.assertEqual(self.run_code("import os; os._exit(7)").status, "error")
        result = self.run_code("import os\nos.write(1, b'not-json')\ndef run(context): return 'ok'")
        self.assertEqual(result.error, "invalid_response")

    def test_environment_is_not_passed_through(self):
        with patch.dict(os.environ, {"SPELLCURSOR_TEST_SECRET": "private"}):
            result = self.run_code("import os\ndef run(context): return str(os.getenv('SPELLCURSOR_TEST_SECRET'))")
        self.assertEqual(result.text, "None")

    def test_bad_timeouts_rejected_before_review(self):
        self.write("def run(context): return 'ok'")
        for timeout in (0, -1, 61, float('nan'), float('inf'), True):
            with self.assertRaises(ValueError):
                run_extension(self.source, approve=self.approve, timeout=timeout)

    def test_cli_eof_denies_and_explicit_confirmation_runs(self):
        self.write("def run(context): return 'hello'")
        command = [sys.executable, "-m", "spellcursor.extensions.isolated_worker", str(self.source)]
        denied = subprocess.run(command, input="", text=True, capture_output=True, timeout=5)
        self.assertEqual(denied.returncode, 1)
        self.assertIn('"status": "denied"', denied.stdout)
        allowed = subprocess.run(command, input="run unsandboxed Python\n", text=True,
                                 capture_output=True, timeout=5)
        self.assertEqual(allowed.returncode, 0)
        self.assertIn('"text": "hello"', allowed.stdout)

    def test_cli_requires_separate_selected_text_consent(self):
        self.write("def run(context): return str(len(context.read_selection_text().split()))")
        selection = Path(self.directory.name) / "selection.txt"
        selection.write_text("hello useful world", encoding="utf-8")
        command = [sys.executable, "-m", "spellcursor.extensions.isolated_worker", str(self.source),
                   "--selection-file", str(selection)]
        denied = subprocess.run(command, input="run unsandboxed Python\n\n",
                                text=True, capture_output=True, timeout=5)
        self.assertEqual(denied.returncode, 1)
        self.assertIn('"error": "PermissionError"', denied.stdout)
        allowed = subprocess.run(command, input="run unsandboxed Python\nshare selected text\n",
                                 text=True, capture_output=True, timeout=5)
        self.assertEqual(allowed.returncode, 0)
        self.assertIn('"text": "3"', allowed.stdout)

    def test_exact_json_manifest_discovery_is_not_extended(self):
        from spellcursor.extensions.catalog import discover_extensions
        package = Path(self.directory.name) / "extensions" / "example.python"
        package.mkdir(parents=True)
        marker = Path(self.directory.name) / "should-not-exist"
        (package / "run.py").write_text(f"open({str(marker)!r}, 'w').write('no')")
        catalog = discover_extensions(self.directory.name)
        self.assertEqual(catalog.packages, ())
        self.assertEqual(len(catalog.diagnostics), 1)
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
