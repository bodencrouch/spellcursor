"""Safe, declarative catalog for user-installed Spellcursor action packages.

Packages are JSON metadata only. Schema, allowlist, and capability contracts
live in the standalone MIT-licensed ``spellcursor-sdk`` package; this module
never imports package code or executes a command supplied by a package.
"""

from __future__ import annotations

import os
import stat
import sys
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path
from typing import Any

from spellcursor_sdk.manifest import (
    BUILTIN_ACTION_IDS as _SDK_BUILTIN_ACTION_IDS,
    MANIFEST_VERSION,
    MAX_ACTIONS_PER_ADDON as MAX_ACTIONS_PER_EXTENSION,
    MAX_MANIFEST_BYTES,
    ManifestError,
    SDK_PROTOCOL_VERSION as SPELLCURSOR_EXTENSION_API_VERSION,
    is_compatible_api_version,
    validate_addon_manifest,
)

EXTENSION_DIRECTORY = "extensions"
MANIFEST_FILENAME = "manifest.json"
MAX_EXTENSION_ENTRIES = 256
MAX_TOTAL_EXTENSION_ACTIONS = 512

_PLATFORM_NAMES = frozenset({"linux", "macos", "windows"})


@dataclass(frozen=True, slots=True)
class ActionSpec:
    """Metadata for a Spellcursor-owned action exposed by the native menu."""

    id: str
    title: str
    description: str
    category: str
    default_shortcut: str | None = None


@dataclass(frozen=True, slots=True)
class ExtensionAction:
    """A package action whose behavior is limited to a built-in workflow."""

    id: str
    extension_id: str
    title: str
    description: str
    workflow: tuple[str, ...]
    default_shortcut: str | None = None
    declared_app_status: str = "unknown"
    declared_platform_status: str = "unknown"
    context_app_id: str | None = None
    context_platform: str = "unknown"
    target_roles: tuple[str, ...] = ()
    reaction_label: str | None = None
    section: str = ""

    @property
    def compatibility_label(self) -> str:
        if (self.declared_app_status == "compatible"
                and self.declared_platform_status == "compatible"):
            return "Declared compatible · unverified"
        return "Compatibility unverified"

    @property
    def display_title(self) -> str:
        return f"{self.title} · {self.compatibility_label}"

    @property
    def compatibility_detail(self) -> str:
        app_name = self.context_app_id or "current app"
        platform_name = {"linux": "Linux", "macos": "macOS", "windows": "Windows"}.get(
            self.context_platform, "current platform")
        return (f"Publisher declarations: {app_name} {self.declared_app_status}; "
                f"{platform_name} {self.declared_platform_status}. "
                "Spellcursor has not independently verified this combination.")


@dataclass(frozen=True, slots=True)
class ExtensionPackage:
    """Validated package metadata and its declarative actions."""

    id: str
    name: str
    version: str
    manifest_version: int
    api_version: str
    supported_apps: tuple[str, ...]
    platforms: tuple[tuple[str, str], ...]
    actions: tuple[ExtensionAction, ...]
    directory: Path
    message_provider: object | None = None

    def platform_status(self, platform: str) -> str:
        """Return the declared status, defaulting undeclared platforms to unknown."""
        return dict(self.platforms).get(_normalize_platform(platform), "unknown")

    def app_status(self, app_id: str | None) -> str:
        """Return applicability without guessing support for undeclared apps."""
        if app_id is None or not self.supported_apps:
            return "unknown"
        return "compatible" if app_id in self.supported_apps else "incompatible"

    def is_available(self, *, app_id: str | None, platform: str) -> bool:
        """Whether a valid package should contribute actions in this context."""
        return (self.platform_status(platform) != "incompatible"
                and (not self.supported_apps or app_id in self.supported_apps))


@dataclass(frozen=True, slots=True)
class ExtensionDiagnostic:
    """A package that could not be enabled, with a user-readable reason."""

    directory: Path
    message: str
    extension_id: str | None = None
    status: str = "disabled"


@dataclass(frozen=True, slots=True)
class ExtensionCatalog:
    """Built-ins, validated packages, and isolated package diagnostics."""

    packages: tuple[ExtensionPackage, ...]
    diagnostics: tuple[ExtensionDiagnostic, ...]
    app_id: str | None
    platform: str

    @property
    def actions(self) -> tuple[ActionSpec | ExtensionAction, ...]:
        """Built-in and currently applicable extension action metadata."""
        contributed = tuple(
            replace(
                action,
                declared_app_status=package.app_status(self.app_id),
                declared_platform_status=package.platform_status(self.platform),
                context_app_id=self.app_id,
                context_platform=_normalize_platform(self.platform),
            )
            for package in self.packages
            if package.is_available(app_id=self.app_id, platform=self.platform)
            for action in package.actions
        )
        host_actions = tuple(action for action in BUILTIN_ACTIONS
                             if action.category in {"appearance", "application"})
        return (*contributed, *host_actions)


