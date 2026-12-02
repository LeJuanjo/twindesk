import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import subprocess

import pytest


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for k, v in {
        "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }.items():
        monkeypatch.setenv(k, v)


def run(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def origin(tmp_path):
    """A bare origin seeded with one commit on main."""
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(bare), str(seed)], check=True, capture_output=True)
    (seed / "README.md").write_text("hello\n")
    run(seed, "add", "-A")
    run(seed, "commit", "-q", "-m", "init")
    run(seed, "branch", "-M", "main")
    run(seed, "push", "-q", "-u", "origin", "main")
    return bare


@pytest.fixture
def clone(tmp_path, origin):
    def _clone(name):
        dest = tmp_path / name
        subprocess.run(["git", "clone", "-q", str(origin), str(dest)], check=True, capture_output=True)
        return dest
    return _clone
