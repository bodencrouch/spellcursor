# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""App-agnostic bundled extension defaults (no third-party app adapters)."""

DEFAULT_MESSAGE_ADAPTER = None


def bundled_message_adapters():
    return ()


RESERVED_PACKAGE_IDS = frozenset({'spellcursor.accessibility'})
RESERVED_ACTION_IDS = frozenset({'spellcursor.accessibility.open-tools'})
