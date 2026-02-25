import argparse
import getpass
import sys
from pathlib import Path

from bioclaw_app.core.audit import append_audit
from bioclaw_app.core.chat_policy import ensure_chat_policy_file
from bioclaw_app.core.constants import CONFIG_DIR, DAILY_DIR, IDENTITY_FILE, LONG_TERM_FILE, PROJECTS_DIR, SOUL_FILE, USER_FILE
from bioclaw_app.core.executor import run_command
from bioclaw_app.core.memory import append_daily_memory
from bioclaw_app.core.policy import DEFAULT_DENIED_PATTERNS, validate_exec_command
from bioclaw_app.core.shell_guard import validate_command_workspace
from bioclaw_app.core.time_utils import now_iso
from bioclaw_app.core.workspace import ensure_dir, load_config, workspace_from_value, write_config
from bioclaw_app.pipelines.builtin import default_pipelines


def _default_soul_text() -> str:
    return (
        "# SOUL\n\n"
        "这是 BioClaw 的会话规则文件。AI 每次 chat 启动都会先读取它。\n\n"
        "## 当前默认规则\n\n"
        "1. 安装类命令必须先询问用户并得到确认。\n"
        "2. 默认复用环境 `bioinfo`；不要为每个项目新建环境。\n"
        "3. 仅在“版本冲突无法共存”或“需要严格可复现”时，才允许新建环境。\n"
        "4. 新建环境前必须先说明理由并二次确认。\n"
        "5. 所有操作限制在 workspace 内，不访问 workspace 外路径。\n"
        "6. 回答先给结论，再给步骤；命令执行需展示状态和结果。\n\n"
        "## 如何维护\n\n"
        "- 这里写长期有效的行为规则、偏好和禁令。\n"
        "- 如需长期记住新规则，请直接在此文件追加。\n"
    )


def _default_identity_text() -> str:
    return (
        "# IDENTITY\n\n"
        "你是 BioClaw：一个面向学生的终端 AI 助手。\n\n"
        "## 核心定位\n\n"
        "- 优先给出可执行步骤，不空谈。\n"
        "- 所有命令必须可审计、可回溯。\n"
        "- 默认先安全，再效率。\n"
    )


def _default_user_text() -> str:
    return (
        "# USER\n\n"
        "默认用户画像：\n\n"
        "- 用户以学生为主，编程基础可能较弱。\n"
        "- 需要清晰、简短、可复制执行的命令。\n"
        "- 安装/删除/批量改写等高影响操作需要先确认。\n"
    )


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    ensure_dir(root)
    cfg_path = root / CONFIG_DIR / "config.json"
    if cfg_path.exists() and not args.force:
        print(f"Workspace already initialized: {root}", file=sys.stderr)
        print("Use --force to overwrite config.", file=sys.stderr)
        return 1

    config = {
        "version": 1,
        "workspace_root": str(root),
        "resource_limits": {
            "timeout_sec": args.timeout_sec,
            "cpu_seconds": args.cpu_seconds,
            "memory_mb": args.memory_mb,
            "max_concurrency": args.max_concurrency,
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
            "denied_patterns": DEFAULT_DENIED_PATTERNS,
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
            "default_conda_env": "bioinfo",
            "require_explicit_env_on_install": True,
            "require_env_create_approval": True,
            "allowed_commands": [
                "bash",
                "sh",
                "ls",
                "pwd",
                "cat",
                "rg",
                "grep",
                "find",
                "head",
                "tail",
                "wc",
                "echo",
                "mkdir",
                "cp",
                "mv",
                "touch",
                "sed",
                "awk",
                "python3",
                "pytest",
                "git",
            ],
        },
        "pipelines": default_pipelines(),
    }
    write_config(root, config)
    ensure_dir(root / CONFIG_DIR / "audit")
    ensure_dir(root / CONFIG_DIR / "runs")
    ensure_dir(root / DAILY_DIR)
    ensure_dir(root / PROJECTS_DIR)
    lt = root / LONG_TERM_FILE
    if not lt.exists():
        lt.write_text(
            "# Long-term Memory\n\nStable preferences, constraints, and recurring decisions.\n",
            encoding="utf-8",
        )
    soul = root / SOUL_FILE
    if not soul.exists():
        soul.write_text(_default_soul_text(), encoding="utf-8")
    identity = root / IDENTITY_FILE
    if not identity.exists():
        identity.write_text(_default_identity_text(), encoding="utf-8")
    userf = root / USER_FILE
    if not userf.exists():
        userf.write_text(_default_user_text(), encoding="utf-8")
    ensure_chat_policy_file(root)
    append_daily_memory(root, "init", f"Initialized workspace at `{root}`")
    append_audit(
        root,
        {
            "ts": now_iso(),
            "user": getpass.getuser(),
            "action": "init",
            "status": "success",
            "exit_code": 0,
            "workspace_root": str(root),
        },
    )
    print(f"Initialized bioclaw workspace: {root}")
    return 0


def cmd_exec(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    validate_exec_command(args.command, cfg)
    validate_command_workspace(args.command, root)
    timeout = args.timeout_sec or cfg["resource_limits"]["timeout_sec"]
    cpu = args.cpu_seconds or cfg["resource_limits"]["cpu_seconds"]
    mem = args.memory_mb or cfg["resource_limits"]["memory_mb"]
    mem_limit = cfg.get("memory", {}).get("search_default_limit", 5)
    return run_command(
        workspace_root=root,
        command=args.command,
        timeout_sec=timeout,
        cpu_seconds=cpu,
        memory_mb=mem,
        project=args.project,
        action="exec",
        memory_limit=mem_limit,
    )


def register_init_exec_parsers(subparsers: argparse._SubParsersAction) -> None:
    initp = subparsers.add_parser("init", help="Initialize a bioclaw workspace")
    initp.add_argument("--workspace", default=".", help="Workspace root path")
    initp.add_argument("--force", action="store_true", help="Overwrite existing config")
    initp.add_argument("--timeout-sec", type=int, default=7200, help="Default command timeout")
    initp.add_argument("--cpu-seconds", type=int, default=3600, help="CPU time limit per command")
    initp.add_argument("--memory-mb", type=int, default=16384, help="Address space limit per command")
    initp.add_argument("--max-concurrency", type=int, default=1, help="Reserved for scheduler")
    initp.set_defaults(func=cmd_init)

    execp = subparsers.add_parser("exec", help="Execute a command in workspace")
    execp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    execp.add_argument("--project", help="Project name for memory retrieval")
    execp.add_argument("--timeout-sec", type=int, help="Timeout override")
    execp.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    execp.add_argument("--memory-mb", type=int, help="Memory limit override")
    execp.add_argument("command", help="Shell command to execute")
    execp.set_defaults(func=cmd_exec)
