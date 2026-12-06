"""Safe, declarative catalog for user-installed Spellcursor action packages.

Packages are JSON metadata only. They can compose a small, explicit list of
Spellcursor-owned workflows; this module never imports package code or executes a
command supplied by a package.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path
from typing import Any

MANIFEST_VERSION = 1
SPELLCURSOR_EXTENSION_API_VERSION = "1.0"
EXTENSION_DIRECTORY = "extensions"
MANIFEST_FILENAME = "manifest.json"
MAX_MANIFEST_BYTES = 256 * 1024
MAX_ACTIONS_PER_EXTENSION = 64
MAX_EXTENSION_ENTRIES = 256
MAX_TOTAL_EXTENSION_ACTIONS = 512

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_TEXT_LIMITS = {"name": 96, "title": 72, "description": 320}
_PLATFORM_NAMES = frozenset({"linux", "macos", "windows"})
_COMPATIBILITY = frozenset({"compatible", "incompatible", "unknown"})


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


class ManifestError(ValueError):
    """A manifest validation error safe to show in a package diagnostic."""


def _normalize_platform(platform: str) -> str:
    value = platform.casefold()
    aliases = {"darwin": "macos", "win32": "windows", "win64": "windows"}
    value = aliases.get(value, value)
    return value if value in _PLATFORM_NAMES else "unknown"


def current_platform() -> str:
    """Return Spellcursor's normalized host platform identifier."""
    return _normalize_platform(sys.platform)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _require_exact_keys(value: dict[str, Any], expected: set[str], where: str) -> None:
    missing = expected - value.keys()
    extra = value.keys() - expected
    if missing or extra:
        pieces = []
        if missing:
            pieces.append("missing " + ", ".join(sorted(missing)))
        if extra:
            pieces.append("unknown " + ", ".join(sorted(extra)))
        raise ManifestError(f"{where}: " + "; ".join(pieces))


def _text(value: Any, field: str) -> str:
    maximum = _TEXT_LIMITS[field]
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ManifestError(f"{field} must be non-empty text of at most {maximum} characters")
    if any(ord(character) < 32 for character in value):
        raise ManifestError(f"{field} contains a control character")
    return value.strip()


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ManifestError(f"{field} must be a stable lowercase identifier")
    return value


def _read_manifest(directory: Path) -> ExtensionPackage:
    """Read a bounded regular file, then delegate metadata validation."""
    path = directory / MANIFEST_FILENAME
    if path.is_symlink() or not path.is_file():
        raise ManifestError("manifest must be a regular file")
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_MANIFEST_BYTES + 1)
    except OSError as error:
        raise ManifestError(f"manifest is not valid UTF-8 JSON: {error}") from error
    return parse_manifest(raw, directory=directory)


