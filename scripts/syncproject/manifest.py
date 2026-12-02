"""Manifest of large files: `<sha256>  <size>  <posix path>` per line."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

MANIFEST_REL = Path(".sync") / "large-files.txt"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_cached(project: Path, rel: str) -> str:
    """sha256 of project/rel, remembered in .git/ while size and mtime are unchanged."""
    path = Path(project) / rel
    st = path.stat()
    git_dir = Path(project) / ".git"
    cache_file = git_dir / "sync-hash-cache.json"
    cache = {}
    if git_dir.is_dir():
        try:
            cache = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        hit = cache.get(rel)
        if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
            return hit[2]
    digest = sha256(path)
    if git_dir.is_dir():
        cache[rel] = [st.st_size, st.st_mtime_ns, digest]
        try:
            cache_file.write_text(json.dumps(cache), encoding="utf-8")
        except OSError:
            pass
    return digest


def read(project: Path) -> dict:
    path = project / MANIFEST_REL
    if not path.exists():
        return {}
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, size, rel = line.split("  ", 2)
        entries[rel] = {"size": int(size), "sha256": digest}
    return entries


def write(project: Path, entries: dict) -> None:
    path = project / MANIFEST_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{e['sha256']}  {e['size']}  {rel}" for rel, e in sorted(entries.items())]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _candidates(project: Path):
    """Untracked, non-ignored files if this is a git repo; else every file (minus .git)."""
    r = subprocess.run(
        ["git", "ls-files", "-z", "--others", "--exclude-standard"], cwd=project, capture_output=True
    )
    if r.returncode == 0:
        return [project / p for p in r.stdout.decode("utf-8").split("\0") if p]
    found = []
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d != ".git"]
        found.extend(Path(root) / name for name in files)
    return found


def find_large(project: Path, threshold_mb: int) -> list:
    limit = threshold_mb * 1024 * 1024
    return sorted(p for p in _candidates(project) if p.is_file() and p.stat().st_size > limit)
