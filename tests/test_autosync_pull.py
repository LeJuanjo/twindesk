import pytest
from conftest import run
from pathlib import Path

from syncproject import autosync, drive, manifest, marker

MB = 1024 * 1024


@pytest.fixture
def cfg(tmp_path):
    d = tmp_path / "GoogleDrive"
    d.mkdir()
    return {"drive_root": str(d)}


def enable(repo):
    """Commit and push the marker, as `enable` does."""
    marker.write(repo, large_file_mb=1)
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", "enable sync")
    run(repo, "push", "-q")
    return repo


def pair(clone):
    """Two machines: A enables sync first, B is cloned afterwards (so it has the marker)."""
    a = enable(clone("a"))
    return a, clone("b")


def commit_push(repo, name, text):
    (repo / name).write_text(text)
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", f"add {name}")
    run(repo, "push", "-q")


def publish_big(repo, cfg, name="big.bin"):
    """Put a 2 MB file in Drive and a manifest entry in the repo, as `push` would."""
    (repo / name).write_bytes(b"\1" * (2 * MB))
    dd = drive.project_dir(Path(cfg["drive_root"]), "origin")
    manifest.write(repo, drive.push(repo, dd, [name]))
    (repo / name).unlink()
    commit_push(repo, "marker-note.txt", "manifest published")
    return dd


def test_pull_noop_without_marker(clone, cfg):
    a, b = clone("a"), clone("b")
    enable(b)
    commit_push(b, "new.txt", "n")
    assert autosync.pull(a, cfg) == []
    assert not (a / "new.txt").exists()


def test_pull_fast_forwards_and_returns_no_alerts(clone, cfg):
    a, b = pair(clone)
    commit_push(b, "new.txt", "n")
    assert autosync.pull(a, cfg) == []
    assert (a / "new.txt").exists()


def test_pull_copies_big_files_from_drive(clone, cfg):
    a, b = pair(clone)
    publish_big(b, cfg)
    assert autosync.pull(a, cfg) == []
    assert (a / "big.bin").read_bytes() == b"\1" * (2 * MB)


def test_pull_alerts_when_drive_file_still_syncing(clone, cfg):
    a, b = pair(clone)
    dd = publish_big(b, cfg)
    (dd / "big.bin").write_bytes(b"short")
    alerts = autosync.pull(a, cfg)
    assert any("still syncing" in x for x in alerts)
    assert not (a / "big.bin").exists()


def test_pull_returns_and_clears_previous_push_alert(clone, cfg):
    a = enable(clone("a"))
    autosync.record_alert(a, "push failed: boom")
    assert any("push failed: boom" in x for x in autosync.pull(a, cfg))
    assert autosync.pull(a, cfg) == []


def test_pull_conflict_aborts_and_alerts(clone, cfg):
    a, b = pair(clone)
    (a / "README.md").write_text("from a\n")
    run(a, "commit", "-qam", "a edit")
    (b / "README.md").write_text("from b\n")
    run(b, "commit", "-qam", "b edit")
    run(b, "push", "-q")
    head = run(a, "rev-parse", "HEAD")
    alerts = autosync.pull(a, cfg)
    assert any("conflict" in x for x in alerts)
    assert not (a / ".git" / "rebase-merge").exists()
    assert not (a / ".git" / "rebase-apply").exists()
    assert run(a, "rev-parse", "HEAD") == head


def test_pull_offline_alerts_not_raises(clone, cfg, tmp_path):
    a = enable(clone("a"))
    run(a, "remote", "set-url", "origin", str(tmp_path / "does-not-exist.git"))
    assert any("pull failed" in x for x in autosync.pull(a, cfg))


def test_pull_without_drive_root_alerts_when_manifest_nonempty(clone, cfg):
    a, b = pair(clone)
    publish_big(b, cfg)
    alerts = autosync.pull(a, {"drive_root": None})
    assert any("Drive folder" in x for x in alerts)


def work_on_branch(repo, cfg, branch, fname="feat.txt"):
    run(repo, "switch", "-q", "-c", branch)
    (repo / fname).write_text("work")
    assert autosync.push(repo, cfg) == []


def test_pull_alerts_about_other_machines_feature_branch(clone, cfg):
    a, b = pair(clone)
    work_on_branch(b, cfg, "feature-x")
    alerts = autosync.pull(a, cfg)
    assert any("feature-x" in x and "git switch feature-x" in x for x in alerts)


def test_pull_no_alert_once_branch_is_merged(clone, cfg):
    a, b = pair(clone)
    work_on_branch(b, cfg, "feature-x")
    run(a, "fetch", "-q")
    run(a, "merge", "-q", "--ff-only", "origin/feature-x")
    run(a, "push", "-q")
    assert autosync.pull(a, cfg) == []


def test_pull_no_alert_for_old_branches(clone, cfg, monkeypatch):
    a, b = pair(clone)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2020-01-01T00:00:00")
    work_on_branch(b, cfg, "old-feature")
    monkeypatch.delenv("GIT_COMMITTER_DATE")
    assert autosync.pull(a, cfg) == []


def test_pull_no_alert_for_default_branch_while_on_feature(clone, cfg):
    a, b = pair(clone)
    run(a, "switch", "-q", "-c", "mine")
    (b / "m.txt").write_text("m")
    assert autosync.push(b, cfg) == []  # b is on main: auto-sync commit lands on main
    assert autosync.pull(a, cfg) == []


def test_pull_no_alert_for_branches_not_made_by_sync(clone, cfg):
    a, b = pair(clone)
    run(b, "switch", "-q", "-c", "manual")
    (b / "x.txt").write_text("x")
    run(b, "add", "-A")
    run(b, "commit", "-q", "-m", "hand made commit")
    run(b, "push", "-q", "-u", "origin", "manual")
    assert autosync.pull(a, cfg) == []


def test_pull_keeps_main_current_while_on_feature_branch(clone, cfg):
    a, b = pair(clone)
    run(a, "switch", "-q", "-c", "mine")
    commit_push(b, "m.txt", "m")
    assert autosync.pull(a, cfg) == []
    assert run(a, "branch", "--show-current") == "mine"
    assert run(a, "rev-parse", "main") == run(a, "rev-parse", "origin/main")
    assert not (a / "m.txt").exists()  # the working tree stays on the feature branch


def test_pull_alerts_when_local_main_cannot_fast_forward(clone, cfg):
    a, b = pair(clone)
    (a / "local.txt").write_text("l")
    run(a, "add", "-A")
    run(a, "commit", "-q", "-m", "local only on main")
    run(a, "switch", "-q", "-c", "mine")
    commit_push(b, "m.txt", "m")
    alerts = autosync.pull(a, cfg)
    assert any("main" in x and "fast-forward" in x for x in alerts)
    assert run(a, "branch", "--show-current") == "mine"
