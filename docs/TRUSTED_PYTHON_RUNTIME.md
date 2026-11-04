# Trusted Python runtime, experimental API 0.1

This adds a small executable vertical slice alongside the JSON authoring SDK:
one explicitly chosen, trusted Python file receives an optional selected-text
snapshot and returns plain text. It does not change Lens startup, manifest
discovery, menus, shortcuts, the observation journal, or the existing v1 schema.
This is a terminal/library proof of the execution contract, not desktop UI
integration or a package ecosystem. The earlier authoring SDK remains JSON-only.

## Trust boundary: there is no OS sandbox

Only run code you trust. A Python subprocess retains the user's privileges and
can read/change files, access the network, or execute other programs. The new
capabilities control only which data the host explicitly supplies; they cannot
prevent Python from bypassing the cooperative API or reading the journal through
the filesystem. No capability grant makes untrusted code safe.

The runner clears inherited environment variables, starts in a disposable working
directory, disables Python site initialization, and uses an isolated interpreter.
These reduce accidental ambient inputs; they are not a security sandbox. The
temporary directory is not a restricted filesystem view. There is no memory/CPU
quota, network restriction, syscall filter, read-only filesystem, or adversarial
process containment. Do not use this with downloaded or otherwise untrusted code.

## Try the vertical slice with synthetic text

On a POSIX host, from a source checkout:

```sh
printf 'One small synthetic selection\n' > /tmp/lens-example-selection.txt
PYTHONPATH=src python -m lens.extension_runtime \
  examples/extensions/count_selected_words.py \
  --selection-file /tmp/lens-example-selection.txt
```

The terminal shows the exact JSON-escaped source, its SHA-256 digest, the requested
capabilities and the unsandboxed-code warning. It requires the exact phrase
`run unsandboxed Python` for each execution, then separately asks for
`share selected text`. Enter or EOF denies. There is no command-line switch to
skip these prompts. The example returns a word count when both are approved.
The whole selected input file is supplied, not a hidden UI selection: use only
the text you intend to share with this trusted script. Result output is
JSON-escaped to keep terminal controls inert.

Running without `--selection-file` requests no data capabilities. In that mode,
an extension returning constant text works, while `read_selection_text()` raises
`PermissionError`. No clipboard, journal or history fallback exists.

## Extension contract

```python
def run(context):
    text = context.read_selection_text()
    return text.upper()
```

The source file must be a regular UTF-8 file, at most 64 KiB. It defines
`run(context)` and returns a string, at most 16 KiB of UTF-8. Standard-library
imports are supported. Installed third-party packages are not part of this
initial contract. The `ExtensionContext` protocol in `lens.extension_runtime`
is available to the host for typing; extension functions can use the context
without importing Lens in the isolated worker.

- `context.capabilities` is a frozen set of this run's grants.
- `context.read_selection_text()` requires `selection.read_text` and returns the
  explicitly supplied snapshot, at most 32 KiB of UTF-8.
- There are no host APIs for arbitrary file access, network requests, journal
  queries, actions, notes, screenshots, clipboard reads, or background events.
  Python itself still has OS access, as described above.
- Text results are data. A host must display them as plain text, never evaluate
  them as code, render them as trusted HTML, or turn them into commands/actions.

## Host-side approval contract

`run_extension(path, approve=callback, ...)` reads the source once, hashes the
exact bytes, and sends `ReviewRequest` to the trusted host callback. The host
must show the warning and requested data access and obtain informed consent.
Only an `Approval` with the exact digest and `allow_unsandboxed_code=True` can
execute; mismatched digests, extra grants, empty decisions and cancellation deny.
There is no approval cache. The source snapshot that was approved is executed
even if the file changes during the prompt.

The optional `selected_text_provider` is called only after code approval and the
specific selection grant. Unknown capability names fail before prompting. A
denied selection grant still permits already-approved code to run without that
data; the context read method then raises `PermissionError`. The callback is
trusted host code, not a security authority untrusted extensions may invoke.
Per-run consent is enforced in the supplied terminal interface. Integrators
must not replace it with an always-approve callback for user-supplied add-ons.

## Failure handling and limits

The worker has a default 5-second wall deadline (host-configurable up to 60),
bounded combined stdout/stderr reads of 128 KiB, and bounded returned text.
The parent ignores incidental printing as a result, reports error type names
without tracebacks/exception messages, and validates the response shape.
Statuses are `ok`, `denied`, `error`, `timeout`, and `output_limit`. Invalid
configuration and host provider/filesystem failures raise to the host.

