import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOY = ROOT / "tests" / "fixtures" / "toy_network"
HOTPOT_WS = ROOT / "configs" / "networks" / "hotpotqa" / "five_agent"


@pytest.fixture
def toy_ws(tmp_path):
    d = tmp_path / "toy"
    shutil.copytree(TOY, d)
    return d
