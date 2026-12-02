import json

import pytest

from syncproject import hooks

PY = "/usr/bin/python3"
SCRIPT = "/skills/sync-project/scripts/sync_project.py"


def load(p):
    return json.loads(p.read_text())


def ours(settings, event):
    return [
        h for g in settings["hooks"][event] for h in g["hooks"] if "sync_project.py" in h["command"]
    ]


def test_install_creates_missing_settings(tmp_path):
    p = tmp_path / "sub" / "settings.json"
    assert hooks.install(p, PY, SCRIPT) is True
    s = load(p)
    pull, push = ours(s, "SessionStart"), ours(s, "Stop")
    assert [h["command"] for h in pull] == [f'"{PY}" "{SCRIPT}" pull']
    assert [h["command"] for h in push] == [f'"{PY}" "{SCRIPT}" push']
    assert pull[0]["timeout"] == 60 and push[0]["timeout"] == 120
    assert pull[0]["type"] == "command"


def test_install_preserves_other_hooks_and_keys(tmp_path):
    p = tmp_path / "settings.json"
    other = {"hooks": [{"type": "command", "command": "bash other.sh pull"}]}
    p.write_text(json.dumps({
        "model": "x",
        "hooks": {"SessionStart": [other], "PreToolUse": [{"matcher": "Bash", "hooks": []}]},
    }))
    hooks.install(p, PY, SCRIPT)
    s = load(p)
    assert s["model"] == "x"
    assert other in s["hooks"]["SessionStart"]
    assert s["hooks"]["PreToolUse"] == [{"matcher": "Bash", "hooks": []}]
    assert len(ours(s, "SessionStart")) == 1


def test_install_is_idempotent(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{}")
    assert hooks.install(p, PY, SCRIPT) is True
    before = p.read_bytes()
    assert hooks.install(p, PY, SCRIPT) is False
    assert p.read_bytes() == before
    assert len(list(tmp_path.glob("settings.json.bak-*"))) == 1


def test_install_replaces_stale_command(tmp_path):
    p = tmp_path / "settings.json"
    hooks.install(p, "/old/python", "/old/sync_project.py")
    assert hooks.install(p, PY, SCRIPT) is True
    s = load(p)
    for event in ("SessionStart", "Stop"):
        cmds = [h["command"] for h in ours(s, event)]
        assert len(cmds) == 1 and cmds[0].startswith(f'"{PY}"')


def test_install_invalid_json_refused_untouched(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{ not json")
    with pytest.raises(ValueError):
        hooks.install(p, PY, SCRIPT)
    assert p.read_text() == "{ not json"
    assert list(tmp_path.glob("settings.json.bak-*")) == []


def test_install_makes_backup_of_existing(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text('{"a": 1}')
    hooks.install(p, PY, SCRIPT)
    (backup,) = tmp_path.glob("settings.json.bak-*")
    assert backup.read_text() == '{"a": 1}'


def test_command_quotes_paths_with_spaces(tmp_path):
    p = tmp_path / "settings.json"
    hooks.install(p, "C:\\Program Files\\Python\\python.exe", "C:\\Users\\Me Me\\sync_project.py")
    cmd = ours(load(p), "Stop")[0]["command"]
    assert cmd == '"C:\\Program Files\\Python\\python.exe" "C:\\Users\\Me Me\\sync_project.py" push'
