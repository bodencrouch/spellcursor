# Default-available accessibility extension

Normal `lens` startup retains the Discord overlay and observation behavior.
The bundled Screen Capture extension provides **Capture Screenshot…** and
**Capture Tools…** in its wand/tray submenu. Saved command ordering, visibility
and shortcuts still apply within extension menus.
Its capture-method chooser opens without taking any screenshot. Selecting a
method also does not capture. Only the explicit capture button does so.

The chosen X11 method captures the full single-screen desktop without a system
picker, with a prominent warning. Portal is a separately chosen method, never
an automatic fallback. Unsupported X11 configurations fail closed. A frozen
review window then supports selection, panning, magnification, local OCR and
separately approved selected-text execution. Closing this tool does not quit the
Discord overlay. Closing Lens also closes/cancels the accessibility tool.

## Public extension contract

The bundled `lens.accessibility` JSON manifest was authored/validated with the
same `lens.extension_sdk.Manifest` and `Action` API available to other authors.
It is loaded through normal declarative discovery and invokes the allowlisted
host operation `lens.accessibility.open`. Its capability report has only the
`accessibility.ui` effect: it opens UI and does not grant capture or return data.
No package Python code executes. Screenshot pixels remain host-owned. The
selected-text runtime retains its separate exact-source and one-run code/data
approval. A package cannot bypass those prompts by invoking this UI operation.

Shipped and user catalogs are merged without allowing user packages to replace
the bundled package or action identities. Ancestor package IDs do not bypass
this protection; collisions with host built-ins or already merged action IDs
also disable the conflicting package. Existing third-party manifest validation/discovery and
Discord adapter composition remain intact. Other extension authors can invoke
the same UI operation; no special screenshot grant is provided to this bundle.

## Distribution and verification limits

The overlay lives under `lens`, not `examples`, and the manifest is packaged
under `lens_extensions/bundled`. The wheel includes both. The old source launcher
is a compatibility wrapper; `lens-accessibility` is an additional installed
entry point. AppImage data configuration includes the manifest, but no actual
AppImage build was performed for this change. The previously integrated frozen-worker and AT-SPI packaging remain unchanged;
packaged selected-text availability gates still apply.

Only quick inline checks were used, as requested: public SDK capability coverage,
bundled catalog ordering, normal DesktopLens action invocation/reopen, backend
selection without capture, Python compilation, local wheel build and inspection,
and importing/opening the chooser from the extracted wheel outside the repo.
No tests or suites were added/run. No additional live desktop screenshot was
attempted. Existing Discord observation was represented by an inert source in
the inline UI check. Native compositor behavior and packaged AppImage execution
were not revalidated in this step.


## Explicit live choice

The same chooser now includes **Live X11 region magnifier**. **Open live
magnifier** opens a stopped viewer, not a stream. Choose an area, then Start
and accept the existing per-run ongoing-capture warning. Switching modes or
closing the parent accessibility control stops and clears the live view.
Closing live mode alone does not quit normal Lens/Discord observation.
The public extension operation still grants only UI access, never live pixels.
See [live X11 scope and limits](LIVE_X11.md), including the partial native
verification record. No additional capture or automated suite was used for this
packaged integration.
