"""Bundled trusted Discord semantics; no transport, credentials or application I/O.

Only publicly exposed accessible identifiers are interpreted. The host owns
visibility filtering, traversal budgets, capture, storage and input operations.
"""
import re
from spellcursor.message_adapters import MessageIdentity

_ROW = re.compile(r"chat-messages-(\d+)-(\d+)\Z")

class DiscordMessageAdapter:
    key = 'discord'
    display_name = 'Discord'
    source_name = 'discord-accessibility'
    identity_name = 'exposed-channel-message-id'

    def matches_application(self, name):
        return name.casefold() == 'discord'

    def row_identity(self, accessible_id):
        match = _ROW.fullmatch(accessible_id)
        if not match:
            return None
        channel_id, message_id = match.groups()
        return MessageIdentity(f'discord:{channel_id}', message_id)

    @staticmethod
    def content_field(accessible_id, message_id):
        for field, prefix in (('text', 'message-content-'),
                              ('author', 'message-username-'),
                              ('source_time', 'message-timestamp-')):
            if accessible_id == prefix + message_id:
                return field
        return None

