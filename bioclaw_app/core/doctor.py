import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .chat_policy import default_chat_policy_payload
from .constants import CONFIG_DIR, CONFIG_FILE, DAILY_DIR, IDENTITY_FILE, LONG_TERM_FILE, PROJECTS_DIR, SOUL_FILE, USER_FILE
from bioclaw_app.pipelines.builtin import default_pipelines
from .sandbox_exec import docker_diagnostics
from .user_config import DEFAULT_USER_CONFIG, UserConfigError, load_user_config, save_user_config, validate_user_config
from .workspace import ensure_dir


@dataclass
class DoctorCheck:
    name: str
    status: str  # PASS | WARN | FAIL
    detail: str


def _format_gb(value_bytes: int) -> str:
    return f"{value_bytes / (1024 ** 3):.2f} GB"


def _check_exists_and_writable(path: Path, name: str) -> DoctorCheck:
    if not path.exists():
        return DoctorCheck(name=name, status="WARN", detail=f"Missing path: {path}")
    if not os.access(path, os.W_OK):
        return DoctorCheck(name=name, status="FAIL", detail=f"Not writable: {path}")
    return DoctorCheck(name=name, status="PASS", detail=f"Writable: {path}")


def _extract_pipeline_tools(config: dict[str, Any]) -> list[str]:
    tools: list[str] = ["bash", "python3"]
    pipelines = config.get("pipelines", {})
    for _, template in pipelines.items():
        raw = str(template).strip()
        if not raw:
            continue
        first = raw.split()[0]
        first = re.sub(r"[{}]", "", first)
        if first and first not in tools:
            tools.append(first)
    return tools


def default_workspace_config(workspace_root: Path) -> dict[str, Any]:
    return {
        "version": 1,
        "workspace_root": str(workspace_root.resolve()),
        "resource_limits": {
            "timeout_sec": 7200,
            "cpu_seconds": 3600,
            "memory_mb": 16384,
            "max_concurrency": 1,
        },
        "memory": {
            "auto_daily_append": True,
            "search_default_limit": 5,
            "startup_daily_days": 2,
            "startup_max_chars_per_file": 1400,
            "startup_include_project": True,
            "startup_include_project_index": True,
            "search_daily_days": 2,
            "search_archive_enabled": True,
            "search_archive_limit": 3,
        },
        "heartbeat": {
            "enabled": False,
            "interval_sec": 1800,
            "min_free_gb": 10,
            "max_queue_warn": 20,
            "warn_on_failed_jobs": True,
        },
        "execution_policy": {
            "enforce_safe_exec": True,
            "denied_patterns": [
                r"(^|\\s)rm\\s+-rf(\\s|$)",
                r"(^|\\s)mkfs(\\s|$)",
                r"(^|\\s)dd\\s+if=",
                r"(^|\\s)sudo(\\s|$)",
                r"(^|\\s)shutdown(\\s|$)",
                r"(^|\\s)reboot(\\s|$)",
            ],
        },
        "chat": {
            "allow_terminal": True,
            "enforce_workspace_boundary": True,
            "auto_daily_memory": True,
            "auto_longterm_memory": True,
            "sandbox_enabled": False,
            "sandbox_mode": "all",
            "sandbox_image": "python:3.11-slim",
            "sandbox_network": "bridge",
            "allow_host_exec": True,
            "confirm_high_risk": True,
        },
        "pipelines": default_pipelines(),
    }


def _default_soul_text() -> str:
    return (
        "# SOUL\n\n"
        "这是 BioClaw 的会话规则文件。AI 每次 chat 启动都会先读取它。\n\n"
        "## 当前默认规则\n\n"
        "1. 安装类命令必须先询问用户并得到确认。\n"
        "2. 优先使用默认环境 `bioinfo`，不要随意新建环境。\n"
        "3. 如果必须新建环境，先说明原因并二次确认。\n"
        "4. 所有操作限制在 workspace 内，不访问 workspace 外路径。\n"
        "5. 回答先给结论，再给步骤；命令执行需展示状态和结果。\n"
    )


def _default_identity_text() -> str:
    return (
        "# IDENTITY\n\n"
        "你是 BioClaw：一个面向学生的终端 AI 助手。\n"
    )


def _default_user_text() -> str:
    return (
        "# USER\n\n"
        "默认用户画像：学生为主，需要清晰可执行命令。\n"
    )


def load_workspace_config_safe(workspace_root: Path) -> tuple[dict[str, Any] | None, str | None]:
    cfg_path = workspace_root / CONFIG_DIR / CONFIG_FILE
    if not cfg_path.exists():
        return None, f"Missing config: {cfg_path}"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON in config: {cfg_path} ({exc})"
    if not isinstance(cfg, dict):
        return None, f"Invalid config format: {cfg_path} must be JSON object"
    return cfg, None


