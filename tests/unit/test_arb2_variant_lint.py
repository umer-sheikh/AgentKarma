"""Public ARB v2 variant workspaces must be lint-clean (pyflakes rules).

A planted edit that leaves e.g. an unused import or an unused variable gives a static hint at the fault
location that the healthy network does not have (found in step 04b: the first `heldout_rounding` edit left
`import math` unused). Healthy and faulty workspaces must look equally clean to a linter.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = ROOT / "data/repairbench/v2"


def _ruff():
    exe = Path(sys.executable).with_name("ruff")
    return str(exe) if exe.exists() else shutil.which("ruff")


@pytest.mark.skipif(not VARIANTS.exists(), reason="ARB v2 variants not built")
@pytest.mark.skipif(_ruff() is None, reason="ruff not installed")
def test_variant_workspaces_have_no_pyflakes_findings():
    out = subprocess.run([_ruff(), "check", "--no-cache", "--isolated", "--select", "F", "--output-format", "concise",
                          str(VARIANTS)], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
