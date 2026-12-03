import subprocess
from pathlib import Path

import pytest
from conftest import run

from syncproject import autosync, drive, manifest, marker

MB = 1024 * 1024


@pytest.fixture
def cfg(tmp_path):
    d = tmp_path / "GoogleDrive"
    d.mkdir()
    return {"drive_root": str(d)}


def enable(repo):
    marker.write(repo, large_file_mb=1)
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", "enable sync")
    run(repo, "push", "-q")
    return repo


def tree(origin, ref="main"):
    return run(origin, "ls-tree", "-r", "--name-only", ref).splitlines()


def count(repo):
    return int(run(repo, "rev-list", "--count", "HEAD"))


def big(repo, name="big.bin"):
    (repo / name).write_bytes(b"\2" * (2 * MB))


def test_push_noop_without_marker(clone, origin, cfg):
    a = clone("a")
    (a / "f.txt").write_text("f")
    before = count(a)
    assert autosync.push(a, cfg) == []
    assert count(a) == before and "f.txt" not in tree(origin)


def test_push_commits_and_pushes_changes(clone, origin, cfg):
    a = enable(clone("a"))
    (a / "f.txt").write_text("f")
    assert autosync.push(a, cfg) == []
    assert "f.txt" in tree(origin)
    assert run(origin, "log", "-1", "--format=%s", "main").startswith("Auto-sync from ")


def test_push_with_nothing_changed_makes_no_commit(clone, cfg):
    a = enable(clone("a"))
    (a / "f.txt").write_text("f")
    autosync.push(a, cfg)
    n = count(a)
    assert autosync.push(a, cfg) == []
    assert count(a) == n


def test_push_moves_big_file_to_drive_and_ignores_it(clone, origin, cfg):
    a = enable(clone("a"))
    big(a)
    assert autosync.push(a, cfg) == []
    dd = drive.project_dir(Path(cfg["drive_root"]), "origin")
    assert (dd / "big.bin").stat().st_size == 2 * MB
    assert "big.bin" in (a / ".sync" / "large-files.txt").read_text()
    assert "/big.bin" in (a / ".gitignore").read_text().splitlines()
    files = tree(origin)
    assert ".sync/large-files.txt" in files and "big.bin" not in files


def test_unchanged_big_file_is_not_rehashed(clone, cfg, monkeypatch):
    a = enable(clone("a"))
    big(a)
    autosync.push(a, cfg)
    calls = []
    real = manifest.sha256
    monkeypatch.setattr(manifest, "sha256", lambda p: calls.append(p) or real(p))
    assert autosync.push(a, cfg) == []
    assert calls == []


def test_push_never_stages_unignored_secrets(clone, origin, cfg):
    a = enable(clone("a"))
    (a / ".env").write_text("T=1")
    (a / "x.pem").write_text("pem")
    (a / "work.txt").write_text("w")
    autosync.push(a, cfg)
    files = tree(origin)
    assert "work.txt" in files and ".env" not in files and "x.pem" not in files
    assert (a / ".env").exists()


def test_push_retries_missing_big_files(clone, cfg):
    a = enable(clone("a"))
    big(a)
    autosync.push(a, cfg)
    (a / "big.bin").unlink()
    assert autosync.push(a, cfg) == []
    assert (a / "big.bin").stat().st_size == 2 * MB


def test_push_big_file_without_drive_root_stays_out_of_git(clone, origin):
    a = enable(clone("a"))
    big(a)
    (a / "f.txt").write_text("f")
    alerts = autosync.push(a, {"drive_root": None})
    assert any("Drive folder" in x for x in alerts)
    files = tree(origin)
    assert "f.txt" in files and "big.bin" not in files


def test_push_offline_commits_locally_and_alerts(clone, cfg, tmp_path):
    a = enable(clone("a"))
    run(a, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    (a / "f.txt").write_text("f")
    alerts = autosync.push(a, cfg)
    assert any("push failed" in x for x in alerts)
    assert run(a, "log", "-1", "--format=%s").startswith("Auto-sync")
    assert not (a / ".git" / "rebase-merge").exists()
    assert (a / ".git" / "sync-alert.txt").exists()


def test_push_conflict_aborts_rebase_and_does_not_push(clone, origin, cfg):
    a = enable(clone("a"))
    b = clone("b")
    (b / "README.md").write_text("from b\n")
    run(b, "commit", "-qam", "b edit")
    run(b, "push", "-q")
    main_on_origin = run(origin, "rev-parse", "main")
    (a / "README.md").write_text("from a\n")
    alerts = autosync.push(a, cfg)
    assert any("conflict" in x for x in alerts)
    assert not (a / ".git" / "rebase-merge").exists()
    assert run(origin, "rev-parse", "main") == main_on_origin


def test_push_on_first_commit_unborn_repo(tmp_path, cfg):
    bare = tmp_path / "o.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    run(repo, "remote", "add", "origin", str(bare))
    marker.write(repo, large_file_mb=1)
    (repo / "f.txt").write_text("f")
    assert autosync.push(repo, cfg) == []
    assert set(tree(bare)) == {".claude-sync", "f.txt"}


def test_push_detached_head_alerts(clone, cfg):
    a = enable(clone("a"))
    run(a, "checkout", "-q", "--detach")
    (a / "f.txt").write_text("f")
    assert any("detached" in x for x in autosync.push(a, cfg))


def test_project_path_with_spaces(clone, origin, cfg):
    a = enable(clone("My Project"))
    big(a, "my data.bin")
    (a / "note file.txt").write_text("n")
    assert autosync.push(a, cfg) == []
    files = tree(origin)
    assert "note file.txt" in files and "my data.bin" not in files
    assert (drive.project_dir(Path(cfg["drive_root"]), "origin") / "my data.bin").exists()


def test_drive_folders_are_created_only_when_a_project_has_big_files(clone, cfg):
    a = enable(clone("a"))
    (a / "f.txt").write_text("small")
    assert autosync.push(a, cfg) == []
    assert autosync.pull(a, cfg) == []
    assert not (Path(cfg["drive_root"]) / "ProjectSync").exists()
    big(a)
    autosync.push(a, cfg)
    assert (Path(cfg["drive_root"]) / "ProjectSync" / "origin").is_dir()


def test_push_noop_when_auto_commit_off(clone, origin, cfg):
    a = clone("a")
    marker.write(a, large_file_mb=1, auto_commit=False)
    run(a, "add", "-A")
    run(a, "commit", "-q", "-m", "enable pull-only sync")
    run(a, "push", "-q")
    (a / "f.txt").write_text("f")
    before = count(a)
    assert autosync.push(a, cfg) == []
    assert count(a) == before and "f.txt" not in tree(origin)
    assert "f.txt" in run(a, "status", "--porcelain")
