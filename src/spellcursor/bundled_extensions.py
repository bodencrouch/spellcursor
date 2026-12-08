# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Compose shipped defaults and installed declarations at the application edge.

Capture helpers receive validated data and never import this composition root.
"""
from spellcursor_extensions import (DEFAULT_MESSAGE_ADAPTER, bundled_message_adapters,
                             RESERVED_PACKAGE_IDS, RESERVED_ACTION_IDS)
from .message_adapters import MessageAdapter, validate_message_adapter


def load_bundled_message_adapters() -> dict[str, MessageAdapter]:
    adapters = {}
    for adapter in bundled_message_adapters():
        validate_message_adapter(adapter)
        if adapter.key in adapters:
            raise ValueError('duplicate bundled message adapter')
        adapters[adapter.key] = adapter
    if DEFAULT_MESSAGE_ADAPTER is not None and DEFAULT_MESSAGE_ADAPTER not in adapters:
        raise ValueError('default bundled message adapter is unavailable')
    return adapters



def load_action_catalog(user_data_dir, *, app_id=None, platform=None):
    """Merge shipped JSON actions through the public discovery contract.

    Shipped package/action identities and host actions cannot be replaced by a
    user package, including an ancestor package with overlapping action IDs.
    This opens no UI, imports no package code and grants no screen access.
    """
    from pathlib import Path
    import spellcursor_extensions
    from .extensions import BUILTIN_ACTION_IDS, ExtensionCatalog, ExtensionDiagnostic, discover_extensions
    shipped = discover_extensions(Path(spellcursor_extensions.__file__).parent / 'bundled',
                                  app_id=app_id, platform=platform)
    installed = discover_extensions(user_data_dir, app_id=app_id, platform=platform)
    reserved = set(RESERVED_PACKAGE_IDS) | {package.id for package in shipped.packages}
    action_ids = set(BUILTIN_ACTION_IDS) | set(RESERVED_ACTION_IDS)
    action_ids.update(action.id for package in shipped.packages for action in package.actions)
    diagnostics = list(shipped.diagnostics + installed.diagnostics)
    packages = list(shipped.packages)
    provider_keys = {package.message_provider.key for package in shipped.packages
                     if package.message_provider is not None}
    for package in installed.packages:
        if package.id == 'spellcursor' or package.id.startswith('spellcursor.'):
            diagnostics.append(ExtensionDiagnostic(package.directory,
                'Package identity uses the reserved spellcursor.* namespace', package.id))
        elif package.id in reserved:
            diagnostics.append(ExtensionDiagnostic(package.directory,
                'Package identity is reserved for a bundled extension', package.id))
        elif package.message_provider is not None and package.message_provider.key in provider_keys:
            diagnostics.append(ExtensionDiagnostic(package.directory,
                'Message provider identity is already owned by another extension', package.id))
        elif action_ids.intersection(action.id for action in package.actions):
            diagnostics.append(ExtensionDiagnostic(package.directory,
                'Action identity collides with a built-in, bundled or earlier extension action', package.id))
        else:
            packages.append(package)
            if package.message_provider is not None:
                provider_keys.add(package.message_provider.key)
            action_ids.update(action.id for action in package.actions)
    return ExtensionCatalog(tuple(packages), tuple(diagnostics), app_id, installed.platform)


def compose_message_sources(user_data_dir, *, platform=None):
    """Application composition root: shipped default plus validated provider data."""
    catalog = load_action_catalog(user_data_dir, platform=platform)
    providers = {package.message_provider.key: package.message_provider
                 for package in catalog.packages if package.message_provider is not None
                 and package.platform_status(catalog.platform) != 'incompatible'}
    return catalog, providers, DEFAULT_MESSAGE_ADAPTER
