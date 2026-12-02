import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import install  # noqa: E402

posix_only = pytest.mark.skipif(os.name == "nt", reason="symlink test; Windows uses junctions")


def test_repo_root_is_the_skill():
    assert (REPO / "SKILL.md").is_file() and (REPO / "scripts" / "sync_project.py").is_file()


@posix_only
def test_link_skill_creates_link_then_is_idempotent(tmp_path):
    src = tmp_path / "repo" / "s"
    src.mkdir(parents=True)
    dest = tmp_path / "skills" / "s"
    assert install.link_skill(src, dest) == "linked"
    assert dest.is_symlink() and dest.samefile(src)
    assert install.link_skill(src, dest) == "already in place"


def test_link_skill_never_touches_something_else(tmp_path):
    src = tmp_path / "repo" / "s"
    src.mkdir(parents=True)
    dest = tmp_path / "skills" / "s"
    dest.mkdir(parents=True)
    (dest / "mine.txt").write_text("keep")
    assert install.link_skill(src, dest).startswith("skipped")
    assert (dest / "mine.txt").read_text() == "keep"


def test_detect_drive_root_single_candidate(tmp_path):
    d = tmp_path / "GoogleDrive-me@x.com" / "My Drive"
    d.mkdir(parents=True)
    assert install.detect_drive_root([d]) == d


def test_detect_drive_root_none_or_ambiguous_returns_none(tmp_path):
    a, b = tmp_path / "a" / "My Drive", tmp_path / "b" / "My Drive"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    assert install.detect_drive_root([]) is None
    assert install.detect_drive_root([a, b]) is None
    assert install.detect_drive_root([tmp_path / "missing"]) is None


def test_candidate_drive_roots_finds_mac_cloudstorage(tmp_path):
    d = tmp_path / "Library" / "CloudStorage" / "GoogleDrive-me@x.com" / "My Drive"
    d.mkdir(parents=True)
    assert d in install.candidate_drive_roots(home=tmp_path, windows=False)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setenv("SYNC_PROJECT_CONFIG", str(tmp_path / "cfg.json"))
    return tmp_path


@posix_only
def test_main_links_skill_and_installs_hooks(env, capsys):
    skills = env / "skills"
    drive = env / "My Drive"
    drive.mkdir()
    assert install.main(["--skills-dir", str(skills), "--drive-root", str(drive)]) == 0
    assert (skills / "sync-project").samefile(REPO)
    settings = json.loads((env / "settings.json").read_text())
    cmd = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert str(REPO / "scripts" / "sync_project.py") in cmd
    assert json.loads((env / "cfg.json").read_text())["drive_root"] == str(drive)
    assert "OK" in capsys.readouterr().out


@posix_only
def test_main_is_idempotent(env):
    skills, drive = env / "skills", env / "My Drive"
    drive.mkdir()
    args = ["--skills-dir", str(skills), "--drive-root", str(drive)]
    assert install.main(args) == 0
    before = (env / "settings.json").read_bytes()
    assert install.main(args) == 0
    assert (env / "settings.json").read_bytes() == before


def test_main_no_hooks_leaves_settings_alone(env):
    assert install.main(["--skills-dir", str(env / "skills"), "--no-hooks"]) == 0
    assert not (env / "settings.json").exists()


def test_main_invalid_settings_json_returns_1_and_keeps_file(env):
    (env / "settings.json").write_text("{ nope")
    assert install.main(["--skills-dir", str(env / "skills")]) == 1
    assert (env / "settings.json").read_text() == "{ nope"


def test_main_without_drive_still_succeeds_with_warning(env, monkeypatch, capsys):
    monkeypatch.setattr(install, "candidate_drive_roots", lambda **kw: [])
    assert install.main(["--skills-dir", str(env / "skills")]) == 0
    out = capsys.readouterr().out
    assert "WARN" in out and "--drive-root" in out
