# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Compose shipped defaults and installed declarations at the application edge.

Capture helpers receive validated data and never import this composition root.
"""
from spellcursor_extensions import (DEFAULT_MESSAGE_ADAPTER, bundled_message_adapters,
                             RESERVED_PACKAGE_IDS, RESERVED_ACTION_IDS)
from spellcursor.extensions.message_adapters import MessageAdapter, validate_message_adapter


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


def _append_package(
    package,
    *,
    packages,
    diagnostics,
    package_ids,
    reserved,
    provider_keys,
    action_ids,
    contributed_actions,
    max_total_actions,
):
    from spellcursor.extensions.catalog import ExtensionDiagnostic

    if package.id == 'spellcursor' or package.id.startswith('spellcursor.'):
        diagnostics.append(ExtensionDiagnostic(package.directory,
            'Package identity uses the reserved spellcursor.* namespace', package.id))
        return contributed_actions
    if package.id in reserved:
        diagnostics.append(ExtensionDiagnostic(package.directory,
            'Package identity is reserved for a bundled extension', package.id))
        return contributed_actions
    if package.id in package_ids:
        diagnostics.append(ExtensionDiagnostic(package.directory,
            'Package identity is already owned by another extension', package.id))
        return contributed_actions
    if package.message_provider is not None and package.message_provider.key in provider_keys:
        diagnostics.append(ExtensionDiagnostic(package.directory,
            'Message provider identity is already owned by another extension', package.id))
        return contributed_actions
    if action_ids.intersection(action.id for action in package.actions):
        diagnostics.append(ExtensionDiagnostic(package.directory,
            'Action identity collides with a built-in, bundled or earlier extension action', package.id))
        return contributed_actions
    if contributed_actions + len(package.actions) > max_total_actions:
        diagnostics.append(ExtensionDiagnostic(
            package.directory, f'catalog action limit of {max_total_actions} reached',
            extension_id=package.id))
        return contributed_actions

    packages.append(package)
    package_ids.add(package.id)
    if package.message_provider is not None:
        provider_keys.add(package.message_provider.key)
    action_ids.update(action.id for action in package.actions)
    return contributed_actions + len(package.actions)


def load_action_catalog(user_data_dir, *, app_id=None, platform=None, include_entry_points=True):
    """Merge shipped defaults, local JSON packages, and ``spellcursor.addons`` manifests.

    Shipped package/action identities and host actions cannot be replaced by a
    user package, including an ancestor package with overlapping action IDs.
    This opens no UI, imports no package code and grants no screen access.
    """
    from pathlib import Path
    import spellcursor_extensions
    from spellcursor_sdk.registry import discover_addon_manifests
    from spellcursor.extensions.catalog import (
        BUILTIN_ACTION_IDS,
        MAX_EXTENSION_ENTRIES,
        MAX_TOTAL_EXTENSION_ACTIONS,
        ExtensionCatalog,
        ExtensionDiagnostic,
        ManifestError,
        _read_manifest_file,
        discover_extensions,
    )

    shipped = discover_extensions(
        Path(spellcursor_extensions.__file__).parent / 'bundled',
        app_id=app_id,
        platform=platform,
        allow_reserved_namespace=True,
    )
    installed = discover_extensions(
        user_data_dir,
        app_id=app_id,
        platform=platform,
        allow_reserved_namespace=False,
    )
    reserved = set(RESERVED_PACKAGE_IDS) | {package.id for package in shipped.packages}
    package_ids = set(reserved)
    action_ids = set(BUILTIN_ACTION_IDS) | set(RESERVED_ACTION_IDS)
    action_ids.update(action.id for package in shipped.packages for action in package.actions)
    diagnostics = list(shipped.diagnostics + installed.diagnostics)
    packages = list(shipped.packages)
    provider_keys = set(load_bundled_message_adapters().keys()) | {
        package.message_provider.key for package in shipped.packages
        if package.message_provider is not None
    }
    contributed_actions = 0

    for package in installed.packages:
        contributed_actions = _append_package(
            package,
            packages=packages,
            diagnostics=diagnostics,
            package_ids=package_ids,
            reserved=reserved,
            provider_keys=provider_keys,
            action_ids=action_ids,
            contributed_actions=contributed_actions,
            max_total_actions=MAX_TOTAL_EXTENSION_ACTIONS,
        )

    if include_entry_points:
        try:
            refs = discover_addon_manifests()
        except Exception as error:
            diagnostics.append(ExtensionDiagnostic(
                Path(user_data_dir),
                f'could not inspect spellcursor.addons entry points: {error}',
            ))
            refs = ()
        if len(refs) > MAX_EXTENSION_ENTRIES:
            diagnostics.append(ExtensionDiagnostic(
                Path(user_data_dir),
                f'entry point scan is limited to {MAX_EXTENSION_ENTRIES} package entries',
            ))
            refs = refs[:MAX_EXTENSION_ENTRIES]
        for ref in refs:
            try:
                package = _read_manifest_file(
                    ref.path,
                    match_directory_name=False,
                    allow_reserved_namespace=True,
                )
            except (ManifestError, OSError, ValueError, TypeError) as error:
                diagnostics.append(ExtensionDiagnostic(ref.path.parent, str(error), ref.name))
                continue
            contributed_actions = _append_package(
                package,
                packages=packages,
                diagnostics=diagnostics,
                package_ids=package_ids,
                reserved=reserved,
                provider_keys=provider_keys,
                action_ids=action_ids,
                contributed_actions=contributed_actions,
                max_total_actions=MAX_TOTAL_EXTENSION_ACTIONS,
            )

    return ExtensionCatalog(tuple(packages), tuple(diagnostics), app_id, installed.platform)


def compose_message_sources(user_data_dir, *, platform=None):
    """Application composition root: shipped default plus validated provider data."""
    catalog = load_action_catalog(user_data_dir, platform=platform)
    providers = {package.message_provider.key: package.message_provider
                 for package in catalog.packages if package.message_provider is not None
                 and package.platform_status(catalog.platform) != 'incompatible'}
    return catalog, providers, DEFAULT_MESSAGE_ADAPTER
