# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Offline contract checks; no accessibility bus, third-party apps, credentials, or network."""

import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from spellcursor.extensions.bundled import (
    DEFAULT_MESSAGE_ADAPTER,
    load_bundled_message_adapters,
    validate_message_adapter,
)
from spellcursor.extensions.message_adapters import (
    DeclarativeMessageAdapter,
    MESSAGE_ADAPTER_API_VERSION,
    MessageIdentity,
)

ROOT = Path(__file__).resolve().parents[1]

EXAMPLE_DECLARATION = {
    'version': 1,
    'key': 'example-chat',
    'display_name': 'ExampleChat',
    'source_name': 'example-chat-accessibility',
    'identity_name': 'exposed-channel-message-id',
    'application_names': ['ExampleChat'],
    'row_prefix': 'chat-messages-',
    'row_separator': '-',
    'component_kinds': ['digits', 'digits'],
    'conversation_component': 0,
    'message_component': 1,
    'field_prefixes': {
        'text': ['message-content-', 'message-accessories-'],
        'author': 'message-username-',
        'source_time': 'message-timestamp-',
    },
    'viewport_roles': ['scroll pane', 'list', 'section', 'panel', 'landmark'],
}


def qt_core_available():
    try:
        importlib.import_module('qtpy.QtCore')
    except (ImportError, OSError):
        return False
    return True


class BundledAdapterTests(unittest.TestCase):
    def setUp(self):
        self.adapter = DeclarativeMessageAdapter(EXAMPLE_DECLARATION)

    def test_bundled_defaults_are_app_agnostic(self):
        self.assertIsNone(DEFAULT_MESSAGE_ADAPTER)
        self.assertEqual(load_bundled_message_adapters(), {})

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
        self.assertEqual(
            self.adapter.row_identity('chat-messages-123-456'),
            MessageIdentity('example-chat:123', '456'),
        )
        self.assertEqual(
            self.adapter.row_identity('chat-messages-001-002'),
            MessageIdentity('example-chat:001', '002'),
        )
        for value in (
            'chat-messages-123-456\n',
            'chat-messages-123-456-extra',
            'chat-messages--456',
            'chat-messages-123-x',
            '123-456',
            '',
        ):
            with self.subTest(value=value):
                self.assertIsNone(self.adapter.row_identity(value))

    def test_fields_require_exact_message_identity(self):
        for field, prefix in [
            ('text', 'message-content-'),
            ('author', 'message-username-'),
            ('source_time', 'message-timestamp-'),
        ]:
            self.assertEqual(self.adapter.content_field(prefix + '456', '456'), field)
            for invalid in (prefix + '4567', prefix + '456\n', prefix + '457'):
                self.assertIsNone(self.adapter.content_field(invalid, '456'))
        self.assertIsNone(self.adapter.content_field('message-link-456', '456'))

    def test_application_match_and_validation(self):
        self.assertTrue(self.adapter.matches_application('eXaMpLeChAt'))
        for value in ('ExampleChat Canary', 'OtherApp', 'ExampleChat ', ''):
            self.assertFalse(self.adapter.matches_application(value))
        self.assertEqual(
            (self.adapter.key, self.adapter.display_name, self.adapter.source_name, self.adapter.identity_name),
            ('example-chat', 'ExampleChat', 'example-chat-accessibility', 'exposed-channel-message-id'),
        )

    def test_bootstrap_rejects_duplicates_and_invalid_adapters(self):
        for value in (object(), type('Bad', (), {'key': 'bad key'})()):
            with self.assertRaises(ValueError):
                validate_message_adapter(value)
        with patch('spellcursor.extensions.bundled.bundled_message_adapters', return_value=(self.adapter,)):
            loaded = load_bundled_message_adapters()
            self.assertEqual(list(loaded), ['example-chat'])
        with patch(
            'spellcursor.extensions.bundled.bundled_message_adapters',
            return_value=(self.adapter, self.adapter),
        ):
            with self.assertRaises(ValueError):
                load_bundled_message_adapters()

    def test_fresh_process_loads_without_gui_or_default_third_party_adapter(self):
        script = f'''import sys, json
sys.path.insert(0, {str(ROOT/'src')!r})
from spellcursor.extensions.bundled import DEFAULT_MESSAGE_ADAPTER, load_bundled_message_adapters
print(json.dumps([DEFAULT_MESSAGE_ADAPTER, sorted(load_bundled_message_adapters())]))
'''
        result = subprocess.run(
            [sys.executable, '-I', '-S', '-c', script],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout), [None, []])


@unittest.skipUnless(qt_core_available(), 'QtPy and a usable Qt binding are required')
class HostIntegrationTests(unittest.TestCase):
    def test_host_registry_compatibility_and_synthetic_snapshot(self):
        from spellcursor.capture import accessibility
        from test_accessibility import EXAMPLE_ADAPTER, tree

        self.assertIs(accessibility.MessageIdentity, MessageIdentity)
        with self.assertRaises(ValueError):
            accessibility._resolve_adapter(None)
        result = accessibility.read_snapshot(application=tree(), adapter=EXAMPLE_ADAPTER)
        self.assertTrue(result['complete'])
        self.assertEqual(result['scope'], 'example-chat:123')
        self.assertEqual([(x['id'], x['text']) for x in result['messages']], [('456', 'same'), ('457', 'same')])
        self.assertTrue(all(x['source'] == EXAMPLE_ADAPTER.source_name for x in result['messages']))

    def test_real_capture_helper_with_synthetic_tree(self):
        from spellcursor.capture import accessibility
        from test_accessibility import EXAMPLE_ADAPTER

        wrapper = f"""import sys
sys.path[:0] = [{str(ROOT/'src')!r}, {str(ROOT/'tests')!r}]
from spellcursor.capture import accessibility
from test_accessibility import EXAMPLE_ADAPTER, tree
accessibility.register_adapter(EXAMPLE_ADAPTER)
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
                self.assertEqual(command[1:3], ['-m', 'spellcursor.capture.accessibility'])
                return original([sys.executable, str(entry), *command[3:]], **kwargs)

            with patch.object(accessibility.subprocess, 'Popen', side_effect=launch):
                result = accessibility._isolated_snapshot(lambda: False, False, None, adapter=EXAMPLE_ADAPTER)
        self.assertTrue(result['complete'])
        self.assertEqual(result['scope'], 'example-chat:123')
        self.assertEqual([item['id'] for item in result['messages']], ['456', '457'])
        self.assertEqual(commands[0][commands[0].index('--adapter') + 1], EXAMPLE_ADAPTER.key)

    def test_host_custom_registration_and_conflict_behavior(self):
        from spellcursor.capture import accessibility

        class Other(DeclarativeMessageAdapter):
            def __init__(self):
                super().__init__({
                    **EXAMPLE_DECLARATION,
                    'key': 'synthetic-other',
                    'display_name': 'Other',
                    'source_name': 'synthetic-other-accessibility',
                })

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
