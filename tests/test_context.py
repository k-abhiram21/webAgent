import json
import subprocess

import pytest

from docparse.exchange import parse_reply, setup
from docparse.terminal import sessions, state_directory


def test_native_compaction_budget(tmp_path):
    setup(tmp_path, tmp_path, coding=True, interactive=True, context=48000)
    config = json.loads((tmp_path / "opencode.json").read_text())
    assert config["agents"]["compaction"]["model"] == "webagent/checkpoint"
    assert config["compaction"] == {
        "auto": True,
        "background": False,
        "buffer": "25%",
        "keep": {"tokens": 2048},
    }
    for model in config["provider"]["webagent"]["models"].values():
        assert model["limit"]["context"] == 48000


def test_summary_is_text_only():
    req = {
        "summary": True,
        "id": "s",
        "prompt": "Summarize",
        "tools": ["shell"],
        "project": ".",
    }
    for bad in [
        "Done",
        '## Objective\n<opencode:tool name="shell">{}</opencode:tool>',
        "## Work State\n<opencode:tools>[]</opencode:tools>",
    ]:
        with pytest.raises(ValueError):
            parse_reply(req, bad)
    assert parse_reply(req, "## Objective\nKeep the date picker.") == {
        "id": "s",
        "text": "## Objective\nKeep the date picker.",
    }


def test_session_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    folder = state_directory(tmp_path)
    assert folder != state_directory(tmp_path / "another")
    for id_ in ("ses_live", "ses_stale", "ses_other"):
        (folder / (id_ + ".json")).write_text("{}")
    data = [
        {"id": "ses_live", "directory": str(tmp_path)},
        {"id": "ses_other", "directory": "/elsewhere"},
    ]
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(data)),
    )
    assert [f.stem for f in sessions(folder, "opencode", tmp_path)] == ["ses_live"]


def test_default_window_and_fenced_summary(tmp_path):
    setup(tmp_path, tmp_path, coding=True, interactive=True)
    config = json.loads((tmp_path / "opencode.json").read_text())
    assert (
        config["provider"]["webagent"]["models"]["relay"]["limit"]["context"] == 128000
    )
    req = {"id": "checkpoint", "summary": True, "prompt": "task"}
    text = "## Objective\nRestore all levels.\n## Next Move\nRun tests."
    assert parse_reply(req, "```markdown\n" + text + "\n```")["text"] == text
    with pytest.raises(ValueError):
        parse_reply(dict(req, full=text), text)
    with pytest.raises(ValueError):
        parse_reply(req, "## Next Move\nInvented task.")
