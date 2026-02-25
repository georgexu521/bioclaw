import json
import os
from pathlib import Path
from typing import Any

from .constants import CONFIG_DIR, CONFIG_FILE
from .user_config import load_user_config


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def find_workspace_root(start: Path) -> Path | None:
    current = start.resolve()
    for candidate in [current, *current.parents]:
        cfg = candidate / CONFIG_DIR / CONFIG_FILE
        if cfg.exists():
            return candidate
    return None


def load_config(workspace_root: Path) -> dict[str, Any]:
    cfg_path = workspace_root / CONFIG_DIR / CONFIG_FILE
    if not cfg_path.exists():
        raise RuntimeError(
            f"Missing config: {cfg_path}\n"
            f"Next step: initialize workspace -> `bioclaw init --workspace {workspace_root}`\n"
            "Then set default workspace if needed -> "
            f"`bioclaw config workspace set {workspace_root}`"
        )
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def write_config(workspace_root: Path, config: dict[str, Any]) -> None:
    cfg_path = workspace_root / CONFIG_DIR / CONFIG_FILE
    ensure_dir(cfg_path.parent)
    cfg_path.write_text(json.dumps(config, indent=2), encoding="utf-8")


def real_root(workspace_root: Path) -> str:
    return os.path.realpath(str(workspace_root))


def resolve_inside(workspace_root: Path, path_arg: str) -> Path:
    root = real_root(workspace_root)
    raw = Path(path_arg)
    target = raw if raw.is_absolute() else (workspace_root / raw)
    resolved = Path(os.path.realpath(str(target)))
    if os.path.commonpath([root, str(resolved)]) != root:
        raise RuntimeError(f"Path escapes workspace root: {path_arg}")
    return resolved


def resolve_output_inside(workspace_root: Path, path_arg: str) -> Path:
    root = real_root(workspace_root)
    raw = Path(path_arg)
    target = raw if raw.is_absolute() else (workspace_root / raw)
    parent = Path(os.path.realpath(str(target.parent)))
    if os.path.commonpath([root, str(parent)]) != root:
        raise RuntimeError(f"Output path escapes workspace root: {path_arg}")
    return parent / target.name


def workspace_from_value(workspace_value: str | None) -> Path:
    if workspace_value:
        root = Path(workspace_value).expanduser().resolve()
    else:
        env_ws = os.getenv("BIOCLAW_WORKSPACE")
        if env_ws:
            root = Path(env_ws).expanduser().resolve()
        else:
            user_cfg = load_user_config()
            default_ws = user_cfg.get("default_workspace")
            if isinstance(default_ws, str) and default_ws.strip():
                root = Path(default_ws).expanduser().resolve()
            else:
                found = find_workspace_root(Path.cwd())
                if not found:
                    raise RuntimeError(
                        "Could not find workspace root. Run `bioclaw init` first, "
                        "or set `BIOCLAW_WORKSPACE`, or use `bioclaw config workspace set <path>`."
                    )
                root = found
    cfg = load_config(root)
    cfg_root = Path(cfg["workspace_root"]).resolve()
    if cfg_root != root:
        raise RuntimeError(f"Workspace mismatch. Config root={cfg_root}, actual={root}")
    return root
