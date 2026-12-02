import subprocess

import pytest
from conftest import run

from syncproject import enable, marker


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNC_PROJECT_CONFIG", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("SYNC_PROJECT_LOG", str(tmp_path / "log"))
    monkeypatch.setattr(enable, "gh_identity", lambda: None)  # never call the real gh
    monkeypatch.setattr(enable, "gh_visibility", lambda url: None)
    monkeypatch.setattr(enable, "gh_existing_repo_url", lambda project: None)


def bare_origin(tmp_path, name="o.git"):
    bare = tmp_path / name
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    return bare


def test_enable_writes_marker_and_gitignore_patterns_and_pushes(clone, origin):
    a = clone("a")
    lines = enable.enable(a)
    assert marker.is_enabled(a)
    ignore = (a / ".gitignore").read_text().splitlines()
    assert {".env*", "*.pem", "*.key"} <= set(ignore)
    files = run(origin, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert ".claude-sync" in files and ".gitignore" in files
    assert any("clone" in x for x in lines)


def test_enable_without_create_repo_and_no_origin_asks_for_flag(tmp_path):
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    lines = enable.enable(repo)
    assert any("--create-repo" in x for x in lines)


def test_enable_with_create_repo_calls_gh_and_pushes(tmp_path, monkeypatch):
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "f.txt").write_text("f")
    bare = bare_origin(tmp_path)
    calls = []

    def fake(project):
        calls.append(project.name)
        run(project, "remote", "add", "origin", str(bare))
        return True

    monkeypatch.setattr(enable, "gh_create_remote", fake)
    enable.enable(repo, create_repo=True)
    assert calls == ["r"]
    assert "f.txt" in run(bare, "ls-tree", "-r", "--name-only", "main").splitlines()


def test_enable_in_non_repo_inits_git(tmp_path, monkeypatch):
    proj = tmp_path / "plain"
    proj.mkdir()
    (proj / "f.txt").write_text("f")
    bare = bare_origin(tmp_path)
    monkeypatch.setattr(enable, "gh_create_remote",
                        lambda p: run(p, "remote", "add", "origin", str(bare)) is not None)
    enable.enable(proj, create_repo=True)
    assert (proj / ".git").exists()
    assert "f.txt" in run(bare, "ls-tree", "-r", "--name-only", "main").splitlines()


def test_enable_sets_repo_identity_when_missing(clone, monkeypatch):
    monkeypatch.setattr(enable, "gh_identity", lambda: ("Test User", "123+tester@users.noreply.github.com"))
    a = clone("a")
    enable.enable(a)
    assert run(a, "config", "--local", "user.email") == "123+tester@users.noreply.github.com"
    assert run(a, "config", "--local", "user.name") == "Test User"


def test_enable_is_idempotent(clone):
    a = clone("a")
    enable.enable(a)
    commits = run(a, "rev-list", "--count", "HEAD")
    marker_text = (a / ".claude-sync").read_text()
    enable.enable(a)
    assert run(a, "rev-list", "--count", "HEAD") == commits
    assert (a / ".claude-sync").read_text() == marker_text
    assert (a / ".gitignore").read_text().count(".env*") == 1


def test_gh_create_remote_command_is_private(tmp_path, monkeypatch):
    seen = []

    class R:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(enable.subprocess, "run", lambda args, **kw: seen.append(args) or R())
    assert enable.gh_create_remote(tmp_path / "proj") is True
    assert seen[0][:3] == ["gh", "repo", "create"] and "--private" in seen[0] and "proj" in seen[0]


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/me/proj.git", "gh repo clone me/proj"),
    ("git@github.com:me/proj.git", "gh repo clone me/proj"),
    ("/some/local/o.git", "git clone /some/local/o.git"),
])
def test_clone_command(url, expected):
    assert enable.clone_command(url) == expected


