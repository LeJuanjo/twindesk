"""Entry point. `pull` and `push` are hook modes: they always return 0 and never raise."""
from __future__ import annotations

import argparse
import datetime
import os
import sys
from pathlib import Path

from . import autosync, config, enable, hooks, marker

MAX_LOG_BYTES = 500_000


def log_path() -> Path:
    override = os.environ.get("SYNC_PROJECT_LOG")
    return Path(override) if override else Path.home() / ".claude" / "scripts" / "project-sync.log"


def log(mode: str, message: str) -> None:
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > MAX_LOG_BYTES:
            tail = path.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
            path.write_text("\n".join(tail) + "\n", encoding="utf-8")
        stamp = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{stamp} [{mode}] {message}\n")
    except OSError:
        pass


def project_dir(args) -> Path:
    return Path(args.project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def run_hook(mode: str, args) -> int:
    project = marker.find_root(project_dir(args))
    try:
        if not marker.is_enabled(project):
            return 0
        fn = autosync.pull if mode == "pull" else autosync.push
        alerts = fn(project, config.load())
        for line in alerts:
            log(mode, line)
            if mode == "pull":
                print(f"project-sync: {line}")
        if not alerts:
            log(mode, f"ok ({project.name})")
    except Exception as e:  # a hook must never break Claude
        log(mode, f"unexpected error: {e}")
    return 0


def cmd_install() -> int:
    settings = Path(os.environ.get("CLAUDE_SETTINGS_PATH") or Path.home() / ".claude" / "settings.json")
    script = Path(__file__).resolve().parent.parent / "sync_project.py"
    try:
        changed = hooks.install(settings, sys.executable, script)
    except ValueError as e:
        print(f"STOP: {e}")
        return 1
    print(f"OK: hooks {'installed in' if changed else 'already installed in'} {settings}")
    if not config.load().get("drive_root"):
        print("WARN: Google Drive folder not set. Projects with big files need: install --drive-root <path>")
    return 0


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(prog="sync_project")
    parser.add_argument("command", choices=["pull", "push", "install", "enable"])
    parser.add_argument("--project")
    parser.add_argument("--drive-root")
    parser.add_argument("--create-repo", action="store_true")
    parser.add_argument("--use-existing", action="store_true")
    parser.add_argument("--allow-public", action="store_true")
    parser.add_argument("--no-auto-commit", action="store_true",
                        help="pull-only: never commit or push automatically")
    args = parser.parse_args(argv)
    if args.command in ("pull", "push"):
        return run_hook(args.command, args)
    if args.drive_root:
        cfg = config.load()
        cfg["drive_root"] = args.drive_root
        config.save(cfg)
    if args.command == "install":
        return cmd_install()
    for line in enable.enable(project_dir(args), create_repo=args.create_repo,
                              use_existing=args.use_existing, allow_public=args.allow_public,
                              auto_commit=not args.no_auto_commit):
        print(line)
    return 0
