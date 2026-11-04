#!/usr/bin/env python3
"""Build gate for the bundled worker, using only fixed synthetic fixture data.

No GUI, desktop capture, real selected text, saved grant, or user add-on runs.
This gate must pass before appimagetool packages the distribution.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def verify_worker(command, bundled_source, expected_source):
    raw = Path(bundled_source).read_bytes()
    if raw != Path(expected_source).read_bytes():
        raise RuntimeError('Packaged reviewable source differs from the shipped starter')
    source = raw.decode('utf-8')
    cases = [
        ({'source': source, 'capabilities': ['selection.read_text'],
          'selected_text': 'Synthetic bundled worker probe: <plain> café',
          'max_result_bytes': 16384},
         {'status': 'ok', 'text': 'Synthetic bundled worker probe: <plain> café'}),
        ({'source': source, 'capabilities': [], 'max_result_bytes': 16384},
         {'status': 'error', 'error': 'PermissionError'}),
    ]
    for payload, expected in cases:
        with tempfile.TemporaryDirectory(prefix='spellcursor-worker-check-') as workdir:
            # Match the runtime's sanitized environment, excluding PYTHONPATH,
            # LD_LIBRARY_PATH and PyInstaller's parent-process internals.
            result = subprocess.run(command, input=json.dumps(payload).encode(),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5,
                cwd=workdir, env={'PATH': os.defpath, 'LANG': 'C.UTF-8'}, check=True)
        if json.loads(result.stdout) != expected:
            raise RuntimeError('Frozen worker returned an unexpected protocol response')


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        raise SystemExit('usage: verify-frozen-worker.py WORKER BUNDLED_SOURCE EXPECTED_SOURCE')
    worker = Path(args[0]).resolve()
    if not worker.is_file() or not os.access(worker, os.X_OK):
        raise RuntimeError('Bundled worker executable is missing')
    verify_worker([str(worker)], args[1], args[2])
    print('Bundled worker and exact reviewable source verified with synthetic text')


if __name__ == '__main__':
    main()
