import datetime as dt
import hashlib
import json
import shlex
import subprocess
from pathlib import Path
from typing import Any

from .constants import CONFIG_DIR, RUNS_DIR
from .workspace import ensure_dir


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def detect_tool_versions(command: str) -> dict[str, str]:
    parts = shlex.split(command)
    tools: list[str] = []
    if parts:
        tools.append(parts[0])
    versions: dict[str, str] = {}
    for tool in tools:
        try:
            proc = subprocess.run(
                [tool, "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            out = (proc.stdout or proc.stderr or "").splitlines()
            versions[tool] = out[0].strip() if out else "unknown"
        except Exception:
            versions[tool] = "unknown"
    return versions


def save_run_metadata(workspace_root: Path, payload: dict[str, Any]) -> Path:
    run_id = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    runs_dir = workspace_root / CONFIG_DIR / RUNS_DIR
    ensure_dir(runs_dir)
    path = runs_dir / f"{run_id}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")
    return path
