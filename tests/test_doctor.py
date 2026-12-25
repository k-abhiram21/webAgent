import json
import sys

import pytest

from docparse import bridge, doctor, registration
from docparse.__main__ import main


def test_missing_setup_is_read_only(tmp_path, monkeypatch, capsys):
    target = tmp_path / "fresh"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(target))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["webagent", "--doctor"])
    monkeypatch.setattr(doctor.shutil, "which", lambda _: None)
    monkeypatch.setattr(doctor, "find_spec", lambda _: None)
    main()
    report = capsys.readouterr().out
    assert "uv sync" in report and "docparse.registration install" in report
    assert "bridge.py --install" in report and "Idle" in report
    assert not target.exists()


def test_check_recognizes_host_and_refuses_to_modify_foreign_files(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    bridge.install()
    assert doctor.host_status(tmp_path).startswith("Registered")
    path = next(tmp_path.rglob(bridge.NAME + ".json"))
    for content in ["{", json.dumps({"path": "/other/host"})]:
        path.write_text(content)
        assert not doctor.host_status(tmp_path).startswith("Registered")
        assert path.read_text() == content
    registration.register("install")
    server = registration.plugin_path() / "server.js"
    server.write_text("custom")
    doctor.doctor()
    assert server.read_text() == "custom"


def test_doctor_excludes_other_actions(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["docparse", "--doctor", "--clear-cache"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