def run_workspace_doctor(workspace_root: Path, config: dict[str, Any], min_free_gb: int = 10) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    cfg_path = workspace_root / CONFIG_DIR / CONFIG_FILE
    checks.append(
        DoctorCheck(
            name="workspace_config",
            status="PASS" if cfg_path.exists() else "FAIL",
            detail=f"Config file: {cfg_path}",
        )
    )

    cfg_root = str(config.get("workspace_root", "")).strip()
    if cfg_root and Path(cfg_root).resolve() == workspace_root.resolve():
        checks.append(DoctorCheck(name="workspace_root_match", status="PASS", detail=f"workspace_root={cfg_root}"))
    else:
        checks.append(
            DoctorCheck(
                name="workspace_root_match",
                status="FAIL",
                detail=f"config workspace_root={cfg_root or '(missing)'} actual={workspace_root}",
            )
        )

    checks.append(_check_exists_and_writable(workspace_root, "workspace_root"))
    checks.append(_check_exists_and_writable(workspace_root / CONFIG_DIR, "bioclaw_config_dir"))
    checks.append(_check_exists_and_writable(workspace_root / DAILY_DIR, "memory_daily_dir"))
    checks.append(_check_exists_and_writable(workspace_root / PROJECTS_DIR, "memory_project_dir"))

    lt = workspace_root / LONG_TERM_FILE
    if lt.exists():
        checks.append(DoctorCheck(name="long_term_memory", status="PASS", detail=f"Exists: {lt}"))
    else:
        checks.append(DoctorCheck(name="long_term_memory", status="WARN", detail=f"Missing file: {lt}"))
    soul = workspace_root / SOUL_FILE
    if soul.exists():
        checks.append(DoctorCheck(name="soul_rules", status="PASS", detail=f"Exists: {soul}"))
    else:
        checks.append(DoctorCheck(name="soul_rules", status="WARN", detail=f"Missing file: {soul}"))
    identity = workspace_root / IDENTITY_FILE
    if identity.exists():
        checks.append(DoctorCheck(name="identity_rules", status="PASS", detail=f"Exists: {identity}"))
    else:
        checks.append(DoctorCheck(name="identity_rules", status="WARN", detail=f"Missing file: {identity}"))
    userf = workspace_root / USER_FILE
    if userf.exists():
        checks.append(DoctorCheck(name="user_profile", status="PASS", detail=f"Exists: {userf}"))
    else:
        checks.append(DoctorCheck(name="user_profile", status="WARN", detail=f"Missing file: {userf}"))

    chat_policy_path = workspace_root / CONFIG_DIR / "chat_policy.json"
    if not chat_policy_path.exists():
        checks.append(DoctorCheck(name="chat_policy", status="WARN", detail=f"Missing file: {chat_policy_path}"))
    else:
        try:
            raw = json.loads(chat_policy_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                checks.append(DoctorCheck(name="chat_policy", status="PASS", detail=f"Valid JSON: {chat_policy_path}"))
            else:
                checks.append(
                    DoctorCheck(name="chat_policy", status="FAIL", detail=f"Invalid format (not object): {chat_policy_path}")
                )
        except json.JSONDecodeError as exc:
            checks.append(
                DoctorCheck(name="chat_policy", status="FAIL", detail=f"Invalid JSON: {chat_policy_path} ({exc})")
            )

    usage = shutil.disk_usage(workspace_root)
    min_free = min_free_gb * (1024 ** 3)
    if usage.free < min_free:
        checks.append(
            DoctorCheck(
                name="disk_free",
                status="WARN",
                detail=f"Low free space: {_format_gb(usage.free)} (threshold: {min_free_gb} GB)",
            )
        )
    else:
        checks.append(DoctorCheck(name="disk_free", status="PASS", detail=f"Free space: {_format_gb(usage.free)}"))

    pyver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info < (3, 10):
        checks.append(DoctorCheck(name="python_version", status="FAIL", detail=f"Python {pyver} < 3.10"))
    else:
        checks.append(DoctorCheck(name="python_version", status="PASS", detail=f"Python {pyver}"))

    tools = _extract_pipeline_tools(config)
    for tool in tools:
        found = shutil.which(tool)
        if found:
            checks.append(DoctorCheck(name=f"tool:{tool}", status="PASS", detail=f"Found at {found}"))
        else:
            checks.append(DoctorCheck(name=f"tool:{tool}", status="WARN", detail="Not found in PATH"))

    limits = config.get("resource_limits", {})
    timeout_sec = int(limits.get("timeout_sec", 0) or 0)
    max_concurrency = int(limits.get("max_concurrency", 0) or 0)
    if timeout_sec <= 0:
        checks.append(DoctorCheck(name="resource_timeout", status="WARN", detail="timeout_sec is not set"))
    else:
        checks.append(DoctorCheck(name="resource_timeout", status="PASS", detail=f"timeout_sec={timeout_sec}"))

    if max_concurrency <= 0:
        checks.append(
            DoctorCheck(
                name="resource_concurrency",
                status="WARN",
                detail=f"max_concurrency={max_concurrency}; jobs may remain queued",
            )
        )
    else:
        checks.append(
            DoctorCheck(name="resource_concurrency", status="PASS", detail=f"max_concurrency={max_concurrency}")
        )

    chat_cfg = config.get("chat", {})
    if isinstance(chat_cfg, dict):
        sandbox_enabled = bool(chat_cfg.get("sandbox_enabled", False))
        sandbox_network = str(chat_cfg.get("sandbox_network", "bridge"))
        sandbox_image = str(chat_cfg.get("sandbox_image", ""))
        if sandbox_enabled and sandbox_network == "none":
            checks.append(
                DoctorCheck(
                    name="chat_sandbox_network",
                    status="WARN",
                    detail="sandbox_network=none; sandbox commands cannot access internet/API.",
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    name="chat_sandbox_network",
                    status="PASS",
                    detail=f"sandbox_network={sandbox_network}",
                )
            )
        if sandbox_enabled and sandbox_image.endswith("-slim"):
            checks.append(
                DoctorCheck(
                    name="chat_sandbox_image",
                    status="WARN",
                    detail=f"sandbox_image={sandbox_image} may lack common CLI tools; consider a custom image.",
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    name="chat_sandbox_image",
                    status="PASS",
                    detail=f"sandbox_image={sandbox_image or '(unset)'}",
                )
            )

    hb_cfg = config.get("heartbeat", {})
    if not isinstance(hb_cfg, dict):
        checks.append(
            DoctorCheck(name="heartbeat_config", status="WARN", detail="heartbeat config missing or invalid object")
        )
    else:
        enabled = bool(hb_cfg.get("enabled", False))
        interval = int(hb_cfg.get("interval_sec", 0) or 0)
        if interval <= 0:
            checks.append(
                DoctorCheck(name="heartbeat_config", status="WARN", detail=f"invalid interval_sec={interval}")
            )
        else:
            checks.append(
                DoctorCheck(
                    name="heartbeat_config",
                    status="PASS",
                    detail=f"enabled={enabled} interval_sec={interval}",
                )
            )

    return checks


def _infer_provider_from_model(model: str | None) -> str:
    if not model:
        return "openai"
    m = str(model).strip().lower()
    if m.startswith("gpt-") or m.startswith("o1") or m.startswith("o3") or m.startswith("o4"):
        return "openai"
    if m.startswith("gemini"):
        return "gemini"
    if m.startswith("claude"):
        return "claude"
    if m.startswith("deepseek"):
        return "deepseek"
    if m.startswith("minimax"):
        return "minimax"
    if m.startswith("glm") or m.startswith("chatglm"):
        return "zhipu"
    if m.startswith("moonshot") or m.startswith("kimi"):
        return "kimi"
    return "openai"


def _expected_protocol_for_provider(provider: str) -> str:
    if provider in {"claude", "minimax"}:
        return "anthropic"
    return "openai"


def _protocol_hint_from_api_base(api_base: str | None) -> str:
    base = str(api_base or "").strip().lower()
    if not base:
        return "unknown"
    if "openai" in base:
        return "openai"
    if "anthropic" in base:
        return "anthropic"
    return "unknown"


def _check_llm_protocol_match(cfg: dict[str, Any]) -> DoctorCheck:
    model = str(cfg.get("model") or "").strip()
    api_base = str(cfg.get("api_base") or "").strip()
    if not model or not api_base:
        return DoctorCheck(
            name="llm_protocol_match",
            status="WARN",
            detail="model/api_base not fully configured; cannot verify provider protocol match",
        )
    provider = _infer_provider_from_model(model)
    expected = _expected_protocol_for_provider(provider)
    hinted = _protocol_hint_from_api_base(api_base)
    if hinted != "unknown" and hinted != expected:
        return DoctorCheck(
            name="llm_protocol_match",
            status="WARN",
            detail=(
                f"provider={provider} expects {expected} style, but api_base looks like {hinted}: {api_base}. "
                "Consider updating `bioclaw config` provider/model/api_base."
            ),
        )
    return DoctorCheck(
        name="llm_protocol_match",
        status="PASS",
        detail=f"provider={provider} api_base={api_base} protocol_hint={hinted}",
    )


def run_global_doctor() -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    try:
        cfg = load_user_config()
        errors = validate_user_config(cfg)
        if errors:
            checks.append(DoctorCheck(name="user_config", status="WARN", detail="; ".join(errors)))
        else:
            checks.append(DoctorCheck(name="user_config", status="PASS", detail="Global config is valid"))
        checks.append(_check_llm_protocol_match(cfg))
    except UserConfigError as exc:
        checks.append(DoctorCheck(name="user_config", status="FAIL", detail=str(exc)))

    diag = docker_diagnostics()
    version = diag.get("docker_version", {})
    if version.get("ok"):
        checks.append(DoctorCheck(name="docker", status="PASS", detail=f"Version={version.get('stdout', '')}"))
    else:
        checks.append(
            DoctorCheck(
                name="docker",
                status="WARN",
                detail=f"Unavailable: rc={version.get('returncode')} err={version.get('stderr', '')}",
            )
        )
    return checks


def repair_global_config() -> list[str]:
    actions: list[str] = []
    try:
        cfg = load_user_config()
    except UserConfigError:
        cfg = dict(DEFAULT_USER_CONFIG)
        save_user_config(cfg)
        actions.append("reset_invalid_user_config")
        return actions

    errors = validate_user_config(cfg)
    if errors:
        ws = cfg.get("default_workspace")
        if isinstance(ws, str) and ws.strip():
            cfg["default_workspace"] = None
            actions.append("clear_invalid_default_workspace")
        save_user_config(cfg)
    return actions


def repair_workspace(workspace_root: Path, config: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    actions: list[str] = []
    ensure_dir(workspace_root)
    ensure_dir(workspace_root / CONFIG_DIR)
    ensure_dir(workspace_root / CONFIG_DIR / "audit")
    ensure_dir(workspace_root / CONFIG_DIR / "runs")
    ensure_dir(workspace_root / DAILY_DIR)
    ensure_dir(workspace_root / PROJECTS_DIR)

    lt = workspace_root / LONG_TERM_FILE
    if not lt.exists():
        lt.write_text(
            "# Long-term Memory\n\nStable preferences, constraints, and recurring decisions.\n",
            encoding="utf-8",
        )
        actions.append("create_long_term_memory")
    soul = workspace_root / SOUL_FILE
    if not soul.exists():
        soul.write_text(_default_soul_text(), encoding="utf-8")
        actions.append("create_soul_rules")
    identity = workspace_root / IDENTITY_FILE
    if not identity.exists():
        identity.write_text(_default_identity_text(), encoding="utf-8")
        actions.append("create_identity_rules")
    userf = workspace_root / USER_FILE
    if not userf.exists():
        userf.write_text(_default_user_text(), encoding="utf-8")
        actions.append("create_user_profile")

    cfg_path = workspace_root / CONFIG_DIR / CONFIG_FILE
    cfg = config if config is not None else default_workspace_config(workspace_root)
    changed = False
    if config is None:
        changed = True
        actions.append("create_workspace_config")

    expected_root = str(workspace_root.resolve())
    if str(cfg.get("workspace_root", "")) != expected_root:
        cfg["workspace_root"] = expected_root
        changed = True
        actions.append("fix_workspace_root")

    if "resource_limits" not in cfg or not isinstance(cfg.get("resource_limits"), dict):
        cfg["resource_limits"] = default_workspace_config(workspace_root)["resource_limits"]
        changed = True
        actions.append("repair_resource_limits")

    if "pipelines" not in cfg or not isinstance(cfg.get("pipelines"), dict):
        cfg["pipelines"] = default_pipelines()
        changed = True
        actions.append("repair_pipelines")

    if "memory" not in cfg or not isinstance(cfg.get("memory"), dict):
        cfg["memory"] = default_workspace_config(workspace_root)["memory"]
        changed = True
        actions.append("repair_memory_config")

    if "heartbeat" not in cfg or not isinstance(cfg.get("heartbeat"), dict):
        cfg["heartbeat"] = default_workspace_config(workspace_root)["heartbeat"]
        changed = True
        actions.append("repair_heartbeat_config")

    if changed:
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    chat_policy_path = workspace_root / CONFIG_DIR / "chat_policy.json"
    reset_policy = False
    if chat_policy_path.exists():
        try:
            raw = json.loads(chat_policy_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                reset_policy = True
        except json.JSONDecodeError:
            reset_policy = True
    else:
        reset_policy = True

    if reset_policy:
        chat_policy_path.write_text(json.dumps(default_chat_policy_payload(), indent=2), encoding="utf-8")
        actions.append("reset_chat_policy")

    return cfg, actions


def run_doctor(workspace_root: Path, config: dict[str, Any], min_free_gb: int = 10) -> list[DoctorCheck]:
    return run_workspace_doctor(workspace_root, config, min_free_gb=min_free_gb)