On timeout or completion the runner attempts process-group cleanup. This also
handles ordinary child processes retaining inherited output pipes. Arbitrary
code can escape a process group, consume memory or affect files before timeout;
cleanup is not containment. POSIX is explicitly required in this slice. Windows
support and OS-enforced sandboxing remain unimplemented. A production untrusted
extension host requires both a separate security design and adversarial tests.

## Verification and scope

```sh
PYTHONPATH=src python -m unittest discover -s tests -p 'test_extension_*.py' -v
```

Tests cover explicit denial before import/data access, separate selected-text
consent, digest mismatch and source replacement, invalid capabilities, input
bounds, output limits, crashes, timeouts, inherited pipes, incidental printing,
environment filtering, CLI prompts and unchanged declarative discovery. Tests
execute only synthetic fixtures. These are not sandbox verification or live
KDE/Discord acceptance tests. Full Qt tests require the configured project
environment, which is not available in this cloud workspace.

This slice adds five files on top of
`4d1aaa7b2632f5193112314ff45ddfefac6c79fd`: the runner, its worker, runtime tests,
this guide and the synthetic example. Existing SDK/source files are unchanged.
No local UX, Discord defaults or pause-capture changes are included.

## Frozen Linux / AppImage worker

The AppImage build now creates **two independent PyInstaller onedir bundles**:
`usr/lib/lens/lens` for the GUI and
`usr/lib/lens-extension-worker/lens-extension-worker` for trusted execution.
The host never passes Python interpreter flags to its own GUI bootloader and
never searches PATH for a system Python. Source/wheel installations retain the
existing `python -I -S` worker path. Missing/non-executable bundled workers fail
before consent or selected-text access; missing reviewable starter source also
disables the UI action.

The worker is a separate minimal console program with its own embedded Python
and libraries, not a GUI relaunch mode. Its environment excludes inherited
Python paths, loader paths and PyInstaller process-state variables. The existing
per-run exact-source approval, separately granted text snapshot, limits,
cancellation, and best-effort POSIX process-group cleanup remain unchanged.
This is still unsandboxed trusted Python with the user's OS privileges.

The build explicitly copies `lens_extensions/selected_text.py` as source data
so the consent dialog displays the exact bytes snapshotted by the runtime. A
mandatory build gate checks that copy against the project source, runs only a
fixed synthetic selected-text fixture, and verifies denied text access before
appimagetool is allowed to package the AppDir. No build-time consent cache or
runtime automatic grant is created. The verifier is not a substitute for the
host's per-run approval.

The minimal frozen worker supports the bundled selected-text starter. Dynamic
imports are limited to modules collected into that worker; arbitrary installed
Python packages and the entire standard library are **not** promised. An add-on
with additional imports needs an explicitly maintained worker dependency/build
configuration, or a source/wheel install. Do not silently fall back to an
unverified interpreter. Windows remains unsupported by the POSIX supervisor.

Build using `scripts/build-appimage.py` in the prepared build environment with
PyInstaller, PySide6, Tesseract assets and appimagetool already present. The worker
requires no installed Python on the destination computer. The expected layout
uses PyInstaller 6's `_internal` convention, as does the existing GUI packaging.

Implementation references:
- https://www.pyinstaller.org/en/stable/runtime-information.html
- https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html
- https://pyinstaller.org/en/stable/advanced-topics.html

Current verification (November 3, 2026): a real Linux x86-64 AppImage was built
with temporary PyInstaller 6.22.3 and official AppImage tools. A first Python
3.12 build exposed missing PyGObject in the legacy full self-test. The corrected
build uses the existing system Python 3.13/PyGObject and a matching official
Debian AT-SPI typelib/library pair in a private temporary prefix. The actual
AppImage built-in full self-test now passes under an offscreen environment.
The extracted worker also passes synthetic grant, denial, limit, timeout and
cancellation checks, with exact reviewable source equality. These are synthetic
checks, not live desktop capture or clean-machine/distro compatibility proof.

The GUI build now preflights the Atspi 2.0 namespace and uses project hooks to
collect its typelib, shared library and GI dependencies. Missing Atspi fails
before producing another incomplete package. Use a build Python whose native
PyGObject extension matches its Python ABI; do not copy a cp313 extension into
a Python 3.12 build. Existing PyInstaller hooks cover GLib/GObject/DBus dependencies.

For distribution-specific Tesseract locations set `LENS_TESSDATA_DIR`. Set
`LENS_APPIMAGE_RUNTIME` to a verified official runtime file to avoid fetching a
moving runtime during packaging. Missing configured inputs fail before builds.
A private AT-SPI build prefix may be supplied through process-local
`GI_TYPELIB_PATH` and `LD_LIBRARY_PATH` while building; those are not required
from that prefix when running the final AppImage. System installation is not
required. Verify official package signatures/checksums and matching versions
before using new build inputs.