BUILTIN_ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec("spellcursor.accessibility.open", "Accessibility Spellcursor", "Open the capture-method chooser without taking a screenshot.", "accessibility"),
    ActionSpec("spellcursor.capture.toggle", "Capture", "Pause or resume visible accessibility capture.", "capture"),
    ActionSpec("spellcursor.selection.mode", "Selection mode", "Choose how accessible items are added to the current selection.", "selection"),
    ActionSpec("spellcursor.pass_through", "Pass through", "Temporarily let pointer input reach the app beneath Spellcursor.", "overlay"),
    ActionSpec("spellcursor.copy_selected", "Copy selected", "Copy the selected accessible items.", "selection", "Ctrl+C"),
    ActionSpec("spellcursor.export_selected", "Export selected", "Review and export selected observations.", "selection"),
    ActionSpec("spellcursor.message.notes", "Message notes", "Open notes for the focused message.", "notes"),
    ActionSpec("spellcursor.notes.tags", "Notes and tags", "Edit notes and tags for the current selection.", "notes"),
    ActionSpec("spellcursor.history.open", "History", "Browse locally retained observations.", "history"),
    ActionSpec("spellcursor.snapshot.capture", "Snapshot", "Capture a frozen, user-visible screen snapshot.", "capture"),
    ActionSpec("spellcursor.reduce_motion.toggle", "Reduce motion", "Toggle reduced animation in Spellcursor.", "appearance"),
    ActionSpec("spellcursor.quit", "Quit Spellcursor", "Close Spellcursor.", "application"),
)

BUILTIN_ACTION_IDS = frozenset(action.id for action in BUILTIN_ACTIONS)
if BUILTIN_ACTION_IDS != _SDK_BUILTIN_ACTION_IDS:  # pragma: no cover
    raise RuntimeError("host BUILTIN_ACTION_IDS diverged from spellcursor-sdk")


def _normalize_platform(platform: str) -> str:
    value = platform.casefold()
    aliases = {"darwin": "macos", "win32": "windows", "win64": "windows"}
    value = aliases.get(value, value)
    return value if value in _PLATFORM_NAMES else "unknown"


def current_platform() -> str:
    """Return Spellcursor's normalized host platform identifier."""
    return _normalize_platform(sys.platform)


def _read_manifest_file(
    path: Path,
    *,
    match_directory_name: bool = True,
    allow_reserved_namespace: bool = False,
) -> ExtensionPackage:
    """Read a bounded regular manifest file without following symlinks or blocking on FIFOs."""
    if path.is_symlink():
        raise ManifestError("manifest must be a regular file")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        fd = os.open(path, flags)
    except OSError as error:
        raise ManifestError(f"manifest must be a regular file: {error}") from error
    try:
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ManifestError("manifest must be a regular file")
            raw = source.read(MAX_MANIFEST_BYTES + 1)
    except OSError as error:
        raise ManifestError(f"manifest is not valid UTF-8 JSON: {error}") from error
    return parse_manifest(
        raw,
        directory=path.parent,
        match_directory_name=match_directory_name,
        allow_reserved_namespace=allow_reserved_namespace,
    )


def _read_manifest(directory: Path, *, allow_reserved_namespace: bool = False) -> ExtensionPackage:
    return _read_manifest_file(
        directory / MANIFEST_FILENAME,
        match_directory_name=True,
        allow_reserved_namespace=allow_reserved_namespace,
    )


def parse_manifest(
    raw: bytes,
    *,
    directory: Path,
    match_directory_name: bool = True,
    allow_reserved_namespace: bool = False,
) -> ExtensionPackage:
    """Parse bounded UTF-8 JSON metadata via ``spellcursor_sdk.manifest``.

    ``directory`` supplies package provenance (and expected package ID when
    ``match_directory_name`` is true). No package code is imported or executed.
    """
    if not isinstance(raw, (bytes, bytearray)):
        raise ManifestError("manifest must be valid UTF-8 JSON bytes")
    manifest = validate_addon_manifest(
        bytes(raw),
        allow_reserved_namespace=allow_reserved_namespace,
    )
    extension_id = manifest["id"]
    if match_directory_name and extension_id != directory.name:
        raise ManifestError("package directory name must match its stable id")

    platforms = manifest["platforms"]
    normalized_platforms = tuple(
        (platform, platforms.get(platform, "unknown"))
        for platform in sorted(_PLATFORM_NAMES)
    )

    parsed_actions: list[ExtensionAction] = []
    for action in manifest["actions"]:
        roles_raw = action.get("target_roles")
        roles = tuple(role.strip().casefold() for role in roles_raw) if roles_raw is not None else ()
        reaction = action["reaction_label"].strip() if "reaction_label" in action else None
        shortcut = action.get("default_shortcut")
        parsed_actions.append(ExtensionAction(
            id=action["id"],
            extension_id=extension_id,
            title=action["title"].strip(),
            description=action["description"].strip(),
            workflow=tuple(action["workflow"]),
            target_roles=roles,
            reaction_label=reaction,
            section=action["section"].strip() if "section" in action else "",
            default_shortcut=shortcut.strip() if shortcut is not None else None,
        ))

    provider = None
    if "message_provider" in manifest:
        from spellcursor.extensions.message_adapters import DeclarativeMessageAdapter
        try:
            provider = DeclarativeMessageAdapter(manifest["message_provider"])
        except (TypeError, ValueError) as error:
            raise ManifestError(str(error)) from error

    return ExtensionPackage(
        id=extension_id,
        name=manifest["name"].strip(),
        version=manifest["version"],
        manifest_version=manifest["manifest_version"],
        api_version=manifest["api_version"],
        supported_apps=tuple(manifest["supported_apps"]),
        platforms=normalized_platforms,
        actions=tuple(parsed_actions),
        directory=directory,
        message_provider=provider,
    )


