import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .constants import CHAT_POLICY_FILE, CONFIG_DIR

DEFAULT_READ_COMMANDS = [
    "cd",
    "bash",
    "sh",
    "ls",
    "pwd",
    "which",
    "uname",
    "cat",
    "rg",
    "grep",
    "find",
    "head",
    "tail",
    "wc",
    "echo",
    "python3",
    "pytest",
    "git",
]

DEFAULT_WRITE_COMMANDS = [
    "mkdir",
    "cp",
    "mv",
    "touch",
    "sed",
    "awk",
]


def default_chat_policy_payload() -> dict[str, Any]:
    all_commands = sorted(set(DEFAULT_READ_COMMANDS + DEFAULT_WRITE_COMMANDS))
    return {
        "_comment_1": "Editable chat execution policy. Keys starting with '_' are comments.",
        "_comment_2": "Student-friendly default: host execution is enabled; Docker sandbox is optional.",
        "sandbox_enabled": False,
        "sandbox_mode": "all",
        "sandbox_image": "python:3.11-slim",
        "sandbox_network": "bridge",
        "allow_host_exec": True,
        "enforce_command_whitelist": False,
        "confirm_high_risk": True,
        "require_write_approval": True,
        "default_conda_env": "bioinfo",
        "require_explicit_env_on_install": True,
        "require_env_create_approval": True,
        "allowed_read_commands": DEFAULT_READ_COMMANDS,
        "allowed_write_commands": DEFAULT_WRITE_COMMANDS,
        "allowed_commands": all_commands,
    }


def chat_policy_path(workspace_root: Path) -> Path:
    return workspace_root / CONFIG_DIR / CHAT_POLICY_FILE


def ensure_chat_policy_file(workspace_root: Path) -> Path:
    path = chat_policy_path(workspace_root)
    if not path.exists():
        path.write_text(json.dumps(default_chat_policy_payload(), indent=2), encoding="utf-8")
    return path


def load_chat_policy_file(workspace_root: Path) -> dict[str, Any]:
    path = ensure_chat_policy_file(workspace_root)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid chat policy JSON: {path} ({exc})") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"Invalid chat policy format: {path} must be a JSON object")
    return {str(k): v for k, v in raw.items() if not str(k).startswith("_")}


def validate_chat_policy(policy: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if policy.get("sandbox_mode", "all") != "all":
        errors.append("`sandbox_mode` must be `all`.")
    if policy.get("sandbox_network", "none") not in {"none", "bridge"}:
        errors.append("`sandbox_network` must be `none` or `bridge`.")

    for key in ["allowed_read_commands", "allowed_write_commands"]:
        val = policy.get(key)
        if val is None:
            continue
        if not isinstance(val, list) or any(not isinstance(x, str) or not x.strip() for x in val):
            errors.append(f"`{key}` must be a non-empty string list.")

    legacy = policy.get("allowed_commands")
    if legacy is not None:
        if not isinstance(legacy, list) or any(not isinstance(x, str) or not x.strip() for x in legacy):
            errors.append("`allowed_commands` must be a non-empty string list when provided.")

    if not isinstance(policy.get("sandbox_enabled", True), bool):
        errors.append("`sandbox_enabled` must be boolean.")
    if not isinstance(policy.get("allow_host_exec", False), bool):
        errors.append("`allow_host_exec` must be boolean.")
    if not isinstance(policy.get("enforce_command_whitelist", False), bool):
        errors.append("`enforce_command_whitelist` must be boolean.")
    if not isinstance(policy.get("confirm_high_risk", True), bool):
        errors.append("`confirm_high_risk` must be boolean.")
    if not isinstance(policy.get("require_write_approval", True), bool):
        errors.append("`require_write_approval` must be boolean.")
    if not isinstance(policy.get("default_conda_env", "bioinfo"), str):
        errors.append("`default_conda_env` must be string.")
    if not isinstance(policy.get("require_explicit_env_on_install", True), bool):
        errors.append("`require_explicit_env_on_install` must be boolean.")
    if not isinstance(policy.get("require_env_create_approval", True), bool):
        errors.append("`require_env_create_approval` must be boolean.")
    return errors


def open_policy_editor(workspace_root: Path) -> str:
    path = ensure_chat_policy_file(workspace_root)
    editor = os.getenv("EDITOR") or os.getenv("VISUAL")
    if editor:
        proc = subprocess.run([editor, str(path)])
        if proc.returncode != 0:
            raise RuntimeError(f"Editor exited with non-zero status: {proc.returncode}")
    return str(path)