def test_enable_ignores_existing_junk_directories(clone, origin):
    a = clone("a")
    (a / "node_modules" / "pkg").mkdir(parents=True)
    (a / "node_modules" / "pkg" / "index.js").write_text("x")
    (a / ".venv").mkdir()
    (a / ".venv" / "pyvenv.cfg").write_text("x")
    (a / "keep.txt").write_text("k")
    enable.enable(a)
    files = run(origin, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert "keep.txt" in files
    assert not any(f.startswith(("node_modules/", ".venv/")) for f in files)
    ignore = (a / ".gitignore").read_text().splitlines()
    assert "node_modules/" in ignore and ".venv/" in ignore


def tree(bare):
    return run(bare, "ls-tree", "-r", "--name-only", "main").splitlines()


def test_enable_with_existing_origin_never_creates_a_repo(clone, monkeypatch):
    def boom(project):
        raise AssertionError("must not create a repo when origin exists")

    monkeypatch.setattr(enable, "gh_create_remote", boom)
    a = clone("a")
    enable.enable(a, create_repo=True)
    assert marker.is_enabled(a)


def test_enable_reports_existing_github_repo_instead_of_failing(tmp_path, monkeypatch):
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    monkeypatch.setattr(enable, "gh_existing_repo_url", lambda p: "https://github.com/me/r.git")
    monkeypatch.setattr(enable, "gh_create_remote",
                        lambda p: (_ for _ in ()).throw(AssertionError("must not create")))
    lines = enable.enable(repo, create_repo=True)
    assert any("already exists" in x and "--use-existing" in x for x in lines)
    assert not marker.is_enabled(repo)
    assert not enable.gitops.has_origin(repo)


def test_enable_use_existing_connects_and_merges_on_top(tmp_path, origin, monkeypatch):
    repo = tmp_path / "local"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "local.txt").write_text("mine")
    monkeypatch.setattr(enable, "gh_existing_repo_url", lambda p: str(origin))
    enable.enable(repo, use_existing=True)
    assert {"README.md", "local.txt", ".claude-sync"} <= set(tree(origin))
    assert marker.is_enabled(repo)


def test_enable_use_existing_with_conflicting_files_pushes_nothing(tmp_path, origin, monkeypatch):
    repo = tmp_path / "local"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "README.md").write_text("different content\n")
    before = run(origin, "rev-parse", "main")
    monkeypatch.setattr(enable, "gh_existing_repo_url", lambda p: str(origin))
    lines = enable.enable(repo, use_existing=True)
    assert any("conflict" in x for x in lines)
    assert run(origin, "rev-parse", "main") == before
    assert not (repo / ".git" / "rebase-merge").exists()


def test_enable_use_existing_without_such_repo_says_so(tmp_path):
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    lines = enable.enable(repo, use_existing=True)
    assert any("No repo named" in x for x in lines)


def test_enable_refuses_public_repo_without_flag(clone, origin, monkeypatch):
    monkeypatch.setattr(enable, "gh_visibility", lambda url: "PUBLIC")
    a = clone("a")
    (a / "f.txt").write_text("f")
    lines = enable.enable(a)
    assert any("PUBLIC" in x and "--allow-public" in x for x in lines)
    assert not marker.is_enabled(a)
    assert "f.txt" not in tree(origin)


def test_enable_allows_public_repo_with_flag(clone, monkeypatch):
    monkeypatch.setattr(enable, "gh_visibility", lambda url: "PUBLIC")
    a = clone("a")
    enable.enable(a, allow_public=True)
    assert marker.is_enabled(a)


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/me/proj.git", "me/proj"),
    ("git@github.com:me/proj.git", "me/proj"),
    ("/local/path.git", None),
])
def test_github_slug(url, expected):
    assert enable.github_slug(url) == expected


def test_enable_writes_setup_file_for_the_other_computer_and_pushes_it(clone, origin):
    a = clone("a")
    enable.enable(a)
    text = (a / "TWINDESK-SETUP.md").read_text()
    assert str(origin) in text or "git clone" in text
    assert "github.com/LeJuanjo/twindesk" in text
    assert "TWINDESK-SETUP.md" in run(origin, "ls-tree", "-r", "--name-only", "main").splitlines()


def test_setup_file_uses_gh_clone_for_github_urls(tmp_path):
    text = enable.setup_instructions("https://github.com/me/proj.git", "proj")
    assert "gh repo clone me/proj" in text
    assert "proj" in text


def test_enable_does_not_overwrite_an_existing_setup_file(clone):
    a = clone("a")
    (a / "TWINDESK-SETUP.md").write_text("my own notes\n")
    enable.enable(a)
    assert (a / "TWINDESK-SETUP.md").read_text() == "my own notes\n"
