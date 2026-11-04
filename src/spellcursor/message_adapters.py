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
        import re
        expected = {'version', 'key', 'display_name', 'source_name', 'identity_name',
                    'application_names', 'row_prefix', 'row_separator',
                    'component_kinds', 'conversation_component', 'message_component',
                    'field_prefixes', 'viewport_roles'}
        if not isinstance(declaration, dict) or set(declaration) != expected:
            raise ValueError('message provider has invalid fields')
        if type(declaration['version']) is not int or declaration['version'] != MESSAGE_PROVIDER_VERSION:
            raise ValueError('unsupported message provider version')
        def text(value, limit=128):
            if (not isinstance(value, str) or not value or len(value) > limit
                    or any(ord(c) < 32 for c in value)):
                raise ValueError('invalid message provider text')
            return value
        self.key = text(declaration['key'], 32)
        if not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', self.key):
            raise ValueError('invalid message provider key')
        self.display_name = text(declaration['display_name'], 96)
        self.source_name = text(declaration['source_name'])
        if not self.source_name.startswith(self.key + '-'):
            raise ValueError('message source must be namespaced to its provider')
        self.identity_name = text(declaration['identity_name'])
        self.row_prefix = text(declaration['row_prefix'])
        self.row_separator = text(declaration['row_separator'], 1)
        if self.row_separator.isalnum():
            raise ValueError('row separator must be punctuation')
        def strings(value, limit=16):
            if not isinstance(value, list) or not 1 <= len(value) <= limit:
                raise ValueError('invalid message provider list')
            result = tuple(text(item, 96) for item in value)
            if len(set(item.casefold() for item in result)) != len(result):
                raise ValueError('duplicate message provider values')
            return result
        self.application_names = strings(declaration['application_names'])
        kinds = declaration['component_kinds']
        if (not isinstance(kinds, list) or not 2 <= len(kinds) <= 8
                or any(kind not in ('digits', 'token') for kind in kinds)):
            raise ValueError('invalid row identity components')
        self.component_kinds = tuple(kinds)
        for field in ('conversation_component', 'message_component'):
            value = declaration[field]
            if type(value) is not int or not 0 <= value < len(kinds):
                raise ValueError('invalid row identity component index')
            setattr(self, field, value)
        if self.conversation_component == self.message_component:
            raise ValueError('conversation and message components must differ')
        fields = declaration['field_prefixes']
        if not isinstance(fields, dict) or set(fields) != {'text', 'author', 'source_time'}:
            raise ValueError('invalid message field mappings')
        self.field_prefixes = tuple((field, strings(prefix, 8) if field == 'text'
                                    and isinstance(prefix, list) else (text(prefix),))
                                   for field, prefix in fields.items())
        prefixes = [prefix for _, group in self.field_prefixes for prefix in group]
        if len(set(prefixes)) != len(prefixes):
            raise ValueError('message field prefixes must differ')
        self.viewport_roles = strings(declaration['viewport_roles'])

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


