import json
import os
from pathlib import Path
from typing import Any


USER_CONFIG_DIR = Path.home() / ".bioclaw"
USER_CONFIG_FILE = USER_CONFIG_DIR / "settings.json"


DEFAULT_USER_CONFIG = {
    "default_workspace": None,
    "model": None,
    "api_base": None,
    "api_key": None,
    "api_key_env": None,
}


class UserConfigError(RuntimeError):
    pass


def load_user_config() -> dict[str, Any]:
    if not USER_CONFIG_FILE.exists():
        return dict(DEFAULT_USER_CONFIG)
    try:
        raw = json.loads(USER_CONFIG_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UserConfigError(f"Invalid user config JSON: {USER_CONFIG_FILE} ({exc})") from exc
    if not isinstance(raw, dict):
        raise UserConfigError(f"Invalid user config format: {USER_CONFIG_FILE} must be a JSON object")
    out = dict(DEFAULT_USER_CONFIG)
    for key in out.keys():
        if key in raw:
            out[key] = raw[key]
    return out


def save_user_config(config: dict[str, Any]) -> None:
    USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(USER_CONFIG_DIR, 0o700)
    except OSError:
        pass
    payload = dict(DEFAULT_USER_CONFIG)
    for key in payload.keys():
        if key in config:
            payload[key] = config[key]
    USER_CONFIG_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(USER_CONFIG_FILE, 0o600)
    except OSError:
        pass


def set_user_config_value(key: str, value: Any) -> dict[str, Any]:
    cfg = load_user_config()
    if key not in DEFAULT_USER_CONFIG:
        raise UserConfigError(f"Unsupported config key: {key}")
    cfg[key] = value
    save_user_config(cfg)
    return cfg


def clear_user_config_value(key: str) -> dict[str, Any]:
    return set_user_config_value(key, None)


def validate_user_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in DEFAULT_USER_CONFIG.keys():
        value = config.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            errors.append(f"`{key}` must be a non-empty string or null")
    ws = config.get("default_workspace")
    if isinstance(ws, str) and ws.strip():
        cfg_path = Path(ws).expanduser().resolve() / ".bioclaw" / "config.json"
        if not cfg_path.exists():
            errors.append(f"default workspace is not initialized: {cfg_path}")
    return errors
