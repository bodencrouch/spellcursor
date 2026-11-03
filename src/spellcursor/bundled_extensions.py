"""Bootstrap explicitly shipped trusted adapters in each host process.

This is not an installer, permission grant, third-party discovery or sandbox.
Both desktop and isolated capture helpers import the same shipped composition.
"""
import re
from spellcursor_extensions import DEFAULT_MESSAGE_ADAPTER, bundled_message_adapters
from .message_adapters import MessageAdapter


def validate_message_adapter(adapter: MessageAdapter) -> None:
    if (not isinstance(getattr(adapter, 'key', None), str)
            or not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', adapter.key)
            or not all(isinstance(getattr(adapter, field, None), str) and getattr(adapter, field)
                       for field in ('display_name', 'source_name', 'identity_name'))
            or not all(callable(getattr(adapter, field, None))
                       for field in ('matches_application', 'row_identity', 'content_field'))):
        raise ValueError('invalid accessibility message adapter')


def load_bundled_message_adapters() -> dict[str, MessageAdapter]:
    adapters = {}
    for adapter in bundled_message_adapters():
        validate_message_adapter(adapter)
        if adapter.key in adapters:
            raise ValueError('duplicate bundled message adapter')
        adapters[adapter.key] = adapter
    if DEFAULT_MESSAGE_ADAPTER not in adapters:
        raise ValueError('default bundled message adapter is unavailable')
    return adapters


DEFAULT_ADAPTER = load_bundled_message_adapters()[DEFAULT_MESSAGE_ADAPTER]
