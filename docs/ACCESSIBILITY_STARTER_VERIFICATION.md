# Starter verification record

2026-11-03, isolated Linux cloud workspace; no live screen capture or desktop
permissions. Runtime/worker/SDK/manifest and core canvas/OCR source fetched at
`81ba61f7d909ab00de93b1c677cd5234a95f3652` through connected GitHub. The deliverable
contains additions only and does not change that contract or existing source.

- Python 3.12; QtPy 2.4.3; PySide6 6.12.0 installed into an isolated temporary
  dependency target. Qt offscreen platform used; Tesseract from the environment.
- `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:/tmp/lens-starter-qt python -m unittest
  discover -s tests -v`: **54 tests passed**, zero skips, including the existing
  39 SDK/runtime tests and 15 new starter/host tests.
- Actual generated-pixel Tesseract recognition, row selection, subprocess
  execution and plain-text result verified end to end. No OCR mock in this test.
- Exact-source review dialog's initially unchecked controls and cancellation
  tested. Synthetic fixture execution uses test-only approval callbacks.
- Offscreen host screenshot rendered and inspected: image canvas, crop boundary,
  zoom control, OCR/run buttons and result areas visible without clipping.
- Fontconfig cache warnings and the offscreen plugin's size-hint warning did not
  prevent rendering or passing tests. They are not live desktop acceptance.
- Manual KDE/Wayland operation, screen reader behavior, live screen capture,
  production menu integration and extension-initiated OCR/magnification RPC were
  not tested or implemented. Windows runtime remains unsupported by API 0.1.
- Independent review identified a FIFO input hang; fixed by nonblocking open,
  regular-file verification and a bounded byte snapshot before image decoding.
  Added FIFO rejection and valid-image snapshot regressions.
- Publication requires final independent review; no branch, PR, deployment or package
  has been published for this starter.
