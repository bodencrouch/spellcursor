# Lens extensions

Lens discovers local extension packages from the user's application data directory at `extensions/<id>/manifest.json`. The first extension API contributes menu actions and Lens-local shortcuts through a small JSON manifest. It does not import or execute package code.

## Compatibility

Each package has a stable identifier, its own semantic version, a manifest format version, and the Lens extension API version it targets. Lens disables a package with a visible reason when its manifest is invalid or its API version does not match. App identifiers are explicit. Platform declarations use `linux`, `macos`, and `windows`; each may be `compatible`, `incompatible`, or `unknown`. An omitted platform defaults to `unknown`. Lens carries the app and platform declarations into the action menu and **Actions and shortcuts** settings. Unknown combinations are labeled **Compatibility unverified**; when both declarations say compatible, Lens labels them **Declared compatible · unverified**. These labels describe publisher metadata only; Lens does not imply that it has tested the combination.

Example:

```json
{
  "manifest_version": 1,
  "id": "example.review-tools",
  "name": "Review tools",
  "version": "1.0.0",
  "api_version": "1.0",
  "supported_apps": ["discord"],
  "platforms": {
    "linux": "unknown",
    "macos": "unknown",
    "windows": "unknown"
  },
  "actions": [
    {
      "id": "example.review-tools.copy-and-open-notes",
      "title": "Copy selection and open notes",
      "description": "Copy the current selection, then open its notes.",
      "workflow": ["lens.copy_selected", "lens.message.notes"]
    }
  ]
}
```

An action workflow can reference only Lens-owned action identifiers. It cannot contain code, shell commands, URLs, file paths, permissions, or data queries. Lens reads at most 256 KiB from any manifest, scans at most 256 package entries at startup, accepts at most 64 actions per package and caps the active contributed catalog at 512 actions. It also validates exact schema keys, stable IDs, unique action IDs, package directory identity, API version, and workflow length. A malformed or incompatible package is isolated from the rest of the catalog and reported in **Actions and shortcuts**.

## User controls

Users can hide and reorder built-in and contributed actions. Shortcuts are scoped to the active Lens window, can be remapped or cleared, and are checked for collisions with other configured Lens shortcuts and reserved selection/navigation keys. Duplicate contributed shortcuts are disabled and reported until the conflict is resolved. Context and tray menus use the same action catalog. A package remains available if its manifest is still installed locally; this release does not provide a public listing service, package installer, signer review, automatic update service, or executable plugin host.

The manifest directory is local user data. Install only packages whose source you trust. A future distribution service needs publisher identity, integrity checks, version pinning and rollback, review and reporting, and a clear record of which app and OS combinations have been tested. A signature can verify package origin and integrity; it does not prove that a package is safe.

## Runtime and trust boundary

Manifests are parsed during Lens startup; package code is never loaded. Actions run only after the user chooses them from the menu or invokes their configured shortcut. Contributed workflows call an allowlist of Lens-owned operations. Extensions do not receive the observation journal, clipboard contents, OCR image, filesystem, network, shell, or a way to invoke controls in another app. Accessible labels and OCR text remain data and are never interpreted as commands.

Future executable add-ons would need a separate process boundary plus an operating-system-enforced sandbox, narrow revocable capabilities, bounded time and memory, versioned message schemas, and explicit consent for data access or external side effects. Merely moving arbitrary code to a subprocess would not isolate it from the user's files.

## Ecosystem design references

Lens follows several established extension-platform practices: explicit API compatibility and contribution metadata in [VS Code extension manifests](https://code.visualstudio.com/api/references/extension-manifest), lazy and isolated execution guidance in the [VS Code extension host](https://code.visualstudio.com/api/advanced-topics/extension-host), incremental access grants in [Chrome's permission model](https://developer.chrome.com/docs/extensions/develop/concepts/declare-permissions), and ongoing signing and review in [Firefox's add-on distribution process](https://extensionworkshop.com/documentation/publish/signing-and-distribution-overview/). These are design references, not claims that Lens already has their marketplace, signing, or sandbox infrastructure.

## Declarative drag-over reactions

An action may optionally declare both `target_roles` and `reaction_label`:

```json
{
  "id": "example.controls.notes",
  "title": "Open notes",
  "description": "Open Lens's local notes workspace.",
  "workflow": ["lens.notes.tags"],
  "target_roles": ["push button", "button"],
  "reaction_label": "Release for local notes"
}
```

These fields must appear together. Roles are 1–16 unique, non-empty strings,
maximum 64 characters each, matched exactly after trimming and case folding.
The reaction label is plain text, maximum 72 characters. Invalid metadata
isolates/disables that package with a diagnostic. Existing version-1 manifests
without either field remain compatible and produce no custom drag reaction.

The core paints a shared accent outline and displays the first matching
reaction label. User action ordering chooses the first match, with stable action
IDs breaking ties; hidden actions do not react. On release, matching actions
appear in the target's options menu and run only when explicitly selected.
Hover, repeated movement, cancellation and merely opening the menu never execute
a workflow. The existing confirmation for multiple-step workflows still applies.
Unmatched accessible controls retain the generic outline and copy options.
Malformed and out-of-bounds probe results clear the target safely. When a probe
supplies its request point, a result for a different cursor position is rejected,
even when its broad bounds include the current pointer. This is a point freshness
check, not a guarantee of accessibility-tree freshness or ordering for repeated
requests at the same coordinates. Probes without request-point metadata rely on
current bounds containment only.

**Identity limit:** the current point probe exposes role, name, description and
bounds, not a trusted application ID. Only packages with `supported_apps: []`
can contribute these role-only reactions. App-scoped packages cannot react to a
foreign target just because Lens is capturing messages from that app. A role
match is not recognition of Discord or any other application, and is not proof
of compatibility. Platform declarations still gate availability. These actions
invoke existing Lens workflows, not clicks or commands in the target app.

The shared treatment uses the existing reduced-motion-aware feedback animation;
metadata cannot add custom drawing, animation, scripts or executable code.

## Native menu contributions

Each applicable package provides its own submenu, named by the manifest's
`name`. Its action titles are the command labels; compatibility declarations
remain in tooltips and extension details. Lens itself supplies settings, About
and Quit. The built-in workflow IDs remain the host capability allowlist,
not a second set of feature commands injected into the menu.

An action may include an optional `section` string (up to 96 characters).
Actions with the same section stay together, separated from the next section.
User ordering applies within a section. Existing version-1 manifests without
this field remain valid. Python SDK authors can pass `section=` to `Action`.

The bundled Discord package contributes selection, copy/export, notes, history
and recording commands. The Screen Capture package contributes screenshot and
capture-tool commands. Single-command contributions use shared host presentation:
selection and recording show their current state; commands requiring a selection
are disabled when empty; exporting offers the host's supported formats. Merely
opening a menu does not execute a workflow. Existing host-command preferences
migrate to their extension action IDs, including hidden commands and shortcuts.

## Message capture providers

A package may own message capture policy as well as menu actions through an optional
`message_provider` declaration. See [Message provider extensions](BUNDLED_MESSAGE_EXTENSIONS.md)
for the versioned schema, source selection, helper isolation and migration details.
