"""Synthetic inputs only. Test approvals are not production permission bypasses."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import Mock

from spellcursor.extensions.isolated_worker import Approval, MAX_RESULT_BYTES, SELECTION_READ_TEXT, run_extension

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/extensions/read_selected_text.py"


@unittest.skipUnless(os.name == "posix", "Trusted runtime requires POSIX")
class SelectedTextStarterTests(unittest.TestCase):
    def run_text(self, text):
        return run_extension(SOURCE,
            approve=lambda request: Approval(request.source_sha256, True, frozenset({SELECTION_READ_TEXT})),
            requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=lambda: text)

    def test_real_worker_preserves_unicode_whitespace_and_literal_markup(self):
        text = "  café 日本語 👩🏽‍💻\n<b>literal</b>\t\x1b[31m"
        result = self.run_text(text)
        self.assertEqual((result.status, result.text), ("ok", text))

    def test_empty_selection_is_explicit(self):
        self.assertEqual(self.run_text("").text, "[The selected text is empty.]")

    def test_long_unicode_is_bounded_and_disclosed(self):
        result = self.run_text("😀" * 8192)
        self.assertEqual(result.status, "ok")
        self.assertLessEqual(len(result.text.encode()), MAX_RESULT_BYTES)
        self.assertTrue(result.text.endswith("[Selection shortened for the preview.]"))
        self.assertNotIn("�", result.text)

    def test_denial_does_not_read_input(self):
        provider = Mock(return_value="private")
        result = run_extension(SOURCE, approve=lambda request: None,
            requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=provider)
        self.assertEqual(result.status, "denied")
        provider.assert_not_called()

    def test_missing_text_grant_is_not_hidden(self):
        provider = Mock(return_value="private")
        result = run_extension(SOURCE, approve=lambda request: Approval(request.source_sha256, True),
            requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=provider)
        self.assertEqual((result.status, result.error), ("error", "PermissionError"))
        provider.assert_not_called()


if __name__ == "__main__":
    unittest.main()