def discover_extensions(
    user_data_dir: str | Path,
    *,
    app_id: str | None = None,
    platform: str | None = None,
    allow_reserved_namespace: bool = False,
) -> ExtensionCatalog:
    """Discover JSON-only packages beneath ``<user_data_dir>/extensions``.

    Each child directory must be named with the package's stable id and contain
    one ``manifest.json``. Invalid packages are returned as disabled
    diagnostics; they never interrupt discovery of other packages or startup.
    ``app_id`` is a stable app identifier such as ``org.example.chat``.
    """
    root = Path(user_data_dir).expanduser() / EXTENSION_DIRECTORY
    normalized = _normalize_platform(platform or current_platform())
    packages: list[ExtensionPackage] = []
    diagnostics: list[ExtensionDiagnostic] = []
    if root.is_symlink():
        diagnostic = ExtensionDiagnostic(root, "extension directory must be a real directory")
        return ExtensionCatalog((), (diagnostic,), app_id, normalized)
    if not root.exists():
        return ExtensionCatalog((), (), app_id, normalized)
    if not root.is_dir():
        diagnostic = ExtensionDiagnostic(root, "extension directory must be a real directory")
        return ExtensionCatalog((), (diagnostic,), app_id, normalized)

    try:
        directories = list(islice(root.iterdir(), MAX_EXTENSION_ENTRIES + 1))
    except OSError as error:
        diagnostic = ExtensionDiagnostic(root, f"could not read extension directory: {error}")
        return ExtensionCatalog((), (diagnostic,), app_id, normalized)
    if len(directories) > MAX_EXTENSION_ENTRIES:
        diagnostics.append(ExtensionDiagnostic(
            root, f"scan is limited to {MAX_EXTENSION_ENTRIES} package entries"))
        directories = directories[:MAX_EXTENSION_ENTRIES]
    directories.sort(key=lambda item: item.name)
    contributed_actions = 0
    seen_action_ids: set[str] = set(BUILTIN_ACTION_IDS)
    seen_provider_keys: set[str] = set()
    for directory in directories:
        if directory.is_symlink() or not directory.is_dir():
            diagnostics.append(ExtensionDiagnostic(directory, "package entry must be a real directory"))
            continue
        try:
            package = _read_manifest(directory, allow_reserved_namespace=allow_reserved_namespace)
        except (ManifestError, OSError, ValueError, TypeError) as error:
            ext_id = (
                directory.name
                if directory.name == "spellcursor" or directory.name.startswith("spellcursor.")
                else None
            )
            diagnostics.append(ExtensionDiagnostic(directory, str(error), extension_id=ext_id))
            continue
        if package.message_provider is not None and package.message_provider.key in seen_provider_keys:
            diagnostics.append(ExtensionDiagnostic(
                directory, "Message provider identity is already owned by another extension",
                extension_id=package.id))
            continue
        if seen_action_ids.intersection(action.id for action in package.actions):
            diagnostics.append(ExtensionDiagnostic(
                directory, "Action identity collides with a built-in, bundled or earlier extension action",
                extension_id=package.id))
            continue
        if contributed_actions + len(package.actions) > MAX_TOTAL_EXTENSION_ACTIONS:
            diagnostics.append(ExtensionDiagnostic(
                directory, f"catalog action limit of {MAX_TOTAL_EXTENSION_ACTIONS} reached",
                extension_id=package.id))
            continue
        packages.append(package)
        if package.message_provider is not None:
            seen_provider_keys.add(package.message_provider.key)
        seen_action_ids.update(action.id for action in package.actions)
        contributed_actions += len(package.actions)

    return ExtensionCatalog(tuple(packages), tuple(diagnostics), app_id, normalized)


__all__ = [
    "BUILTIN_ACTIONS",
    "BUILTIN_ACTION_IDS",
    "EXTENSION_DIRECTORY",
    "SPELLCURSOR_EXTENSION_API_VERSION",
    "MANIFEST_FILENAME",
    "MANIFEST_VERSION",
    "MAX_ACTIONS_PER_EXTENSION",
    "MAX_MANIFEST_BYTES",
    "ActionSpec",
    "ExtensionAction",
    "ExtensionCatalog",
    "ExtensionDiagnostic",
    "ExtensionPackage",
    "ManifestError",
    "discover_extensions",
    "is_compatible_api_version",
    "parse_manifest",
]


def action_command(action):
    """Return the single host command represented by a menu contribution."""
    workflow = getattr(action, "workflow", ())
    return workflow[0] if len(workflow) == 1 else action.id
