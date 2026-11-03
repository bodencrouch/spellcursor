# Bundled Python message extensions

## Implemented scope

The shipped Discord accessibility policy now lives in `lens_extensions.discord`,
not in the capture transport. Lens imports the explicitly bundled composition in
`lens_extensions` in each process. Discord remains the default, preserving current
startup, capture, shortcuts and saved identities. This is real production wiring,
not a second unused parser or a proposal. It is a focused policy extraction, not a
completed general-purpose extension platform.

The public `lens.message_adapters` contract is dependency-free and versioned as
`MESSAGE_ADAPTER_API_VERSION = 1`. An adapter supplies `key`, `display_name`,
`source_name`, `identity_name`, and three pure methods:

- `matches_application(name)` matches a host-supplied exposed application name.
- `row_identity(accessible_id)` returns `MessageIdentity(scope, message_id)` or None.
- `content_field(accessible_id, message_id)` returns text, author, source_time, or None.

Adapters must be deterministic and must not perform I/O. Their inputs are exposed
accessible strings already obtained by the host. The host retains tree traversal,
visibility, clipping, limits, process isolation, scrolling, timers, durable storage,
notes, selection and rendering. Missing rows still never imply deletion.

The public contract is deliberately separate from the JSON-authoring SDK and the
experimental trusted text runtime. No existing v1 manifest or runtime capability
is expanded. Existing `lens.accessibility.MessageIdentity`, `MessageAdapter`,
`DiscordMessageAdapter`, and `register_adapter` imports remain compatible.
Registration still only affects the current process; arbitrary third-party
registrations are not magically propagated to capture helpers.

## Trust and composition

This is **trusted bundled Python**, executing with host privileges. It is not a
sandbox, an installer, user-directory discovery, a downloaded add-on loader, or
an extension permission grant. Only the shipped `lens_extensions` composition is
loaded. Each helper rebuilds this composition instead of relying on parent memory.
Default selection and Discord-specific metadata live in that package. The host
uses their values for manifest compatibility, status messages, session sources,
and observation fallbacks. Persisted Discord scope/source/identity strings remain
unchanged, and the original startup/pause semantics are unchanged.

The one Discord import remaining in accessibility.py is a compatibility re-export;
it contains no parsing policy. Packaging explicitly includes both `lens` and
`lens_extensions`. No Discord network APIs, credentials, tokens, or JavaScript
injection are used. No live Discord interaction was performed for this change.

## Feature inventory and preservation

At baseline `81ba61f7d909ab00de93b1c677cd5234a95f3652`:

- accessibility.py's DiscordMessageAdapter matched Discord case-insensitively,
  parsed exact `chat-messages-CHANNEL-MESSAGE` identifiers, and mapped exact
  content/username/timestamp fields. These methods moved unchanged.
- read_snapshot, scroll_messages, capture_worker and AccessibilityCapture defaulted
  to the Discord key. They now use the bundled default key, with the same value.
- desktop.py selected Discord for declarative package compatibility, emitted
  Discord status text, and supplied Discord observation/session fallbacks. These
  now use bundled metadata, with identical rendered text and persisted values.
- app.py's diagnostic help named Discord. It now uses bundled display metadata.
- Core AT-SPI transport still performs bounded reads, child-detail capture,
  visibility filtering and scroll requests. Journal/spool/notes/selection behavior
  is intentionally unchanged. Existing observation and note identities remain valid.

## Missing host capabilities

A broader migration remains blocked on these explicit interfaces:

1. User-facing adapter selection and lifecycle: switching app adapters without
   stale snapshots, preserving pause state, and resolving competing providers.
2. A reviewed distribution/trust model for external Python: no untrusted adapter
   sandbox, revocation, third-party discovery or installation exists here.
3. Runtime 0.1 currently permits only `selection.read_text` and plain-text results.
   It cannot consume bounded structured accessible snapshots or return validated
   identities/fields. Do not smuggle JSON commands through its text result or
   bypass consent with automatic approval callbacks.
4. Generic default action implementation hooks: JSON packages can compose existing
   Lens workflows, but runtime Python cannot register action implementations,
   control selection/capture, render UI, or access notes/journal.
5. Structured result validation and quotas are needed before accepting untrusted
   provider output. Bundled adapters currently share the host's trust boundary.
6. Platform transport remains host-owned. Adding an app policy does not establish
   another OS's accessibility, coordinate, input, or packaging support.

## Verification

Run from the checkout:

```
PYTHONPATH=src python -m unittest discover -s tests -p test_bundled_message_adapters.py -v
PYTHONPATH=src python -m unittest discover -s tests -p 'test_extension_*.py' -v
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
```

Cloud checks: all 9 adapter tests pass with QtPy/PySide6 supplied through the
shared test dependency directory. This includes the actual host registry,
synthetic accessibility snapshot, and actual capture-worker entry/IPC in a fresh
process with only its native tree input replaced by a synthetic fixture. No live
AT-SPI bus or Discord instance is opened. Without optional Qt dependencies,
6 checks pass and 3 host checks skip cleanly. The availability guard imports
qtpy.QtCore and has regression coverage for QtPy without a usable binding and
missing shared libraries.

All 39 existing SDK/runtime checks passed. `compileall` passed. Setuptools package
discovery includes both packages, and the moved Discord adapter class is
AST-identical to the baseline. The headless bootstrap test runs a fresh isolated
interpreter without site packages and proves the helper can recreate the same
policy without parent registration.

Full project Qt/desktop regression tests, AppImage packaging, and live GUI
acceptance were not run here. Therefore code is wired and focused host/helper
acceptance passes, but full behavioral acceptance remains pending. No publication,
installation or activation occurred.
