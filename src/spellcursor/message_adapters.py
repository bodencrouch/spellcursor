"""App-agnostic message contracts and the bounded declaration interpreter.

Installed providers are data. Direct Python adapters are trusted in-process
objects; only validated declarations can cross the isolated capture boundary.
"""
from dataclasses import dataclass
from typing import Protocol

MESSAGE_ADAPTER_API_VERSION = 1


@dataclass(frozen=True)
class MessageIdentity:
    """An adapter-provided conversation and message identity from accessible data."""

    scope: str
    message_id: str


class MessageAdapter(Protocol):
    """App-specific semantics layered over the shared AT-SPI transport."""

    key: str
    display_name: str
    source_name: str
    identity_name: str

    def matches_application(self, name: str) -> bool: ...
    def row_identity(self, accessible_id: str) -> MessageIdentity | None: ...
    def content_field(self, accessible_id: str, message_id: str) -> str | None: ...


MESSAGE_PROVIDER_VERSION = 1


class DeclarativeMessageAdapter:
    """Interpret bounded provider data; never import or execute extension code."""

    def __init__(self, declaration):
        from spellcursor_sdk.manifest import validate_message_provider

        validated = validate_message_provider(declaration)
        self.key = validated['key']
        self.display_name = validated['display_name']
        self.source_name = validated['source_name']
        self.identity_name = validated['identity_name']
        self.application_names = tuple(validated['application_names'])
        self.row_prefix = validated['row_prefix']
        self.row_separator = validated['row_separator']
        self.component_kinds = tuple(validated['component_kinds'])
        self.conversation_component = validated['conversation_component']
        self.message_component = validated['message_component']
        fields = validated['field_prefixes']
        self.field_prefixes = tuple(
            (field, tuple(prefix) if field == 'text' and isinstance(prefix, list) else (prefix,))
            for field, prefix in fields.items()
        )
        self.viewport_roles = tuple(validated['viewport_roles'])

    def matches_application(self, name):
        return isinstance(name, str) and name.casefold() in {
            item.casefold() for item in self.application_names}

    def row_identity(self, accessible_id):
        if (not isinstance(accessible_id, str) or len(accessible_id) > 4096
                or not accessible_id.startswith(self.row_prefix)):
            return None
        parts = accessible_id[len(self.row_prefix):].split(self.row_separator)
        if len(parts) != len(self.component_kinds):
            return None
        for part, kind in zip(parts, self.component_kinds):
            if not part or (kind == 'digits' and not part.isdecimal()):
                return None
            if kind == 'token' and (not part.isascii() or
                    not all(c.isalnum() or c in '_-' for c in part)):
                return None
        return MessageIdentity(f'{self.key}:{parts[self.conversation_component]}',
                               parts[self.message_component])

    def content_field(self, accessible_id, message_id):
        return next((field for field, prefixes in self.field_prefixes
                     if any(accessible_id == prefix + message_id for prefix in prefixes)), None)

    def to_declaration(self):
        return dict(version=MESSAGE_PROVIDER_VERSION, key=self.key,
            display_name=self.display_name, source_name=self.source_name,
            identity_name=self.identity_name, application_names=list(self.application_names),
            row_prefix=self.row_prefix, row_separator=self.row_separator,
            component_kinds=list(self.component_kinds),
            conversation_component=self.conversation_component, message_component=self.message_component,
            field_prefixes={field: prefixes[0] if len(prefixes) == 1 else list(prefixes)
                            for field, prefixes in self.field_prefixes},
            viewport_roles=list(self.viewport_roles))


def validate_message_adapter(adapter: MessageAdapter) -> None:
    import re
    if (not isinstance(getattr(adapter, 'key', None), str)
            or not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', adapter.key)
            or not all(isinstance(getattr(adapter, field, None), str) and getattr(adapter, field)
                       for field in ('display_name', 'source_name', 'identity_name'))
            or not all(callable(getattr(adapter, field, None))
                       for field in ('matches_application', 'row_identity', 'content_field'))):
        raise ValueError('invalid accessibility message adapter')
