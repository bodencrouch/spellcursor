"""Offline contract checks; no accessibility bus, Discord, credentials or network."""
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from spellcursor.bundled_extensions import (
    DEFAULT_ADAPTER, DEFAULT_MESSAGE_ADAPTER, load_bundled_message_adapters,
    validate_message_adapter,
)
from spellcursor.message_adapters import MESSAGE_ADAPTER_API_VERSION, MessageIdentity
from spellcursor_extensions.discord import DiscordMessageAdapter

ROOT = Path(__file__).resolve().parents[1]


def qt_core_available():
    # QtPy can be installed without any usable Qt binding. Import the actual
    # QtCore wrapper instead of checking only the top-level package's presence.
    try:
        importlib.import_module('qtpy.QtCore')
    except (ImportError, OSError):
        return False
    return True


class BundledAdapterTests(unittest.TestCase):
    def setUp(self):
        self.adapter = DiscordMessageAdapter()

    def test_qt_availability_requires_importable_binding(self):
        with patch('importlib.import_module', side_effect=ImportError('no Qt bindings')):
            self.assertFalse(qt_core_available())
        with patch('importlib.import_module', side_effect=OSError('missing shared library')):
            self.assertFalse(qt_core_available())
        with patch('importlib.import_module', return_value=object()) as load:
            self.assertTrue(qt_core_available())
            load.assert_called_once_with('qtpy.QtCore')

    def test_exact_identifiers_and_scope_preserve_behavior(self):
        self.assertEqual(MESSAGE_ADAPTER_API_VERSION, 1)
        self.assertEqual(self.adapter.row_identity('chat-messages-123-456'),
                         MessageIdentity('discord:123', '456'))
        self.assertEqual(self.adapter.row_identity('chat-messages-001-002'),
                         MessageIdentity('discord:001', '002'))
        for value in ('chat-messages-123-456\n', 'chat-messages-123-456-extra',
                      'chat-messages--456', 'chat-messages-123-x', '123-456', ''):
            with self.subTest(value=value):
                self.assertIsNone(self.adapter.row_identity(value))

    def test_fields_require_exact_message_identity(self):
        for field, prefix in [('text', 'message-content-'), ('author', 'message-username-'),
                              ('source_time', 'message-timestamp-')]:
            self.assertEqual(self.adapter.content_field(prefix+'456', '456'), field)
            for invalid in (prefix+'4567', prefix+'456\n', prefix+'457'):
                self.assertIsNone(self.adapter.content_field(invalid, '456'))
        self.assertIsNone(self.adapter.content_field('message-link-456', '456'))

    def test_application_match_and_persisted_metadata_unchanged(self):
        self.assertTrue(self.adapter.matches_application('dIsCoRd'))
        for value in ('Discord Canary', 'NotDiscord', 'Discord ', ''):
            self.assertFalse(self.adapter.matches_application(value))
        self.assertEqual((self.adapter.key, self.adapter.display_name,
                          self.adapter.source_name, self.adapter.identity_name),
                         ('discord', 'Discord', 'discord-accessibility', 'exposed-channel-message-id'))
        self.assertEqual(DEFAULT_MESSAGE_ADAPTER, self.adapter.key)
        self.assertEqual(DEFAULT_ADAPTER.source_name, self.adapter.source_name)

    def test_each_bootstrap_is_fresh_and_validated(self):
        first, second = load_bundled_message_adapters(), load_bundled_message_adapters()
        self.assertIsNot(first['discord'], second['discord'])
        first.clear()
        self.assertIn('discord', second)
        for value in (object(), type('Bad', (), {'key': 'bad key'})()):
            with self.assertRaises(ValueError):
                validate_message_adapter(value)
        with patch('spellcursor.bundled_extensions.bundled_message_adapters', return_value=()):
            with self.assertRaises(ValueError):
                load_bundled_message_adapters()
        with patch('spellcursor.bundled_extensions.bundled_message_adapters',
                   return_value=(self.adapter, self.adapter)):
            with self.assertRaises(ValueError):
                load_bundled_message_adapters()

    def test_fresh_process_loads_same_shipped_policy_without_gui_or_user_discovery(self):
        # The capture helper starts a fresh interpreter: no parent registration
        # should be required to recreate the configured bundled extension.
        script = f'''import sys, json
sys.path.insert(0, {str(ROOT/'src')!r})
from spellcursor.bundled_extensions import DEFAULT_MESSAGE_ADAPTER, load_bundled_message_adapters
adapter = load_bundled_message_adapters()[DEFAULT_MESSAGE_ADAPTER]
identity = adapter.row_identity('chat-messages-123-456')
print(json.dumps([adapter.key, identity.scope, identity.message_id]))
'''
        result = subprocess.run([sys.executable, '-I', '-S', '-c', script],
                                capture_output=True, text=True, timeout=10, check=True)
        self.assertEqual(json.loads(result.stdout), ['discord', 'discord:123', '456'])


