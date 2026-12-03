"""The `.claude-sync` marker: committed to the project, switches automatic sync on."""
from __future__ import annotations

import json
from pathlib import Path

MARKER = ".claude-sync"
DEFAULTS = {"large_file_mb": 50, "auto_commit": True}


def is_enabled(project: Path) -> bool:
    return (Path(project) / MARKER).is_file()


def read(project: Path) -> dict:
    data = dict(DEFAULTS)
    try:
        loaded = json.loads((Path(project) / MARKER).read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data.update(loaded)
    except (OSError, ValueError):
        pass
    return data


def write(project: Path, large_file_mb: int = 50, auto_commit: bool = True) -> None:
    (Path(project) / MARKER).write_text(
        json.dumps({"large_file_mb": large_file_mb, "auto_commit": auto_commit}, indent=2) + "\n",
        encoding="utf-8",
    )


def find_root(start: Path) -> Path:
    """Nearest folder at or above `start` that holds the marker; `start` itself if none does."""
    start = Path(start)
    for folder in (start, *start.parents):
        if is_enabled(folder):
            return folder
    return start