def parse_manifest(raw: bytes, *, directory: Path) -> ExtensionPackage:
    """Parse bounded UTF-8 JSON metadata without filesystem access.

    ``directory`` supplies package identity and provenance only; it need not
    exist. Discovery owns file safety checks, while both discovery and the SDK
    use this parser for duplicate keys, schema, limits and compatibility.
    No package code is imported and no workflow is executed.
    """
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ManifestError(f"manifest exceeds {MAX_MANIFEST_BYTES} bytes")
    try:
        manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except ManifestError:
        raise
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ManifestError(f"manifest is not valid UTF-8 JSON: {error}") from error
    if not isinstance(manifest, dict):
        raise ManifestError("manifest root must be an object")
    expected = {"manifest_version", "id", "name", "version", "api_version",
                "supported_apps", "platforms", "actions"}
    if not expected <= manifest.keys() or manifest.keys() - expected - {"message_provider"}:
        _require_exact_keys(manifest, expected, "manifest")

    manifest_version = manifest["manifest_version"]
    if type(manifest_version) is not int or manifest_version != MANIFEST_VERSION:
        raise ManifestError(f"manifest_version must be {MANIFEST_VERSION}")
    extension_id = _identifier(manifest["id"], "id")
    if extension_id != directory.name:
        raise ManifestError("package directory name must match its stable id")
    name = _text(manifest["name"], "name")

    version = manifest["version"]
    if not isinstance(version, str) or not _SEMVER_RE.fullmatch(version):
        raise ManifestError("version must use stable three-part semantic versioning")
    api_version = manifest["api_version"]
    if api_version != SPELLCURSOR_EXTENSION_API_VERSION:
        raise ManifestError(f"api_version must be {SPELLCURSOR_EXTENSION_API_VERSION}")

    supported_apps = manifest["supported_apps"]
    if (not isinstance(supported_apps, list) or len(supported_apps) > 128
            or any(not isinstance(item, str) for item in supported_apps)):
        raise ManifestError("supported_apps must be an array of at most 128 app identifiers")
    apps = tuple(_identifier(item, "supported app id") for item in supported_apps)
    if len(set(apps)) != len(apps):
        raise ManifestError("supported_apps contains duplicate identifiers")

    platforms = manifest["platforms"]
    if not isinstance(platforms, dict) or platforms.keys() - _PLATFORM_NAMES:
        raise ManifestError("platforms may contain only linux, macos, and windows")
    normalized_platforms: list[tuple[str, str]] = []
    for platform in sorted(_PLATFORM_NAMES):
        status = platforms.get(platform, "unknown")
        if not isinstance(status, str) or status not in _COMPATIBILITY:
            raise ManifestError(f"platform status for {platform} must be compatible, incompatible, or unknown")
        normalized_platforms.append((platform, status))

    actions = manifest["actions"]
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS_PER_EXTENSION:
        raise ManifestError(f"actions must be an array of at most {MAX_ACTIONS_PER_EXTENSION} items")
    parsed_actions: list[ExtensionAction] = []
    action_ids: set[str] = set()
    for index, action in enumerate(actions):
        where = f"actions[{index}]"
        if not isinstance(action, dict):
            raise ManifestError(f"{where} must be an object")
        required = {"id", "title", "description", "workflow"}
        optional = {"default_shortcut", "target_roles", "reaction_label", "section"}
        if not required <= action.keys() or action.keys() - required - optional:
            _require_exact_keys(action, required, where)
        action_id = _identifier(action["id"], f"{where}.id")
        if not action_id.startswith(extension_id + "."):
            raise ManifestError(f"{where}.id must be namespaced beneath the package id")
        if action_id in action_ids:
            raise ManifestError(f"duplicate action id: {action_id}")
        action_ids.add(action_id)
        workflow = action["workflow"]
        if not isinstance(workflow, list) or not 1 <= len(workflow) <= 16:
            raise ManifestError(f"{where}.workflow must contain 1 to 16 built-in action ids")
        if any(not isinstance(item, str) or item not in BUILTIN_ACTION_IDS for item in workflow):
            raise ManifestError(f"{where}.workflow contains an action outside Spellcursor's built-in allowlist")
        shortcut = action.get("default_shortcut")
        if shortcut is not None and (not isinstance(shortcut, str) or not shortcut.strip()
                                     or len(shortcut) > 64):
            raise ManifestError(f"{where}.default_shortcut must be non-empty text of at most 64 characters")
        roles = action.get("target_roles")
        reaction = action.get("reaction_label")
        if ("target_roles" in action) != ("reaction_label" in action):
            raise ManifestError(f"{where}: target_roles and reaction_label must be provided together")
        if "target_roles" in action:
            if (not isinstance(roles, list) or not 1 <= len(roles) <= 16
                    or any(not isinstance(role, str) or not role.strip()
                           or len(role) > 64 or any(ord(c) < 32 for c in role)
                           for role in roles)):
                raise ManifestError(f"{where}.target_roles must contain 1 to 16 non-empty roles")
            roles = tuple(role.strip().casefold() for role in roles)
            if len(set(roles)) != len(roles):
                raise ManifestError(f"{where}.target_roles contains duplicate roles")
            reaction = _text(reaction, "title")
        parsed_actions.append(ExtensionAction(
            id=action_id,
            extension_id=extension_id,
            title=_text(action["title"], "title"),
            description=_text(action["description"], "description"),
            workflow=tuple(workflow),
            target_roles=tuple(roles or ()),
            reaction_label=reaction,
            section=_text(action["section"], "name") if "section" in action else "",
            default_shortcut=shortcut.strip() if shortcut is not None else None,
        ))

    provider = None
    if 'message_provider' in manifest:
        from .message_adapters import DeclarativeMessageAdapter
        try:
            provider = DeclarativeMessageAdapter(manifest['message_provider'])
        except (TypeError, ValueError) as error:
            raise ManifestError(str(error)) from error
        if provider.key not in apps:
            raise ManifestError('message provider key must be declared in supported_apps')

    return ExtensionPackage(
        id=extension_id,
        name=name,
        version=version,
        manifest_version=manifest_version,
        api_version=api_version,
        supported_apps=apps,
        platforms=tuple(normalized_platforms),
        actions=tuple(parsed_actions),
        directory=directory,
        message_provider=provider,
    )


def discover_extensions(
    user_data_dir: str | Path,
    *,
    app_id: str | None = None,
    platform: str | None = None,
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
    for directory in directories:
        if directory.is_symlink() or not directory.is_dir():
            diagnostics.append(ExtensionDiagnostic(directory, "package entry must be a real directory"))
            continue
        try:
            package = _read_manifest(directory)
        except (ManifestError, OSError, ValueError, TypeError) as error:
            diagnostics.append(ExtensionDiagnostic(directory, str(error)))
            continue
        if contributed_actions + len(package.actions) > MAX_TOTAL_EXTENSION_ACTIONS:
            diagnostics.append(ExtensionDiagnostic(
                directory, f"catalog action limit of {MAX_TOTAL_EXTENSION_ACTIONS} reached",
                extension_id=package.id))
            continue
        packages.append(package)
        contributed_actions += len(package.actions)

    return ExtensionCatalog(tuple(packages), tuple(diagnostics), app_id, normalized)


__all__ = [
    "BUILTIN_ACTIONS",
    "BUILTIN_ACTION_IDS",
    "EXTENSION_DIRECTORY",
    "SPELLCURSOR_EXTENSION_API_VERSION",
    "MANIFEST_FILENAME",
    "MANIFEST_VERSION",
    "ActionSpec",
    "ExtensionAction",
    "ExtensionCatalog",
    "ExtensionDiagnostic",
    "ExtensionPackage",
    "discover_extensions",
    "parse_manifest",
]


def action_command(action):
    """Return the single host command represented by a menu contribution."""
    workflow = getattr(action, 'workflow', ())
    return workflow[0] if len(workflow) == 1 else action.id

