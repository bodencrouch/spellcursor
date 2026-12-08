"""SDK and host manifest parity checks."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from spellcursor_sdk import (
    AddonAction,
    AddonManifest,
    BUILTIN_ACTION_IDS as SDK_BUILTIN_ACTION_IDS,
    ManifestError,
    OPERATION_CAPABILITIES,
    describe_workflow,
    validate_addon_manifest,
)
from spellcursor.extensions.catalog import (
    BUILTIN_ACTION_IDS,
    MAX_MANIFEST_BYTES,
    discover_extensions,
)


def example():
    return AddonManifest(
        id="example.review-tools",
        name="Review tools",
        version="1.0.0",
        supported_apps=("example-chat",),
        actions=(
            AddonAction(
                id="example.review-tools.review",
                title="Review selection",
                description="Copy selection and open notes.",
                workflow=("spellcursor.copy_selected", "spellcursor.message.notes"),
                default_shortcut="Ctrl+Alt+R",
            ),
        ),
    )


class ManifestTests(unittest.TestCase):
    def test_sdk_and_host_share_exact_builtin_allowlist(self):
        self.assertEqual(SDK_BUILTIN_ACTION_IDS, BUILTIN_ACTION_IDS)

    def test_round_trip_through_unchanged_native_discovery(self):
        manifest = example()
        with tempfile.TemporaryDirectory() as root:
            package = Path(root) / "extensions" / manifest.id
            package.mkdir(parents=True)
            (package / "manifest.json").write_text(manifest.to_json(), encoding="utf-8")
            # Even an adjacent Python file must never be imported by discovery.
            (package / "__init__.py").write_text("raise AssertionError('must not run')")
            catalog = discover_extensions(root, app_id="example-chat", platform="linux")
            self.assertEqual(catalog.diagnostics, ())
            self.assertEqual(len(catalog.packages), 1)
            native = catalog.packages[0]
            self.assertEqual(native.id, manifest.id)
            self.assertEqual(native.actions[0].workflow, manifest.actions[0].workflow)
            self.assertEqual(native.platform_status("linux"), "unknown")
            self.assertEqual(native.actions[0].default_shortcut, "Ctrl+Alt+R")
            ext_action = next(a for a in catalog.actions if a.id == manifest.actions[0].id)
            self.assertIn("Compatibility unverified", ext_action.display_title)
            host_only = discover_extensions(Path(root) / "empty", app_id="other").actions
            self.assertEqual(discover_extensions(root, app_id="other").actions, host_only)

    def test_deterministic_serialization_and_independent_dict(self):
        manifest = example()
        self.assertEqual(manifest.to_json(), manifest.to_json())
        value = manifest.to_dict()
        value["actions"][0]["workflow"].append("shell.exec")
        self.assertEqual(len(manifest.to_dict()["actions"][0]["workflow"]), 2)

    def test_optional_shortcut_omitted(self):
        manifest = example()
        manifest = replace(manifest, actions=(replace(manifest.actions[0], default_shortcut=None),))
        self.assertNotIn("default_shortcut", manifest.to_dict()["actions"][0])

    def test_duplicate_platforms_rejected_before_dictionary_conversion(self):
        with self.assertRaises(ManifestError):
            replace(example(), platforms=(("linux", "unknown"), ("linux", "compatible"))).to_json()

    def test_reject_invalid_manifest_fields(self):
        cases = (
            ("id", "../outside"), ("id", "/tmp/outside"), ("id", ""),
            ("id", "a" * 129), ("name", ""), ("name", "bad\nname"),
            ("version", "1.0"), ("api_version", "2.0"),
            ("manifest_version", True), ("supported_apps", ["example-chat", "example-chat"]),
            ("platforms", {"linux": "verified"}), ("platforms", {"plan9": "unknown"}),
            ("actions", [{}]), ("entrypoint", "plugin:run"),
            ("permissions", ["filesystem"]),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                data = example().to_dict()
                data[key] = value
                with self.assertRaises(ManifestError):
                    validate_addon_manifest(json.dumps(data))

    def test_reject_bad_actions_and_workflows(self):
        cases = (
            ("id", "another.action"), ("title", "x" * 73),
            ("workflow", []), ("workflow", ["spellcursor.quit"] * 17),
            ("workflow", ["shell.exec"]), ("workflow", ["https://example.com"]),
            ("workflow", ["spellcursor.history.read"]), ("workflow", [True]),
            ("workflow", "spellcursor.quit"), ("default_shortcut", ""),
            ("code", "print('hello')"),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                data = example().to_dict()
                data["actions"][0][key] = value
                with self.assertRaises(ManifestError):
                    validate_addon_manifest(json.dumps(data))

    def test_action_count_and_duplicate_ids(self):
        data = example().to_dict()
        for count in (2, 65):
            data["actions"] = [example().to_dict()["actions"][0]] * count
            with self.assertRaises(ManifestError):
                validate_addon_manifest(json.dumps(data))

    def test_duplicate_json_keys_are_rejected_by_validator(self):
        raw = example().to_json()
        raw = raw.replace('"manifest_version": 1', '"manifest_version": 1, "manifest_version": 1')
        with self.assertRaisesRegex(ManifestError, "duplicate JSON key"):
            validate_addon_manifest(raw)

    def test_invalid_json_unicode_and_size(self):
        for raw in (None, b"{}", "[]", "null", "{", "\ud800",
                    " " * (MAX_MANIFEST_BYTES + 1), "[" * 2000):
            with self.subTest(raw_type=type(raw)):
                with self.assertRaises(ManifestError):
                    validate_addon_manifest(raw)

    def test_limits_apply_to_utf8_bytes(self):
        raw = example().to_json().rstrip() + " " * MAX_MANIFEST_BYTES
        with self.assertRaises(ManifestError):
            validate_addon_manifest(raw)
        # Multibyte text fits the byte cap in a normal valid manifest.
        validate_addon_manifest(replace(example(), name="Révision 📝").to_json())

    def test_no_paths_created_for_invalid_identifier(self):
        data = example().to_dict()
        data["id"] = "../escape"
        sandbox = Path(tempfile.mkdtemp())
        try:
            before = sorted(sandbox.iterdir())
            with patch("tempfile.TemporaryDirectory") as temporary:
                with self.assertRaises(ManifestError):
                    validate_addon_manifest(json.dumps(data))
                temporary.assert_not_called()
            self.assertEqual(sorted(sandbox.iterdir()), before)
        finally:
            sandbox.rmdir()


class CapabilityTests(unittest.TestCase):
    def test_complete_mapping_of_native_allowlist(self):
        self.assertEqual(set(OPERATION_CAPABILITIES), set(BUILTIN_ACTION_IDS))
        for operation in BUILTIN_ACTION_IDS:
            report = describe_workflow([operation])
            self.assertEqual(report.contract_version, "1.0")
            self.assertTrue(report.effects)
            self.assertFalse(report.executes_package_code)
            self.assertFalse(report.exposes_data_to_package)

    def test_order_and_duplicates_preserved(self):
        workflow = ["spellcursor.capture.toggle", "spellcursor.copy_selected", "spellcursor.capture.toggle"]
        report = describe_workflow(workflow)
        self.assertEqual(tuple(op.operation for op in report.operations), tuple(workflow))
        self.assertEqual(report.effects, ("capture.control", "clipboard.write"))

    def test_unknown_operations_and_invalid_sequences_fail_closed(self):
        for workflow in ([], ["spellcursor.quit"] * 17, ["shell.exec"], [None],
                         "spellcursor.quit", {"spellcursor.quit"}, ["filesystem.read"]):
            with self.subTest(workflow=workflow):
                with self.assertRaises(ManifestError):
                    describe_workflow(workflow)

    def test_capability_registry_is_read_only(self):
        with self.assertRaises(TypeError):
            OPERATION_CAPABILITIES["shell.exec"] = OPERATION_CAPABILITIES["spellcursor.quit"]

    def test_capability_metadata_not_added_to_native_manifest(self):
        self.assertEqual(set(example().to_dict()), {
            "id", "name", "version", "manifest_version", "api_version",
            "supported_apps", "platforms", "actions",
        })


if __name__ == "__main__":
    unittest.main()
