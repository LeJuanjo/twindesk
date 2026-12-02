"""Copy large files to/from a Google Drive folder, verifying hashes.

Drive is only a transport. Files are copied to a temp name, verified, then
renamed, so a partial file never appears under its real name.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import manifest


@dataclass
class PullReport:
    copied: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    unchanged: list = field(default_factory=list)


def project_dir(drive_root: Path, project_name: str) -> Path:
    return Path(drive_root) / "ProjectSync" / project_name


def _atomic_copy(src: Path, dst: Path, expected_sha: str) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    shutil.copyfile(src, tmp)
    if manifest.sha256(tmp) != expected_sha:
        tmp.unlink()
        return False
    os.replace(tmp, dst)
    return True


def push(project: Path, drive_dir: Path, rel_paths: list) -> dict:
    entries = {}
    for rel in rel_paths:
        src = project / rel
        digest = manifest.sha256_cached(project, rel)
        if not _atomic_copy(src, drive_dir / rel, digest):
            raise OSError(f"copy to Drive failed verification: {rel}")
        entries[rel] = {"size": src.stat().st_size, "sha256": digest}
    return entries


def pull(project: Path, drive_dir: Path, entries: dict) -> PullReport:
    report = PullReport()
    for rel, entry in entries.items():
        local = project / rel
        if local.exists() and manifest.sha256_cached(project, rel) == entry["sha256"]:
            report.unchanged.append(rel)
            continue
        remote = drive_dir / rel
        if remote.exists() and _atomic_copy(remote, local, entry["sha256"]):
            report.copied.append(rel)
        else:
            report.pending.append(rel)
    return report
