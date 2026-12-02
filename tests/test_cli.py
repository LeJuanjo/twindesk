from pathlib import Path

import pytest
from conftest import run

from syncproject import autosync, cli, marker


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNC_PROJECT_CONFIG", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("SYNC_PROJECT_LOG", str(tmp_path / "sync.log"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)


def log(tmp_path):
    p = tmp_path / "sync.log"
    return p.read_text() if p.exists() else ""


def enabled(clone):
    a = clone("a")
    marker.write(a, large_file_mb=1)
    run(a, "add", "-A")
    run(a, "commit", "-q", "-m", "enable")
    run(a, "push", "-q")
    return a


def test_pull_prints_alerts_and_returns_0(clone, capsys):
    a = enabled(clone)
    autosync.record_alert(a, "push failed: boom")
    assert cli.main(["pull", "--project", str(a)]) == 0
    assert "push failed: boom" in capsys.readouterr().out


def test_push_prints_nothing_and_returns_0(clone, capsys):
    a = enabled(clone)
    (a / "f.txt").write_text("f")
    assert cli.main(["push", "--project", str(a)]) == 0
    assert capsys.readouterr().out == ""


def test_hook_mode_survives_exceptions(clone, tmp_path, monkeypatch, capsys):
    a = enabled(clone)

    def boom(*args, **kw):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(autosync, "pull", boom)
    assert cli.main(["pull", "--project", str(a)]) == 0
    assert "kaboom" in log(tmp_path)


def test_log_written_for_alerts(clone, tmp_path):
    a = enabled(clone)
    autosync.record_alert(a, "something happened")
    cli.main(["pull", "--project", str(a)])
    assert "[pull] something happened" in log(tmp_path)


def test_project_dir_from_env(clone, monkeypatch, capsys):
    a = enabled(clone)
    autosync.record_alert(a, "via env")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(a))
    assert cli.main(["pull"]) == 0
    assert "via env" in capsys.readouterr().out


def test_no_marker_produces_no_output_and_no_log(clone, tmp_path, capsys):
    a = clone("a")
    assert cli.main(["pull", "--project", str(a)]) == 0
    assert cli.main(["push", "--project", str(a)]) == 0
    assert capsys.readouterr().out == "" and log(tmp_path) == ""


def test_missing_project_dir_is_harmless(tmp_path, capsys):
    assert cli.main(["pull", "--project", str(tmp_path / "nope")]) == 0
    assert capsys.readouterr().out == ""


def test_install_cli_writes_settings_and_drive_root(tmp_path, monkeypatch, capsys):
    import json
    settings = tmp_path / "settings.json"
    monkeypatch.setenv("CLAUDE_SETTINGS_PATH", str(settings))
    assert cli.main(["install", "--drive-root", str(tmp_path)]) == 0
    s = json.loads(settings.read_text())
    assert "sync_project.py" in s["hooks"]["Stop"][0]["hooks"][0]["command"]
    from syncproject import config
    assert config.load()["drive_root"] == str(tmp_path)


def test_install_cli_invalid_json_returns_1(tmp_path, monkeypatch, capsys):
    settings = tmp_path / "settings.json"
    settings.write_text("{ nope")
    monkeypatch.setenv("CLAUDE_SETTINGS_PATH", str(settings))
    assert cli.main(["install"]) == 1
    assert settings.read_text() == "{ nope"
    assert "STOP" in capsys.readouterr().out


def test_enable_cli_prints_result_lines(clone, monkeypatch, capsys):
    from syncproject import enable as enable_mod
    monkeypatch.setattr(enable_mod, "gh_identity", lambda: None)
    a = clone("a")
    assert cli.main(["enable", "--project", str(a)]) == 0
    assert "clone" in capsys.readouterr().out


def test_session_started_in_subfolder_still_syncs(clone, origin, monkeypatch):
    a = enabled(clone)
    sub = a / "src"
    sub.mkdir()
    (a / "f.txt").write_text("f")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(sub))
    assert cli.main(["push"]) == 0
    assert "f.txt" in run(origin, "ls-tree", "-r", "--name-only", "main").splitlines()
