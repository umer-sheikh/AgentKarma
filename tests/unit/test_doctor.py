import json

from agentkarma.doctor import write_manifest


def test_doctor_manifest_has_no_secret_values(tmp_path):
    out = tmp_path / "m.json"
    data = write_manifest(out)
    text = out.read_text()
    assert "sk-ant" not in text
    assert set(data["credentials"].values()) <= {"present", "absent"}
    assert json.loads(text)["kind"] == "doctor"
