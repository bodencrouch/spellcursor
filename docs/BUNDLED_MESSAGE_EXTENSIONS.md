# Message provider extensions

Discord owns its message policy in the `message_provider` declaration in
`src/lens_extensions/bundled/extensions/lens.discord/manifest.json`. That includes
application matching, row identifiers, conversation/message identity components,
text/author/timestamp field identifiers, viewport roles and persisted provenance.
Its actions live in the same package. `lens_extensions.discord.DiscordMessageAdapter`
is a first-party authoring wrapper around this declaration.

The core knows no Discord identifiers or default provider. Accessibility traversal,
clipping, bounded reads, isolation, scrolling, selection, storage, notes and export
are shared services operating on the provider contract. `lens.app` is the composition
root: it discovers packages, obtains the distribution default from `lens_extensions`,
and explicitly injects the chosen provider and catalog into the desktop controller.
Existing Discord scope, source and identity values remain unchanged.

## Installing another provider

Place a normal v1 extension manifest under the Lens application data directory's
`extensions/<package-id>/manifest.json`. Add the optional `message_provider` object,
and include its key in `supported_apps`. `lens.extension_sdk.Manifest` accepts the
same object and validates it before serialization. Existing action-only manifests
remain valid. A provider can contribute the same shared workflows as Discord.

Provider declaration version 1 requires these fields:

| Field | Meaning |
| --- | --- |
| `version` | Integer `1` |
| `key`, `display_name` | Unique provider key and user-facing name |
| `source_name`, `identity_name` | Observation provenance; source begins with `key-` |
| `application_names` | Exact, case-insensitive exposed application names |
| `row_prefix`, `row_separator` | Fixed row-ID prefix and one punctuation separator |
| `component_kinds` | Two to eight ID components: `digits` or ASCII `token` |
| `conversation_component`, `message_component` | Distinct zero-based component indices |
| `field_prefixes` | Exact `text`, `author`, `source_time` prefixes, followed by message ID; text also accepts up to eight distinct prefixes |
| `viewport_roles` | Exposed container roles used for clipping |

A text mapping with several prefixes collects those exposed regions in tree order.
Discord maps both its message body and accessory region so visible embed cards and
attachments remain readable when the body is above the viewport. The shared reader
expands embedded accessibility objects through AT-SPI Hypertext anchors, preserving
inline text order, visibility checks, traversal budgets and a recursion limit.
Offscreen authors or timestamps remain empty rather than being inferred.

Conversation scopes are always `provider-key:conversation-id`. Message IDs preserve
leading zeros. Declarations have bounded strings/lists and reject unknown fields,
invalid mappings and duplicate provider ownership. Installed packages cannot replace
shipped package identities, provider keys or action IDs. Platform-incompatible
providers are excluded. This deliberately supports a bounded identifier grammar;
an application with different accessibility semantics may require a new reviewed
contract version rather than executable extension code.

Select **Settings → Message Source**, or launch with `--provider KEY`.
`--list-providers` lists available sources; `--check-capture --provider KEY` runs a
content-free capture diagnostic. The desktop remembers the selected source.
Choosing **None** pauses recording and hides application-scoped actions. An
unavailable saved provider stays unavailable until another source is selected.

Switching sources flushes pending observations, respects the note draft's
Save/Discard/Cancel dialog, preserves saved selections and history, retires the old
reader and shortcuts, and rejects late callbacks from the old source. Recording
resumes for the new source only if it was already running. Failure to prepare the
replacement leaves the existing source active.

## Capture boundary and migration

Fresh capture helpers receive a canonical validated declaration over standard
input, validate it again, and instantiate the generic interpreter. They do not
import the bundled composition or load extension Python. No parent-process registry
registration is needed. Native accessibility and filesystem/network privileges
remain host-controlled; declarations grant no arbitrary executable access.

Low-level callers must pass an explicit provider to `read_snapshot`,
`scroll_messages`, `AccessibilityCapture` and `DesktopLens`. Calling without one
never silently reads Discord. In-process `register_adapter` remains available for
trusted objects, but isolated capture requires `to_declaration()`. The old
`lens.accessibility.DiscordMessageAdapter` re-export and global `DEFAULT_ADAPTER`
are removed; import the authoring wrapper from `lens_extensions.discord` when
explicitly composing Discord. Direct app-agnostic callers can use
`lens.message_adapters.DeclarativeMessageAdapter` without importing any extension.

This adds neither Discord network access nor new claims about real client or OS
compatibility. Providers consume only exposed desktop accessibility data.
