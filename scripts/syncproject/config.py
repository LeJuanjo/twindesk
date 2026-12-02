"""Per-machine config, stored outside any project and never synced."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional



def default_path() -> Path:
    override = os.environ.get("SYNC_PROJECT_CONFIG")
    return Path(override) if override else Path.home() / ".claude" / "sync-config.json"


DEFAULTS = {"large_file_mb": 50, "drive_root": None}


def load(path: Optional[Path] = None) -> dict:
    path = path or default_path()
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    return cfg


def save(cfg: dict, path: Optional[Path] = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
