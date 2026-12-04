"""freeze(): identical network content frozen twice keeps the first provenance record and appends an alias."""

import json
import shutil

from tests_support import toy_spec_dir

from agentkarma.evaluation import deploy


def test_freeze_same_content_appends_alias(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "repo_root", lambda: tmp_path)
    (tmp_path / "a").mkdir()
    ws = toy_spec_dir(tmp_path / "a")
    ws2 = tmp_path / "b"
    shutil.copytree(ws, ws2)
    m1 = deploy.freeze(ws, label="first", source={"x": 1})
    m2 = deploy.freeze(ws2, label="second", source={"y": 2})
    assert m1["checkpoint_id"] == m2["checkpoint_id"]
    rec = json.loads((tmp_path / deploy.CKPT_ROOT / m1["checkpoint_id"] / "checkpoint.json").read_text())
    assert rec["label"] == "first" and rec["source"] == {"x": 1}
    assert [a["label"] for a in rec["aliases"]] == ["second"]
    deploy.freeze(ws2, label="second")
    rec = json.loads((tmp_path / deploy.CKPT_ROOT / m1["checkpoint_id"] / "checkpoint.json").read_text())
    assert len(rec["aliases"]) == 1
