# Python extension authoring SDK

This is a first, additive build-time SDK for the existing Lens JSON extension
format. It does not implement executable Python extensions. Lens still never
imports package code, and this SDK provides no sandbox or executable host.
Only run author scripts you trust: they are ordinary Python programs with the
same filesystem, network and process access as their interpreter.

## Author a package

From a Lens source checkout with Python 3.11 or newer:

```python
from pathlib import Path
from lens.extension_sdk import Action, Manifest, describe_workflow

workflow = ("lens.copy_selected", "lens.message.notes")
manifest = Manifest(
    id="example.review-tools",
    name="Review tools",
    version="1.0.0",
    supported_apps=("discord",),
    platforms=(("linux", "unknown"),),
    actions=(Action(
        id="example.review-tools.review",
        title="Review selection",
        description="Copy the current selection and open its notes.",
        workflow=workflow,
    ),),
)
print(describe_workflow(workflow).effects)
Path("manifest.json").write_text(manifest.to_json(), encoding="utf-8")
```

Use `PYTHONPATH=src python your_author_script.py` from the checkout. This writes
only the file your script explicitly chooses. Review it, then install it manually
under the user data directory at
`extensions/example.review-tools/manifest.json`, following `EXTENSIONS.md`.
Do not place the Python script in Lens expecting it to run. There is no package
installer, new dependency, startup import, or runtime integration in this slice.

`Manifest.to_json()` and `Manifest.to_dict()` validate before returning output.
`validate_manifest(raw_json)` checks an existing string through the unchanged
native discovery path in a temporary directory, cleaned up afterward. Native
validation remains the source of truth for schema keys, IDs, versions, workflow
allowlists and size limits. Invalid data raises `ManifestError`; filesystem errors
are not hidden. The SDK does not add permission fields or change manifest/API v1.
The temporary validation path never points at the user's installed extensions.

## Capability contract v1.0

`describe_workflow()` returns immutable ordered operation metadata and a sorted
unique list of potential effects. Repeated operations remain repeated. The
registry covers exactly the current native built-in allowlist; unknown operations
fail closed. Its descriptions distinguish clipboard writes, export dialogs,
notes/history interfaces, capture control, snapshot UI, selection control,
appearance changes and application closing.

This is a review contract, not a permission enforcement system. Effects belong
to Lens-owned workflows after explicit menu or shortcut invocation. Packages
receive no journal, note, clipboard, screenshot, filesystem or network data.
Opening notes or history can expose private information in the Lens UI to its
user; "no data to package" does not mean an operation has no side effects.
The export workflow currently opens the ordinary selected-observation JSON save
dialog, and does not select the private-notes or OCR-crop export variants.
The SDK does not invoke workflows, grant consent, auto-install anything, or
change existing multi-step confirmation, shortcut or compatibility behavior.
Capability metadata is deliberately not embedded in v1 manifests, whose exact
schema would reject it.

Future executable extensions need a separately designed, OS-enforced sandbox,
revocable scoped data grants, versioned IPC, bounded resource usage, an explicit
consent interface and security review before any Python code is loaded. A
subprocess or a Python wrapper alone is not such a sandbox.

## Tests and delivery scope

```sh
PYTHONPATH=src python -m unittest discover -s tests -p test_extension_sdk.py -v
```

These dependency-free tests cover native discovery round-trips, schema and size
rejection, invalid and repeated operations, immutability, compatibility metadata,
and non-execution of adjacent package Python files. They do not establish live
KDE/Discord integration, GUI behavior or an executable sandbox. Run the project's
full offscreen pytest suite separately in its configured Qt environment.

The initial implementation is based on committed source
`74c6a228542c5061f5098fe598db1a5e2c18a61e`. Only `extension_sdk.py`, its test file,
and this guide are new. Existing source and the user's local pause/UX changes
remain untouched; reconcile with the latest local checkout before integration.
