# Bundled Discord extension

Discord's application-specific accessible identifiers live in the shipped
`lens_extensions.discord.DiscordMessageAdapter`, implementing the public
`lens.message_adapters.MessageAdapter` protocol. Capture traversal, visibility
filtering, storage, permissions and UI remain host responsibilities. This is a
trusted bundled adapter, not arbitrary third-party code discovery.

The bundled `lens.discord` action package is authored with the public
`lens.extension_sdk.Manifest` and `Action` helpers. It is discovered through the
same manifest parser as other declarative packages and appears in Discord's
Lens menu and Actions and shortcuts settings:

- **Discord · Message notes** invokes `lens.message.notes` for the focused message.
- **Discord · Copy selected messages** invokes `lens.copy_selected` for the
  current selection and writes the system clipboard only on invocation.
- **Discord · Export selected messages** invokes `lens.export_selected`, opening
  the host's JSON save dialog. The user still chooses whether and where to save.

The package reads no journal, notes, clipboard, screen or export data. It executes
no Python and introduces no permission grants. Existing host operations enforce
selection and note/export behavior. These actions initially coexist with the
generic host actions; they do not replace their saved shortcuts. Additional export
formats and private-note/crop choices remain in the existing host export menu.

The package declares Discord app context, Linux compatibility, and unknown
Windows/macOS support. Compatibility metadata is descriptive, not platform
certification or authorization. The package is not shown for a known unrelated
app context. Bundled package/action identities remain reserved even if a shipped
manifest is missing or invalid; user packages cannot impersonate them.

The separately approved selected-text Python extension is a different interface.
Discord notes/copy/export do not use that unsandboxed runner or grant it data.
