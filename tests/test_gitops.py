import socket
import subprocess

import pytest

from conftest import run
from syncproject import gitops


def test_machine_name_is_sanitised(monkeypatch):
    monkeypatch.setattr(socket, "gethostname", lambda: "My_PC.local")
    assert gitops.machine_name() == "my-pc-local"


def test_current_branch_empty_when_detached(clone):
    a = clone("a")
    assert gitops.current_branch(a) == "main"
    run(a, "checkout", "-q", "--detach")
    assert gitops.current_branch(a) == ""


def test_secret_warnings_lists_ignored_env(clone):
    a = clone("a")
    (a / ".gitignore").write_text(".env\n*.key\nbuild/\n")
    (a / ".env").write_text("S=1")
    (a / "api.key").write_text("k")
    (a / "build").mkdir()
    (a / "build" / "out.bin").write_text("o")
    found = gitops.secret_warnings(a)
    assert sorted(found) == [".env", "api.key"]


def test_secret_warnings_includes_unignored_untracked_secrets(clone):
    a = clone("a")
    (a / ".env").write_text("T=1")
    assert gitops.secret_warnings(a) == [".env"]


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/me/my-proj.git", "my-proj"),
    ("git@github.com:me/my-proj.git", "my-proj"),
    ("https://github.com/me/my-proj", "my-proj"),
    ("C:\\repos\\thing.git", "thing"),
])
def test_project_id_from_origin_url(tmp_path, url, expected):
    repo = tmp_path / "differently-named-folder"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    run(repo, "remote", "add", "origin", url)
    assert gitops.project_id(repo) == expected


def test_project_id_falls_back_to_folder_name(tmp_path):
    repo = tmp_path / "folder"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    assert gitops.project_id(repo) == "folder"
