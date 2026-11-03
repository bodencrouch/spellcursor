"""Public bundled message-adapter contract, version 1.

Implementations are trusted Python running with host privileges, NOT sandboxed
runtime extensions. Methods must be deterministic, side-effect-free mappings of
host-supplied accessible strings. The host retains transport and persistence.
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


