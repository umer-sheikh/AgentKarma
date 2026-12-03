import shutil
from pathlib import Path

TOY = Path(__file__).resolve().parent / "fixtures" / "toy_network"


def toy_spec_dir(tmp_path):
    d = tmp_path / "toy_ws"
    if not d.exists():
        shutil.copytree(TOY, d)
    return d
