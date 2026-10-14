# Platform accessibility adapter contract

**Status:** the shared AT-SPI message-adapter seam is implemented; Discord is the only shipped semantic adapter. No non-Discord application adapter or non-KDE runtime is claimed as verified.

Lens should share its observation model and user workflows across platforms while keeping accessibility-tree access and desktop-window behavior behind platform adapters. A platform adapter is a read-only source of information the active application already exposes to assistive technology. It does not invoke controls, write into another application's UI, inspect app internals, or manufacture missing message fields.

The current Linux implementation defines `MessageAdapter` and `MessageIdentity` in `src/lens/accessibility.py`. `DiscordMessageAdapter` supplies Discord's exposed row/field identifiers; traversal, bounds clipping, child metadata limits and completeness handling stay in the shared AT-SPI reader. Adapter-provided source and identity labels flow with the row into the existing observation journal. New adapters must be registered in the reader process and must only return an identity when it is actually exposed and stable.

## Normalized observations

The shared layer consumes bounded observations with:

- source platform and application identity;
- the observed window and conversation scope, when exposed;
- an exact message identity only when the application exposes one;
- captured text, author, timestamp and supported accessible child details;
- screen-coordinate bounds for visible, showing elements;
- observation time, completeness and truncation state.

An adapter must distinguish an exact source identifier from an ephemeral row key. If an app exposes no stable message ID, Lens may offer a visible snapshot or transient selection, but must not persist it as if it could reliably reattach after the row unloads. Missing author, time, content or metadata stays missing. Selection and notes remain attached to the captured version and identity evidence rather than being silently retargeted to a neighboring row.

Each adapter should provide bounded point hit-testing, bounded observation of the user-selected application/window, cancellation and timeout behavior, and change notifications or polling. It should report permission denial, unavailable providers, off-screen/non-showing controls, and incomplete trees as explicit states. Screen-space coordinates must be normalized before the overlay uses them.

## Platform boundaries

| Target | Accessibility source | Separate work still required |
| --- | --- | --- |
| KDE Plasma | AT-SPI already used by the Linux capture path | Live Discord and browser proof with the host accessibility bus; compositor behavior remains a separate window/overlay concern. |
| GNOME | AT-SPI | Validate GNOME Shell window discovery, coordinate mapping, overlay stacking and input behavior; do not assume KDE compositor behavior carries over. |
| Windows | UI Automation client API | Implement a native client and test provider variability, dynamic trees, property caching, cancellation and desktop-coordinate behavior. |
| macOS | AXUIElement / Accessibility API | Implement a native client, handle per-process accessibility permission and API-disabled/unresponsive errors, and validate coordinate transforms and overlay behavior. |

AT-SPI's accessible hierarchy exposes roles and properties such as name and description; component extents are meaningful for elements that are visible and showing. Microsoft UI Automation similarly exposes elements through a provider-backed tree and standardizes properties and control patterns, but the tree is dynamic and provider support varies. Apple's AXUIElement represents accessible objects and their hierarchy, display positions and actions; access may fail when the API is disabled or the target does not respond. These similarities support a normalized observation model, not an assumption that any two applications expose the same message semantics.

## Verification gates

An adapter is not considered delivered by compiling or by parsing a synthetic tree alone. Before marking a platform/app combination supported, verify:

1. A harmless fixture proves roles, accessible names, bounds, tree mutation, unloaded rows, missing identifiers, truncation, timeouts and permission denial.
2. The real application exposes the expected conversation rows through the supported platform API, and any persistent identity is directly observed in that tree.
3. A human-selected target can be wrapped; scrolling the row out and back into the viewport restores the same selection only when the same stable identity reappears.
4. No hidden-window traversal, developer tooling, injected script, account token or provider action invocation is used.
5. Exports preserve captured provenance and clearly label unavailable data; uncertain identities remain transient.
6. The desktop package launches through its platform's ordinary installation path and is tested with the target compositor/window manager.

An app/platform pair that does not pass these checks stays marked unverified. Visual recognition can still be offered as a separate, explicitly lower-fidelity mode; OCR text must not be represented as native message data.

## Primary references

- [AT-SPI2 API reference](https://docs.gtk.org/atspi2/) and [component extents](https://gnome.pages.gitlab.gnome.org/at-spi2-core/libatspi/method.Component.get_extents.html)
- [Microsoft UI Automation client overview](https://learn.microsoft.com/en-us/windows/desktop/WinAuto/uiauto-clientsoverview) and [tree overview](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-treeoverview)
- [Apple AXUIElement reference](https://developer.apple.com/documentation/applicationservices/axuielement)
