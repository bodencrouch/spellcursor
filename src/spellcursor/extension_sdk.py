"""Python authoring helpers for Spellcursor's existing JSON-only extension API.

This is a build-time SDK, not an executable extension host or sandbox. Python
author scripts run with their author's normal privileges, outside Spellcursor.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from typing import Any

from .extensions import (
    BUILTIN_ACTION_IDS,
    EXTENSION_DIRECTORY,
    SPELLCURSOR_EXTENSION_API_VERSION,
    MANIFEST_FILENAME,
    MANIFEST_VERSION,
    MAX_MANIFEST_BYTES,
    ManifestError,
    discover_extensions,
)

CAPABILITY_CONTRACT_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class OperationCapability:
    """Describes a Spellcursor-owned operation, not a grant to extension code.

    Effects describe what Spellcursor may do after explicit action invocation. No
    operation returns the user's data to a package. User interfaces may allow
    further choices; this metadata does not replace those choices or consent.
    """

    operation: str
    effects: tuple[str, ...]
    description: str


OPERATION_CAPABILITIES = MappingProxyType({
    item.operation: item for item in (
        OperationCapability("spellcursor.accessibility.open", ("accessibility.ui",),
                            "Open host-owned frozen and opt-in live accessibility tools. No capture, pixels or data are granted to the package; live capture requires separate per-run confirmation in the host."),
        OperationCapability("spellcursor.capture.toggle", ("capture.control",),
                            "Pause or resume Spellcursor observation capture."),
        OperationCapability("spellcursor.selection.mode", ("selection.control",),
                            "Enter Spellcursor selection mode."),
        OperationCapability("spellcursor.pass_through", ("selection.control",),
                            "Leave selection mode and pass input through."),
        OperationCapability("spellcursor.copy_selected", ("clipboard.write",),
                            "Spellcursor copies selected text to the system clipboard."),
        OperationCapability("spellcursor.export_selected", ("export.dialog",),
                            "Open Spellcursor's selected-observation JSON save dialog."),
        OperationCapability("spellcursor.message.notes", ("notes.ui",),
                            "Open the focused message's private notes in Spellcursor."),
        OperationCapability("spellcursor.notes.tags", ("notes.ui",),
                            "Open Spellcursor's notes and tags interface."),
        OperationCapability("spellcursor.history.open", ("history.ui",),
                            "Open Spellcursor's local observation history interface."),
        OperationCapability("spellcursor.snapshot.capture", ("snapshot.ui",),
                            "Open Spellcursor's snapshot interface and start screen capture."),
        OperationCapability("spellcursor.reduce_motion.toggle", ("appearance.control",),
                            "Toggle Spellcursor's reduced motion setting."),
        OperationCapability("spellcursor.quit", ("application.close",),
                            "Ask Spellcursor to close."),
    )
})


@dataclass(frozen=True, slots=True)
class CapabilityReport:
    """Review metadata only: it is neither persisted consent nor enforcement."""

    contract_version: str
    operations: tuple[OperationCapability, ...]
    effects: tuple[str, ...]
    executes_package_code: bool = False
    exposes_data_to_package: bool = False


def describe_workflow(workflow: tuple[str, ...] | list[str]) -> CapabilityReport:
    """Describe ordered operations and their unique effects, failing closed.

    Duplicates remain in operations because repeated toggles have different
    behavior from a single invocation. No operation is run by this function.
    """
    if not isinstance(workflow, (tuple, list)) or not 1 <= len(workflow) <= 16:
        raise ManifestError("workflow must contain 1 to 16 built-in action ids")
    if any(not isinstance(item, str) or item not in BUILTIN_ACTION_IDS
           or item not in OPERATION_CAPABILITIES for item in workflow):
        raise ManifestError("workflow contains an operation outside the SDK contract")
    operations = tuple(OPERATION_CAPABILITIES[item] for item in workflow)
    effects = tuple(sorted({effect for item in operations for effect in item.effects}))
    return CapabilityReport(CAPABILITY_CONTRACT_VERSION, operations, effects)


def validate_manifest(raw: str) -> None:
    """Validate JSON using the unchanged native discovery/validation path.

    Only a temporary, isolated manifest is written. This never installs a
    package, executes a workflow or imports package code. Duplicate JSON keys,
    exact schema keys, limits and API compatibility remain native decisions.
    Raises ManifestError for invalid metadata; filesystem failures propagate.
    """
    if not isinstance(raw, str):
        raise ManifestError("manifest must be UTF-8 JSON text")
    try:
        encoded = raw.encode("utf-8")
    except UnicodeError as error:
        raise ManifestError("manifest must be UTF-8 JSON text") from error
    if len(encoded) > MAX_MANIFEST_BYTES:
        raise ManifestError(f"manifest exceeds {MAX_MANIFEST_BYTES} bytes")
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ManifestError("manifest must be valid JSON") from error
    # Validate before using the identifier as a temporary directory component.
    package_id = value.get("id") if isinstance(value, dict) else None
    if not isinstance(package_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,127}", package_id):
        raise ManifestError("id must be a stable lowercase identifier")
    with TemporaryDirectory(prefix="spellcursor-sdk-") as temporary:
        directory = Path(temporary) / EXTENSION_DIRECTORY / package_id
        directory.mkdir(parents=True)
        (directory / MANIFEST_FILENAME).write_bytes(encoded)
        catalog = discover_extensions(temporary)
        if catalog.diagnostics:
            raise ManifestError(catalog.diagnostics[0].message)
        if len(catalog.packages) != 1:
            raise ManifestError("manifest did not produce one valid package")


@dataclass(frozen=True, slots=True)
class Action:
    """One declarative action. Use fully qualified, package-prefixed IDs."""

    id: str
    title: str
    description: str
    workflow: tuple[str, ...]
    default_shortcut: str | None = None
    section: str | None = None

    def to_dict(self) -> dict[str, Any]:
        value = {"id": self.id, "title": self.title,
                 "description": self.description, "workflow": list(self.workflow)}
        if self.section is not None:
            value["section"] = self.section
        if self.default_shortcut is not None:
            value["default_shortcut"] = self.default_shortcut
        return value


@dataclass(frozen=True, slots=True)
class Manifest:
    """Author a v1 JSON manifest without adding runtime permission fields."""

    id: str
    name: str
    version: str
    actions: tuple[Action, ...]
    supported_apps: tuple[str, ...] = ()
    platforms: tuple[tuple[str, str], ...] = ()
    message_provider: dict | None = None

    def to_json(self) -> str:
        """Return deterministic native-compatible JSON, or raise ManifestError."""
        if len(dict(self.platforms)) != len(self.platforms):
            raise ManifestError("platforms contains duplicate identifiers")
        value = {
            "manifest_version": MANIFEST_VERSION,
            "id": self.id, "name": self.name, "version": self.version,
            "api_version": SPELLCURSOR_EXTENSION_API_VERSION,
            "supported_apps": list(self.supported_apps),
            "platforms": dict(self.platforms),
            "actions": [action.to_dict() for action in self.actions],
        }
        if self.message_provider is not None:
            value['message_provider'] = self.message_provider
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        validate_manifest(raw)
        return raw

    def to_dict(self) -> dict[str, Any]:
        """Return a fresh validated dictionary; mutations cannot affect this object."""
        return json.loads(self.to_json())


__all__ = ["Action", "Manifest", "ManifestError", "validate_manifest",
           "describe_workflow", "CapabilityReport", "OperationCapability",
           "OPERATION_CAPABILITIES", "CAPABILITY_CONTRACT_VERSION"]
