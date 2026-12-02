"""Merge the sync hooks into Claude Code's user-level settings.json."""
from __future__ import annotations

import copy
import datetime
import json
import os
from pathlib import Path

NEEDLE = "sync_project.py"
EVENTS = (("SessionStart", "pull", 60), ("Stop", "push", 120))


def _command(python_exe: str, script, mode: str) -> str:
    return f'"{python_exe}" "{script}" {mode}'


def _is_ours(hook: dict) -> bool:
    return NEEDLE in str(hook.get("command", ""))


def install(settings_path: Path, python_exe: str, script) -> bool:
    """Add/refresh our two hooks, keeping everything else. Returns True if the file changed."""
    settings_path = Path(settings_path)
    raw = settings_path.read_text(encoding="utf-8") if settings_path.exists() else None
    data = {}
    if raw is not None and raw.strip():
        try:
            data = json.loads(raw)
        except ValueError as e:
            raise ValueError(f"{settings_path} is not valid JSON ({e}); not touching it") from e
        if not isinstance(data, dict):
            raise ValueError(f"{settings_path} does not contain a JSON object; not touching it")

    new = copy.deepcopy(data)
    hooks_cfg = new.setdefault("hooks", {})
    changed = False
    for event, mode, timeout in EVENTS:
        want = {"type": "command", "command": _command(python_exe, script, mode), "timeout": timeout}
        groups = hooks_cfg.setdefault(event, [])
        existing = [h for g in groups for h in g.get("hooks", []) if _is_ours(h)]
        if existing == [want]:
            continue
        changed = True
        for g in groups:
            g["hooks"] = [h for h in g.get("hooks", []) if not _is_ours(h)]
        groups[:] = [g for g in groups if g.get("hooks")]
        groups.append({"hooks": [want]})
    if not changed:
        return False

    settings_path.parent.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        settings_path.with_name(f"{settings_path.name}.bak-{stamp}").write_text(raw, encoding="utf-8")
    tmp = settings_path.with_name(settings_path.name + ".tmp")
    tmp.write_text(json.dumps(new, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, settings_path)
    return True
