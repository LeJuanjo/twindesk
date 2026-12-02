#!/usr/bin/env python3
"""Install the sync-project skill on this machine, in one step.

    python install.py                      # put the skill in place, install the sync hooks, find Google Drive
    python install.py --drive-root PATH    # say where "My Drive" is
    python install.py --no-hooks           # only put the skill in place

Safe to run again. Never overwrites a skill folder that is not this one.
"""
from __future__ import annotations

import argparse
import os
import string
import subprocess
import sys
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parent
SKILL_NAME = "sync-project"


def link_skill(src: Path, dest: Path) -> str:
    """Make `dest` point at `src` (symlink; junction on Windows). Returns a one-line status."""
    if dest.exists() or dest.is_symlink():
        try:
            if dest.exists() and os.path.samefile(dest, src):
                return "already in place"
        except OSError:
            pass
        return f"skipped: {dest} already exists and is not this copy; rename or remove it, then re-run"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(src, dest, target_is_directory=True)
        return "linked"
    except OSError as e:
        if os.name != "nt":
            return f"failed: {e}"
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(dest), str(src)], capture_output=True, text=True)
    return "linked" if r.returncode == 0 else f"failed: {r.stdout.strip() or r.stderr.strip()}"


def candidate_drive_roots(home: Optional[Path] = None, windows: Optional[bool] = None) -> list:
    home = Path(home) if home else Path.home()
    windows = (os.name == "nt") if windows is None else windows
    found = []
    if windows:
        found += [Path(f"{L}:\\My Drive") for L in string.ascii_uppercase[6:]]  # G: upwards
    else:
        found += sorted((home / "Library" / "CloudStorage").glob("GoogleDrive-*/My Drive"))
    found += [home / "Google Drive" / "My Drive", home / "Google Drive"]
    return [p for p in found if p.is_dir()]


def detect_drive_root(candidates: list) -> Optional[Path]:
    existing = [Path(c) for c in candidates if Path(c).is_dir()]
    return existing[0] if len(existing) == 1 else None


def install_sync_hooks(drive_root: Optional[str]) -> int:
    sys.path.insert(0, str(REPO / "scripts"))
    from syncproject import cli, config

    argv = ["install"]
    if drive_root:
        argv += ["--drive-root", drive_root]
    elif not config.load().get("drive_root"):
        found = detect_drive_root(candidate_drive_roots())
        if found:
            argv += ["--drive-root", str(found)]
            print(f"OK: found your Google Drive folder: {found}")
        else:
            print("WARN: could not find your Google Drive folder. Only needed for files over 50 MB; "
                  "set it later with: sync_project.py install --drive-root <path to My Drive>")
    return cli.main(argv)


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(prog="install.py")
    parser.add_argument("--skills-dir")
    parser.add_argument("--drive-root")
    parser.add_argument("--no-hooks", action="store_true")
    args = parser.parse_args(argv)

    skills_dir = Path(args.skills_dir or os.environ.get("CLAUDE_SKILLS_DIR") or Path.home() / ".claude" / "skills")
    status = link_skill(REPO, skills_dir / SKILL_NAME)
    bad = status.startswith(("skipped", "failed"))
    print(f"{'WARN' if bad else 'OK'}: skill {SKILL_NAME}: {status}")
    rc = 1 if status.startswith("failed") else 0
    if not args.no_hooks:
        hooks_rc = install_sync_hooks(args.drive_root)
        rc = rc or hooks_rc
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
