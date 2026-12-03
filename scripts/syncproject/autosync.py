"""Automatic sync run by the Claude Code hooks: `pull` at session start, `push` after each turn.

Both functions return a list of short alert lines (empty when all is well) and never raise.
"""
from __future__ import annotations

import datetime
from pathlib import Path

from . import drive, gitops, manifest, marker

ALERT_FILE = "sync-alert.txt"
RECENT_DAYS = 14  # only mention other-machine branches touched this recently


def _git_dir(project: Path) -> Path:
    r = gitops.git(project, "rev-parse", "--absolute-git-dir")
    return Path(r.stdout.strip()) if r.returncode == 0 else Path(project) / ".git"


def record_alert(project: Path, line: str) -> None:
    line = line.replace("\n", " ")
    path = _git_dir(project) / ALERT_FILE
    try:
        if path.exists() and line in path.read_text(encoding="utf-8").splitlines():
            return
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def take_alerts(project: Path) -> list:
    path = _git_dir(project) / ALERT_FILE
    try:
        lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        path.unlink()
        return lines
    except OSError:
        return []


def _first_line(text: str) -> str:
    return (text.strip().splitlines() or ["unknown error"])[0]


def _active(project: Path) -> bool:
    return marker.is_enabled(project) and gitops.has_origin(project)