@unittest.skipUnless(qt_core_available(), 'QtPy and a usable Qt binding are required')
class HostIntegrationTests(unittest.TestCase):
    def test_host_registry_compatibility_and_default_snapshot(self):
        # Reuse the existing synthetic tree; does not access the live AT-SPI bus.
        from spellcursor import accessibility
        from test_accessibility import tree
        self.assertIs(accessibility.DiscordMessageAdapter, DiscordMessageAdapter)
        self.assertIs(accessibility.MessageIdentity, MessageIdentity)
        self.assertIsInstance(accessibility._resolve_adapter(DEFAULT_MESSAGE_ADAPTER), DiscordMessageAdapter)
        result = accessibility.read_snapshot(application=tree())
        self.assertTrue(result['complete'])
        self.assertEqual(result['scope'], 'discord:123')
        self.assertEqual([(x['id'], x['text']) for x in result['messages']],
                         [('456', 'same'), ('457', 'same')])
        self.assertTrue(all(x['source'] == DEFAULT_ADAPTER.source_name for x in result['messages']))

    def test_real_capture_helper_with_synthetic_tree(self):
        from spellcursor import accessibility
        # Run the actual helper entry and host IPC; substitute only its native
        # tree input, so this never opens a live accessibility bus.
        wrapper = f"""import sys
sys.path[:0] = [{str(ROOT/'src')!r}, {str(ROOT/'tests')!r}]
from spellcursor import accessibility
from test_accessibility import tree
read_snapshot = accessibility.read_snapshot
def synthetic_snapshot(**kwargs):
    return read_snapshot(application=tree(), **kwargs)
accessibility.read_snapshot = synthetic_snapshot
raise SystemExit(accessibility.capture_worker())
"""
        original = subprocess.Popen
        commands = []
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / 'synthetic_capture.py'
            entry.write_text(wrapper, encoding='utf-8')
            def launch(command, **kwargs):
                commands.append(command)
                self.assertEqual(command[1:3], ['-m', 'spellcursor.accessibility'])
                return original([sys.executable, str(entry), *command[3:]], **kwargs)
            with patch.object(accessibility.subprocess, 'Popen', side_effect=launch):
                result = accessibility._isolated_snapshot(lambda: False, False, None)
        self.assertTrue(result['complete'])
        self.assertEqual(result['scope'], 'discord:123')
        self.assertEqual([item['id'] for item in result['messages']], ['456', '457'])
        self.assertEqual(commands[0][commands[0].index('--adapter') + 1], DEFAULT_MESSAGE_ADAPTER)

    def test_host_custom_registration_and_conflict_behavior(self):
        from spellcursor import accessibility
        class Other(DiscordMessageAdapter):
            key = 'synthetic-other'
        adapter = Other()
        try:
            accessibility.register_adapter(adapter)
            accessibility.register_adapter(adapter)
            self.assertIs(accessibility._resolve_adapter(adapter.key), adapter)
            with self.assertRaises(ValueError):
                accessibility.register_adapter(Other())
        finally:
            accessibility._ADAPTERS.pop(adapter.key, None)


if __name__ == '__main__':
    unittest.main()
