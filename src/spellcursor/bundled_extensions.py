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
    reserved = {'spellcursor.accessibility', 'spellcursor.discord'} | {package.id for package in shipped.packages}
    action_ids = set(BUILTIN_ACTION_IDS) | {'spellcursor.accessibility.open-tools',
        'spellcursor.discord.message-notes', 'spellcursor.discord.copy-selected', 'spellcursor.discord.export-selected'}
    action_ids.update(action.id for package in shipped.packages for action in package.actions)
    diagnostics = list(shipped.diagnostics + installed.diagnostics)
    packages = list(shipped.packages)
    for package in installed.packages:
        if package.id in reserved:
            diagnostics.append(ExtensionDiagnostic(package.directory,
                'Package identity is reserved for a bundled extension', package.id))
        elif action_ids.intersection(action.id for action in package.actions):
            diagnostics.append(ExtensionDiagnostic(package.directory,
                'Action identity collides with a built-in, bundled or earlier extension action', package.id))
        else:
            packages.append(package)
            action_ids.update(action.id for action in package.actions)
    return ExtensionCatalog(tuple(packages), tuple(diagnostics), app_id, installed.platform)
