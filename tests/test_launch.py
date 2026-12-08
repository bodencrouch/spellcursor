import os
from pathlib import Path
import subprocess
import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX shell launcher")

ROOT = Path(__file__).parents[1]


def test_launcher_works_outside_project():
    result = subprocess.run([ROOT / "scripts/run-spellcursor", "--version"], cwd="/tmp",
                            text=True, capture_output=True, check=True)
    assert result.stdout.strip() == "Spellcursor 0.1.0"


def test_launcher_reports_missing_qt_binding():
    env = os.environ | {"SPELLCURSOR_PYTHON": "/bin/false"}
    result = subprocess.run([ROOT / "scripts/run-spellcursor", "--version"], cwd="/tmp",
                            env=env, text=True, capture_output=True)
    assert result.returncode == 1
    assert "requires Python 3.11+, QtPy, and a supported Qt binding" in result.stderr