def _remote_branch_exists(project: Path, branch: str) -> bool:
    return gitops.git(project, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{branch}").returncode == 0


def _rebase_onto_remote(project: Path, branch: str) -> list:
    if not _remote_branch_exists(project, branch):
        return []
    r = gitops.git(project, "pull", "--rebase", "--autostash", "origin", branch)
    if r.returncode != 0:
        gitops.git(project, "rebase", "--abort")
        return [f"conflict with origin/{branch}; your local work is kept but not synced. Resolve by hand: {_first_line(r.stderr or r.stdout)}"]
    return []


def _restore_big_files(project: Path, cfg: dict) -> list:
    entries = manifest.read(project)
    if not entries:
        return []
    if not cfg.get("drive_root"):
        return ["Google Drive folder not configured; big files were not copied. Run install --drive-root <path>."]
    report = drive.pull(project, drive.project_dir(Path(cfg["drive_root"]), gitops.project_id(project)), entries)
    if report.pending:
        return ["still syncing from Google Drive (will retry): " + ", ".join(report.pending)]
    return []


def _default_branch(project: Path) -> str:
    r = gitops.git(project, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip().split("/", 1)[-1]
    return "main" if _remote_branch_exists(project, "main") else "master"


def _keep_default_branch_current(project: Path, current: str) -> list:
    """While on another branch, still fast-forward the local default branch (main) from origin."""
    default = _default_branch(project)
    if current == default or not _remote_branch_exists(project, default):
        return []
    r = gitops.git(project, "fetch", "origin", f"{default}:{default}")
    if r.returncode != 0:
        return [f"could not fast-forward local {default} from origin/{default} (it has local commits or is "
                f"checked out elsewhere); resolve by hand: {_first_line(r.stderr)}"]
    return []


def _other_branch_alerts(project: Path, current: str) -> list:
    """Recent, unmerged branches made by auto-sync on another machine (not the default branch)."""
    default = _default_branch(project)
    cutoff = int(datetime.datetime.now().timestamp()) - RECENT_DAYS * 86400
    fmt = "%(refname:short)%09%(committerdate:unix)%09%(subject)"
    rows = gitops.git(project, "for-each-ref", f"--format={fmt}", "refs/remotes/origin/").stdout.splitlines()
    alerts = []
    for row in rows:
        ref, _, rest = row.partition("\t")
        stamp, _, subject = rest.partition("\t")
        if not ref.startswith("origin/"):
            continue  # e.g. the bare `origin` pointer behind origin/HEAD
        name = ref[len("origin/"):]
        if name in ("HEAD", current, default) or not subject.startswith("Auto-sync from"):
            continue
        if not stamp.isdigit() or int(stamp) < cutoff:
            continue
        if gitops.git(project, "merge-base", "--is-ancestor", ref, "HEAD").returncode == 0:
            continue
        alerts.append(
            f"branch {name} has unmerged work synced from another machine; you are on {current}. "
            f"To continue it: git switch {name}"
        )
    return alerts


def pull(project: Path, cfg: dict) -> list:
    project = Path(project)
    try:
        if not _active(project):
            return []
        alerts = take_alerts(project)
        fetched = gitops.git(project, "fetch", "--prune", "origin")
        if fetched.returncode != 0:
            return alerts + [f"pull failed (offline?): {_first_line(fetched.stderr)}"]
        branch = gitops.current_branch(project)
        if not branch:
            return alerts + ["HEAD is detached; sync skipped. Check out a branch."]
        alerts += _rebase_onto_remote(project, branch)
        alerts += _keep_default_branch_current(project, branch)
        alerts += _restore_big_files(project, cfg)
        alerts += _other_branch_alerts(project, branch)
        return alerts
    except Exception as e:  # hooks must never break a session
        return [f"sync error during pull: {e}"]


def _ensure_gitignored(project: Path, rels) -> None:
    path = project / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    missing = [f"/{r}" for r in sorted(rels) if f"/{r}" not in lines]
    if missing:
        path.write_text("\n".join(lines + missing) + "\n", encoding="utf-8")


def _copy_big_files_to_drive(project: Path, cfg: dict):
    """Returns (alerts, rels that could not be copied and must stay out of the commit)."""
    entries = manifest.read(project)
    limit_mb = marker.read(project)["large_file_mb"]
    candidates = {p.relative_to(project).as_posix() for p in manifest.find_large(project, limit_mb)}
    candidates |= {rel for rel in entries if (project / rel).exists()}
    changed = [
        rel for rel in sorted(candidates)
        if rel not in entries or entries[rel]["sha256"] != manifest.sha256_cached(project, rel)
    ]
    if not changed:
        return [], set()
    if not cfg.get("drive_root"):
        return [
            "Google Drive folder not configured; big files kept out of git but NOT copied: "
            + ", ".join(changed) + ". Run install --drive-root <path>."
        ], set(changed)
    try:
        new = drive.push(project, drive.project_dir(Path(cfg["drive_root"]), gitops.project_id(project)), changed)
    except OSError as e:
        return [f"copy to Google Drive failed: {e}"], set(changed)
    entries.update(new)
    manifest.write(project, entries)
    _ensure_gitignored(project, entries)
    return [], set()


def _push(project: Path, cfg: dict) -> list:
    if not _active(project):
        return []
    if not marker.read(project)["auto_commit"]:
        return []  # pull-only project: the user commits and pushes by hand
    branch = gitops.current_branch(project)
    if not branch:
        return ["HEAD is detached; sync skipped. Check out a branch."]
    alerts = _restore_big_files(project, cfg)
    big_alerts, skipped = _copy_big_files_to_drive(project, cfg)
    alerts += big_alerts

    secrets = gitops.untracked_secrets(project)
    gitops.git(project, "add", "-A")
    keep_out = sorted(set(secrets) | skipped)
    if keep_out:
        gitops.git(project, "update-index", "--force-remove", "-z", "--stdin", input="\0".join(keep_out) + "\0")
    if gitops.git(project, "diff", "--cached", "--quiet").returncode != 0:
        message = f"Auto-sync from {gitops.machine_name()} {datetime.datetime.now():%Y-%m-%d %H:%M}"
        c = gitops.git(project, "commit", "-q", "-m", message)
        if c.returncode != 0:
            return alerts + [f"commit failed: {_first_line(c.stderr or c.stdout)}"]

    fetched = gitops.git(project, "fetch", "--prune", "origin")
    if fetched.returncode != 0:
        return alerts + [f"push failed (offline?): {_first_line(fetched.stderr)}"]
    conflict = _rebase_onto_remote(project, branch)
    if conflict:
        return alerts + conflict
    pushed = gitops.git(project, "push", "-q", "-u", "origin", branch)
    if pushed.returncode != 0:
        alerts.append(f"push failed: {_first_line(pushed.stderr)}")
    return alerts


def push(project: Path, cfg: dict) -> list:
    project = Path(project)
    try:
        alerts = _push(project, cfg)
    except Exception as e:  # hooks must never break a session
        alerts = [f"sync error during push: {e}"]
    for line in alerts:
        record_alert(project, line)
    return alerts
