# Roadmap

The KDE Plasma implementation and AppImage are in place: a floating wand handle wraps exposed messages, supports modifier and keyboard selection, captured-version exports with structured accessible child labels, durable observed history, and private message notes with cross-conversation tags. Selected-message JSON can explicitly include private notes, observed revisions and their evidence basis; saved OCR pixels require a separate labeled choice. The Gear Lever-registered desktop entry has opened the packaged app under Xvfb. Live Discord message capture is still unverified on this host: recent checks exposed no active conversation rows. Discord accessibility backup starts automatically on first use and resumes unless paused; coverage sessions distinguish pauses, unavailable or partial trees, last successful visibility and interrupted runs. This improves continuity while Lens is running, but cannot restore messages or edits that the accessibility tree never exposes, or changes missed while Lens is closed or capture is paused. Local history can now be erased in one confirmed operation; erasing pauses capture and removes saved message, annotation, selection, coverage and screenshot-crop data. The browser prototype demonstrates the same core interaction; desktop capture depends on operating-system accessibility.

Next platform work requires separate implementation and runtime evidence:

- Grow the local, versioned extension format into a reviewed distribution ecosystem with signed packages, API migration policy, package pinning and rollback, compatibility evidence, and runtime isolation before arbitrary executable extensions are considered. The current catalog is metadata-only and supports user-configurable menu actions and Lens-local shortcuts; see [EXTENSIONS.md](EXTENSIONS.md).
- WhatsApp, Facebook Messenger and Matrix accessibility adapters where stable message identities are exposed.
- GNOME, Windows and macOS capture, floating-window behavior and packaging.
- Continuous PipeWire capture, global shortcuts and broader OCR/distribution compatibility.

The final goal is an optional communication drafting assistant. It should learn from user-confirmed preferences and explicitly chosen notes, help separate the immediate question from parked reasoning, and suggest drafts for the user to review. It must distinguish evidence from interpretation, keep private context private, and never send messages automatically. No automated diagnosis or guaranteed “perfect reply” is promised.

For clients without semantic message identities, snapshot OCR rows can be saved to the local Notes & tags journal as screenshot-and-crop-scoped observations. This provides durable user-reviewed text and annotations while preserving the distinction from a verified app message identity. When the user saves reviewed OCR rows, Lens also stores the exact selected crop with a checksum. This preserves the evidence without promoting OCR rows to verified app message IDs; image crops are local and unencrypted.

Brand names identify target workflows; they do not establish endorsement or terms-of-service compliance.

## Matrix adapter discovery — 2026-10-10

Nheko 0.12.1 is installed on the development host. In a clean, unauthenticated Xvfb profile, its app node did not appear in the AT-SPI desktop tree even after enabling both Qt AT-SPI status properties. This is limited to that headless environment; it is not evidence that every Nheko installation or Matrix client is inaccessible.

The upstream [Nheko message timeline](https://github.com/Nheko-Reborn/nheko/blob/master/resources/qml/MessageView.qml) is a virtualized Qt Quick `ListView`; it uses a room model, and its message action controls read `eventId` from the internal model. `MessageView.qml` has no `Accessible.*` declarations. Qt's [AT-SPI requirements](https://doc.qt.io/qt-6/qaccessible.html) also require accessibility status to be enabled. Our clean-profile trial set both status flags, but still observed no Nheko app node.

Result: Lens has no verified semantic Matrix message adapter yet. The generic cross-app wand can act on named accessible controls, and snapshot/OCR remains available for visible content, but neither result supplies a durable Matrix event ID. Before adding persistent message notes or version history for Matrix, verify a real Nheko timeline through the desktop accessibility bus and confirm that each exposed row carries a stable event identifier. If the client does not expose one, keep Matrix in visual snapshot mode and label its weaker identity guarantees.

## Element Web accessibility probe

An unauthenticated Element Web public-room view was opened in isolated Chromium on Xvfb with renderer accessibility enabled and no DevTools or page-script injection. Host AT-SPI returned three Chromium roots and a complete 1,497-node traversal, including 16 unnamed `article` nodes and 315 static-text nodes. The bounded scan found no Matrix `$event_id`-shaped identifier in accessible ID attributes, names or descriptions. It did not map static text back to message rows, so it is not evidence of a message adapter or exportable message content.

Result: Element Web reaches the OS accessibility layer in this environment, but persistent message identity and row-content mapping remain unverified. Keep it on the screenshot/OCR path until both are proven from the accessible tree; do not persist the visible row index as a Matrix event identity.

## Cross-client adapter gates — 2026-10-09

Element Web/Desktop is the next Matrix client to evaluate, rather than treating the Nheko result as representative of every Matrix client. Element's official documentation identifies Web and Electron Desktop clients and lists Linux, Windows and macOS as supported desktop environments. Element also documents screen-reader labeling and keyboard-navigation work. Those facts justify a live accessibility-tree trial, but do not establish that stable message event IDs are exposed through the OS tree. See [Element Web/Desktop support](https://web-docs.element.dev/) and [Element's accessibility notes](https://element.io/blog/element-is-accessible-by-design/).

Matrix events have protocol-level `event_id` fields, and the Matrix SDK can expose them. Lens must not obtain them by calling the SDK, reading client internals, or using authenticated Matrix APIs: the intended boundary remains the operating-system accessibility tree. If Element does not expose a stable event ID there, keep its messages in user-reviewed screenshot/OCR capture with capture-scoped identity. See the [Matrix Client-Server Specification](https://github.com/matrix-org/matrix-spec/blob/main/content/client-server-api/_index.md).

For WhatsApp, the current official desktop download page lists Windows and macOS apps and directs other operating systems to WhatsApp Web. Therefore KDE's first WhatsApp candidate is the user's browser session, observed through AT-SPI; later Windows/macOS trials should evaluate the official desktop clients. The existence of mobile screen-reader features does not establish stable message identities on desktop. Validate exposed row role, author/text, bounds, edit behavior and persistence before claiming a message adapter. See [WhatsApp Desktop and Web availability](https://www.whatsapp.com/download/desktop) and [WhatsApp accessibility features](https://faq.whatsapp.com/3614672068767202/).

The current host has Nheko but no installed Element or WhatsApp desktop executable on `PATH`; GNOME Shell/Mutter are not installed. Element Web's unauthenticated Chromium tree was observed, but no message adapter was verified. WhatsApp Web, Messenger, GNOME, Windows and macOS runtime behavior remain unverified; each remains unimplemented until its target UI can be exercised through the platform accessibility API and the same identity/provenance checks as Discord.

## Final stage — preference-grounded reply drafting

Only after the supported-client adapters, message history, notes/tags, and exports have been validated, Lens may offer optional reply drafts grounded in preferences the user deliberately provides and the specific conversation context they select. Drafting must distinguish observed message content from Lens-authored suggestions, keep an editable and discardable result, and never send a message, press a send control, or change the target app's composer on its own. Any transfer into the target app remains an explicit user action. User preferences must be inspectable, editable, resettable, and opt-in; Lens must not infer a diagnosis or present speculation about a conversation participant as fact.
