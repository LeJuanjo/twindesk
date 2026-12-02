"""Small git helpers shared by the sync code. Nothing here raises on git failure."""
from __future__ import annotations

import fnmatch
import os
import re
import socket
import subprocess
from pathlib import Path
from typing import Optional

SECRET_PATTERNS = (".env*", "*.pem", "*.key")


def machine_name() -> str:
    return re.sub(r"[^a-z0-9]+", "-", socket.gethostname().lower()).strip("-")


def git(project: Path, *args: str, env: Optional[dict] = None, input: Optional[str] = None):
    full_env = None
    if env:
        full_env = dict(os.environ)
        full_env.update(env)
    return subprocess.run(
        ["git", *args], cwd=project, capture_output=True, text=True, env=full_env, input=input
    )


def has_origin(project: Path) -> bool:
    return git(project, "remote", "get-url", "origin").returncode == 0


def current_branch(project: Path) -> str:
    """Branch name, or empty string when HEAD is detached."""
    r = git(project, "symbolic-ref", "--short", "-q", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else ""


def project_id(project: Path) -> str:
    """Stable name for a project across machines: the origin repo name, else the folder name."""
    r = git(project, "remote", "get-url", "origin")
    url = r.stdout.strip() if r.returncode == 0 else ""
    if url:
        name = re.split(r"[/\\:]", url.rstrip("/\\"))[-1]
        if name.endswith(".git"):
            name = name[:-4]
        if name:
            return name
    return project.name


def is_secret(path: str) -> bool:
    return any(fnmatch.fnmatch(Path(path).name, pat) for pat in SECRET_PATTERNS)


def untracked_secrets(project: Path) -> list:
    r = git(project, "ls-files", "--others", "--exclude-standard", "-z")
    return [p for p in r.stdout.split("\0") if p and is_secret(p)]


def secret_warnings(project: Path) -> list:
    """Secret-looking files that are NOT synced: ignored ones, and untracked ones we leave out."""
    r = git(project, "ls-files", "--others", "--ignored", "--exclude-standard", "-z")
    ignored = [p for p in r.stdout.split("\0") if p and is_secret(p)]
    return sorted(set(ignored) | set(untracked_secrets(project)))
