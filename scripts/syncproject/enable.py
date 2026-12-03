"""One-time per-project setup: repo, marker, ignore rules, first push."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from . import autosync, config, gitops, marker

JUNK_DIRS = ("node_modules/", ".venv/", "venv/")  # never worth syncing; ignored when present


def gh_create_remote(project: Path) -> bool:
    r = subprocess.run(
        ["gh", "repo", "create", Path(project).name, "--private", "--source", str(project), "--remote", "origin"],
        capture_output=True,
        text=True,
    )
    return r.returncode == 0


def gh_identity() -> Optional[Tuple[str, str]]:
    """(name, GitHub noreply email) for the signed-in `gh` user, or None."""
    try:
        r = subprocess.run(["gh", "api", "user"], capture_output=True, text=True)
        if r.returncode != 0:
            return None
        d = json.loads(r.stdout)
        return (d.get("name") or d["login"], f"{d['id']}+{d['login']}@users.noreply.github.com")
    except (OSError, ValueError, KeyError):
        return None


def github_slug(url: str) -> Optional[str]:
    """`owner/repo` for a GitHub URL, else None."""
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def gh_visibility(url: str) -> Optional[str]:
    """PUBLIC / PRIVATE / INTERNAL for a GitHub remote, or None when unknown."""
    slug = github_slug(url)
    if not slug:
        return None
    try:
        r = subprocess.run(
            ["gh", "repo", "view", slug, "--json", "visibility", "-q", ".visibility"],
            capture_output=True, text=True,
        )
    except OSError:
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


def gh_existing_repo_url(project: Path) -> Optional[str]:
    """URL of a repo named like the project folder on the signed-in GitHub account, if there is one."""
    try:
        login = subprocess.run(["gh", "api", "user", "-q", ".login"], capture_output=True, text=True)
        if login.returncode != 0 or not login.stdout.strip():
            return None
        r = subprocess.run(
            ["gh", "repo", "view", f"{login.stdout.strip()}/{Path(project).name}", "--json", "url", "-q", ".url"],
            capture_output=True, text=True,
        )
    except OSError:
        return None
    return r.stdout.strip() + ".git" if r.returncode == 0 and r.stdout.strip() else None


def clone_command(url: str) -> str:
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    return f"gh repo clone {m.group(1)}/{m.group(2)}" if m else f"git clone {url}"


SETUP_FILE = "TWINDESK-SETUP.md"


def setup_instructions(url: str, name: str) -> str:
    """Text for the other computer: how to finish the sync there. Meant to be copied into Claude Code."""
    return f"""# Finish the sync of {name} on your other computer

This project syncs automatically with twindesk (https://github.com/LeJuanjo/twindesk).
On the other computer, open Claude Code, paste everything under the line below and send it.

---

Set up the project "{name}" on this computer so it keeps syncing with my other computer.

1. If the twindesk skill is not installed yet (no ~/.claude/skills/twindesk folder), install it from github.com/LeJuanjo/twindesk by following the "Instructions for Claude" section of its README. Check that git, gh (signed in), Python 3.9+ and Google Drive for desktop are present, and tell me what is missing instead of guessing.
2. Ask me which folder my projects live in, then clone it there, unless a folder named {name} already exists: `{clone_command(url)}`
3. From inside the project folder, run the twindesk pull once and check that the end of the log (~/.claude/scripts/project-sync.log on Mac, %USERPROFILE%\\.claude\\scripts\\project-sync.log on Windows) says "[pull] ok".
4. If the project has files over 50 MB, tell me whether they arrived through Google Drive or are still syncing.
5. Tell me what you did. Do not create or delete GitHub repos.
"""


def _write_setup_file(project: Path, url: str) -> None:
    path = project / SETUP_FILE
    if not path.exists():
        path.write_text(setup_instructions(url, project.name), encoding="utf-8")


def _is_repo_root(project: Path) -> bool:
    r = gitops.git(project, "rev-parse", "--show-toplevel")
    return r.returncode == 0 and Path(r.stdout.strip()).resolve() == project.resolve()


def _ensure_ignore_patterns(project: Path) -> None:
    path = project / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    junk = [d for d in JUNK_DIRS if (project / d.rstrip("/")).is_dir()]
    missing = [p for p in (*gitops.SECRET_PATTERNS, *junk) if p not in lines]
    if missing:
        path.write_text("\n".join(lines + missing) + "\n", encoding="utf-8")


def _ensure_identity(project: Path) -> None:
    if gitops.git(project, "config", "user.email").stdout.strip():
        return
    ident = gh_identity()
    if ident:
        gitops.git(project, "config", "--local", "user.name", ident[0])
        gitops.git(project, "config", "--local", "user.email", ident[1])


def enable(project: Path, create_repo: bool = False, use_existing: bool = False,
           allow_public: bool = False, auto_commit: bool = True) -> list:
    project = Path(project)
    lines = []
    if not _is_repo_root(project):
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=project, check=True)
        lines.append("Created a git repository.")
    _ensure_ignore_patterns(project)
    _ensure_identity(project)

    if not gitops.has_origin(project):
        existing = gh_existing_repo_url(project) if (create_repo or use_existing) else None
        if use_existing:
            if not existing:
                return lines + [f"No repo named {project.name} found on your GitHub account."]
            gitops.git(project, "remote", "add", "origin", existing)
            lines.append(f"Connected to your existing repo {existing}.")
        elif create_repo:
            if existing:
                return lines + [
                    f"A repo named {project.name} already exists on your GitHub ({existing}). "
                    "If it is this project, re-run with --use-existing to connect to it "
                    "(your files get merged on top of what is there). Otherwise rename the folder."
                ]
            if not gh_create_remote(project):
                return lines + ["Could not create the GitHub repo. Is `gh` installed and signed in (gh auth login)?"]
            lines.append("Created a private GitHub repo.")
        else:
            return lines + [
                "No GitHub repo yet. Re-run with --create-repo to create a private one, "
                "or --use-existing to connect to one that already exists."
            ]

    url = gitops.git(project, "remote", "get-url", "origin").stdout.strip()
    if not allow_public and gh_visibility(url) == "PUBLIC":
        return lines + [
            f"{url} is a PUBLIC repo; automatic sync would publish every change. "
            "Re-run with --allow-public if that is what you want."
        ]
    if not marker.is_enabled(project):
        marker.write(project, auto_commit=auto_commit)
    _write_setup_file(project, url)
    if marker.read(project)["auto_commit"]:
        alerts = autosync.push(project, config.load())
        lines += alerts or ["Synced. From now on it syncs automatically."]
    else:
        alerts = autosync.pull(project, config.load())
        lines += alerts or ["Pull-only sync is on: this machine pulls at every session start and never commits or pushes by itself."]
        lines.append("Commit and push .claude-sync (and .gitignore, TWINDESK-SETUP.md) yourself so the other machine picks the project up.")
    lines.append(f"On your other machine run: {clone_command(url)}")
    lines.append(f"Or paste the prompt in {SETUP_FILE} (in the project folder) into Claude Code there.")
    return lines
