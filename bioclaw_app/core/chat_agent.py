import argparse
import getpass
import json
import os
import re
import shutil
import shlex
import sys
import threading
import time
import textwrap
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

try:
    from prompt_toolkit import prompt as pt_prompt
    from prompt_toolkit.formatted_text import ANSI
    from prompt_toolkit.history import InMemoryHistory
except Exception:  # pragma: no cover - optional dependency fallback
    pt_prompt = None
    ANSI = None
    InMemoryHistory = None

from .audit import append_audit
from .chat_policy import load_chat_policy_file, validate_chat_policy
from .constants import CHAT_POLICY_FILE, CONFIG_DIR, IDENTITY_FILE, SOUL_FILE, USER_FILE
from .executor import run_command_capture
from .heartbeat import run_heartbeat_if_due
from .report import build_pipeline_report, write_pipeline_report
from .report import append_chat_turn_report, cleanup_legacy_daily_report_aliases, daily_report_path
from .memory import (
    append_daily_memory,
    collect_memory_sources,
    daily_memory_file,
    long_term_file,
    project_memory_file,
    register_project_memory,
    read_text_if_exists,
    search_memory,
)
from .policy import validate_exec_command
from .sandbox_exec import SandboxUnavailableError, docker_diagnostics, run_command_in_docker
from .shell_guard import (
    CommandRiskError,
    WorkspaceCommandError,
    assess_command_risk,
    build_risk_preview,
    command_head,
    validate_command_workspace,
)
from .time_utils import now_iso
from .workspace import ensure_dir, load_config, resolve_inside, resolve_output_inside, workspace_from_value
from .user_config import load_user_config


def _truncate_text(text: str, limit: int = 12000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... (truncated)"


def _color_enabled() -> bool:
    return sys.stdout.isatty() and os.getenv("NO_COLOR") is None and os.getenv("TERM", "") != "dumb"


def _colorize(text: str, code: str) -> str:
    if not _color_enabled():
        return text
    return f"\033[{code}m{text}\033[0m"


def _assistant_prefix() -> str:
    return _colorize("assistant>", "36")


def _user_prefix() -> str:
    return _colorize("you>", "32")


def _print_assistant(message: str) -> None:
    print(f"{_assistant_prefix()} {message}")


def _print_user(message: str) -> None:
    print(f"{_user_prefix()} {message}")


def _print_chat_banner(root: Path, model: str, chat_cfg: dict[str, Any], runtime_text: str | None = None) -> None:
    width = 88
    inner = width - 4
    top = "+" + ("-" * (width - 2)) + "+"

    def _line(text: str = "") -> str:
        return f"| {text[:inner].ljust(inner)} |"

    def _wrap_line(prefix: str, value: str) -> list[str]:
        wrapped = textwrap.wrap(value, width=max(20, inner - len(prefix))) or [""]
        out: list[str] = []
        for i, part in enumerate(wrapped):
            out.append(_line((prefix if i == 0 else (" " * len(prefix))) + part))
        return out

    mode_text = (
        f"sandbox(on) mode={chat_cfg['sandbox_mode']} image={chat_cfg['sandbox_image']} "
        f"network={chat_cfg['sandbox_network']}"
        if chat_cfg["sandbox_enabled"]
        else f"host(on) sandbox(off) network={chat_cfg['sandbox_network']}"
    )
    tier_text = (
        f"read={len(chat_cfg['allowed_read_commands'])} "
        f"write={len(chat_cfg['allowed_write_commands'])} "
        f"write_approval={chat_cfg['require_write_approval']} "
        f"whitelist={chat_cfg['enforce_command_whitelist']}"
    )

    title = _colorize("BioClaw Chat", "1;36")
    print(top)
    print(_line(title))
    print(_line())
    for row in _wrap_line("workspace  : ", str(root)):
        print(row)
    for row in _wrap_line("model      : ", model):
        print(row)
    for row in _wrap_line("execution  : ", mode_text):
        print(row)
    if runtime_text:
        for row in _wrap_line("runtime    : ", runtime_text):
            print(row)
    for row in _wrap_line("permissions: ", tier_text):
        print(row)
    for row in _wrap_line("policy     : ", str(chat_cfg["policy_file"])):
        print(row)
    print(_line("commands   : /help  /exit"))
    print(top)


def _runtime_mode_text(chat_cfg: dict[str, Any]) -> str:
    if not bool(chat_cfg.get("sandbox_enabled")):
        return "Host guarded active (sandbox disabled by policy)."

    diag = docker_diagnostics()
    version_ok = bool(diag.get("docker_version", {}).get("ok"))
    info_ok = bool(diag.get("docker_info", {}).get("ok"))
    docker_ok = version_ok and info_ok

    if docker_ok:
        return "Docker sandbox active."
    if bool(chat_cfg.get("allow_host_exec")):
        return "Docker unavailable now; terminal commands will fallback to host guarded mode."
    return "Docker unavailable now; host fallback disabled, terminal commands may fail until Docker is available."


def _print_conda_scope_hint(workspace_root: Path, default_env: str) -> None:
    conda_bin = workspace_root / "software" / "miniconda3" / "bin" / "conda"
    activate_bin = workspace_root / "software" / "miniconda3" / "bin" / "activate"
    if default_env == "base":
        target_env = workspace_root / "software" / "miniconda3"
    else:
        target_env = workspace_root / "software" / "miniconda3" / "envs" / default_env

    if not conda_bin.exists():
        _print_assistant(
            "workspace miniconda 未检测到：terminal 里直接 `conda activate <name>` 可能落到系统 conda。"
        )
        return

    shell_conda = shutil.which("conda") or "(not found in PATH)"
    _print_assistant(f"workspace conda: {conda_bin}")
    _print_assistant(f"current shell conda: {shell_conda}")
    if shell_conda != str(conda_bin):
        _print_assistant("提示：当前 shell 默认 conda 不是 workspace conda，建议不要只写环境名激活。")
    _print_assistant(f'建议激活命令: source "{activate_bin}" "{target_env}"')


def _print_chat_welcome_hint(root: Path) -> None:
    lines = [
        f"你好，我已就绪。当前工作区是 `{root}`。",
        "你可以直接说目标，我会在工作区内执行并实时汇报过程。",
        "例如：",
        "  - 在 software 目录安装 fastqc，并告诉我安装结果",
        "  - 扫描当前项目代码，列出待修复的问题",
        "  - 创建一个 analysis 目录，并生成 README.md",
    ]
    _print_assistant("\n".join(lines))


class OpenAIChatClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        api_base: str = "https://api.openai.com/v1",
        timeout_sec: int = 120,
        temperature: float = 0.2,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.timeout_sec = timeout_sec
        self.temperature = temperature

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": self.temperature,
        }
        url = f"{self.api_base}/chat/completions"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"LLM API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM API request failed: {exc}") from exc

        data = json.loads(body)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("LLM API returned no choices.")
        message = choices[0].get("message") or {}
        message.setdefault("role", "assistant")
        message.setdefault("content", "")
        message.setdefault("tool_calls", [])
        return message


PROVIDER_PROTOCOLS: dict[str, dict[str, Any]] = {
    "openai": {"protocol": "openai", "auth": "bearer"},
    "deepseek": {"protocol": "openai", "auth": "bearer"},
    "gemini": {"protocol": "openai", "auth": "bearer"},
    "kimi": {"protocol": "openai", "auth": "bearer"},
    "zhipu": {"protocol": "openai", "auth": "bearer"},
    "claude": {
        "protocol": "anthropic",
        "auth": "x-api-key",
        "version_header": ("anthropic-version", "2023-06-01"),
    },
    "minimax": {
        "protocol": "anthropic",
        "auth": "bearer",
    },
}

PROVIDER_ALIASES: dict[str, str] = {
    "anthropic": "claude",
    "moonshot": "kimi",
    "google": "gemini",
    "chatglm": "zhipu",
    "bigmodel": "zhipu",
}


def _infer_provider_from_model(model: str) -> str:
    m = model.strip().lower()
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


def _resolve_provider_profile(model: str, api_base: str) -> dict[str, Any]:
    provider = _infer_provider_from_model(model)
    normalized = PROVIDER_ALIASES.get(provider, provider)
    profile = dict(PROVIDER_PROTOCOLS.get(normalized, {"protocol": "openai", "auth": "bearer"}))
    base_lc = api_base.strip().lower()
    if "openai" in base_lc:
        profile["protocol"] = "openai"
        profile["auth"] = "bearer"
    elif "anthropic" in base_lc and "openai" not in base_lc:
        profile["protocol"] = "anthropic"
    return profile


def _load_json_object(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _openai_messages_to_anthropic(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    system_parts: list[str] = []
    out: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role") or "")
        if role == "system":
            content = str(message.get("content") or "").strip()
            if content:
                system_parts.append(content)
            continue
        if role == "user":
            out.append(
                {
                    "role": "user",
                    "content": [{"type": "text", "text": str(message.get("content") or "")}],
                }
            )
            continue
        if role == "assistant":
            blocks: list[dict[str, Any]] = []
            content = str(message.get("content") or "")
            if content:
                blocks.append({"type": "text", "text": content})
            for idx, call in enumerate(message.get("tool_calls") or []):
                fn = call.get("function") or {}
                name = str(fn.get("name") or "")
                args_raw = str(fn.get("arguments") or "{}")
                args_obj = _load_json_object(args_raw)
                call_id = str(call.get("id") or f"toolu_{idx + 1}")
                blocks.append({"type": "tool_use", "id": call_id, "name": name, "input": args_obj})
            if blocks:
                out.append({"role": "assistant", "content": blocks})
            continue
        if role == "tool":
            call_id = str(message.get("tool_call_id") or "")
            out.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": call_id,
                            "content": str(message.get("content") or ""),
                        }
                    ],
                }
            )
    return ("\n\n".join(system_parts), out)


def _openai_tools_to_anthropic(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for tool in tools:
        fn = tool.get("function") or {}
        name = str(fn.get("name") or "")
        if not name:
            continue
        out.append(
            {
                "name": name,
                "description": str(fn.get("description") or ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return out


def _anthropic_messages_url(api_base: str) -> str:
    base = api_base.rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/messages"
    return f"{base}/v1/messages"


class AnthropicChatClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        api_base: str = "https://api.anthropic.com/v1",
        timeout_sec: int = 120,
        temperature: float = 0.2,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.timeout_sec = timeout_sec
        self.temperature = temperature
        self.auth_mode = "x-api-key"
        self.version_header: tuple[str, str] | None = ("anthropic-version", "2023-06-01")

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        system_text, anthropic_messages = _openai_messages_to_anthropic(messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": anthropic_messages,
            "max_tokens": 4096,
            "temperature": self.temperature,
            "tools": _openai_tools_to_anthropic(tools),
        }
        if system_text:
            payload["system"] = system_text
        url = _anthropic_messages_url(self.api_base)
        headers = {
            "Content-Type": "application/json",
        }
        if self.auth_mode == "bearer":
            headers["Authorization"] = f"Bearer {self.api_key}"
        else:
            headers["x-api-key"] = self.api_key
        if self.version_header:
            headers[self.version_header[0]] = self.version_header[1]

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"LLM API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM API request failed: {exc}") from exc

        data = json.loads(body)
        blocks = data.get("content") or []
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for idx, block in enumerate(blocks):
            block_type = str(block.get("type") or "")
            if block_type == "text":
                text = str(block.get("text") or "")
                if text:
                    text_parts.append(text)
                continue
            if block_type == "tool_use":
                call_id = str(block.get("id") or f"toolu_{idx + 1}")
                fn_name = str(block.get("name") or "")
                fn_input = block.get("input")
                if not isinstance(fn_input, dict):
                    fn_input = {}
                tool_calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": fn_name,
                            "arguments": json.dumps(fn_input, ensure_ascii=False),
                        },
                    }
                )
        return {
            "role": "assistant",
            "content": "\n".join(text_parts).strip(),
            "tool_calls": tool_calls,
        }


def _tail_excerpt(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[-max_chars:]


def _memory_snapshot(workspace_root: Path, project: str | None, config: dict[str, Any]) -> str:
    lines: list[str] = []
    mem_cfg = config.get("memory", {}) if isinstance(config, dict) else {}
    startup_daily_days = int(mem_cfg.get("startup_daily_days", 2) or 2)
    startup_max_chars = int(mem_cfg.get("startup_max_chars_per_file", 1400) or 1400)
    include_project_index = bool(mem_cfg.get("startup_include_project_index", True))
    include_project = bool(mem_cfg.get("startup_include_project", True))
    selected_project = project if include_project else None

    sources = collect_memory_sources(
        workspace_root,
        selected_project,
        daily_days=startup_daily_days,
        include_project_index=include_project_index,
    )
    for scope, path in sources:
        text = read_text_if_exists(path)
        if not text:
            continue
        lines.append(f"[{scope}] {path}")
        lines.append(_truncate_text(_tail_excerpt(text.strip(), startup_max_chars), limit=startup_max_chars))
        lines.append("")

    if not lines:
        return "No memory files found yet."
    return "\n".join(lines)


def _ensure_soul_file(workspace_root: Path) -> Path:
    path = workspace_root / SOUL_FILE
    if not path.exists():
        path.write_text(
            "# SOUL\n\n"
            "这是 BioClaw 的会话规则文件。AI 每次 chat 启动都会先读取它。\n\n"
            "1. 安装类命令必须先询问用户并得到确认。\n"
            "2. 默认复用环境 `bioinfo`；不要为每个项目新建环境。\n"
            "3. 仅在“版本冲突无法共存”或“需要严格可复现”时，才允许新建环境。\n"
            "4. 新建环境前必须先说明理由并二次确认。\n"
            "5. 所有操作限制在 workspace 内，不访问 workspace 外路径。\n",
            encoding="utf-8",
        )
    return path


def _load_soul_text(workspace_root: Path, max_chars: int = 4000) -> str:
    path = _ensure_soul_file(workspace_root)
    text = read_text_if_exists(path).strip()
    if not text:
        return ""
    return _truncate_text(text, limit=max_chars)


def _default_identity_text() -> str:
    return (
        "# IDENTITY\n\n"
        "你是 BioClaw：面向学生的终端 AI 助手，强调安全边界与可执行结果。\n"
    )


def _default_user_text() -> str:
    return (
        "# USER\n\n"
        "默认用户群体是学生，回答需清晰简洁，命令可直接复制执行。\n"
    )


def _ensure_profile_file(workspace_root: Path, filename: str, default_text: str) -> Path:
    path = workspace_root / filename
    if not path.exists():
        path.write_text(default_text, encoding="utf-8")
    return path


def _load_profile_text(workspace_root: Path, filename: str, default_text: str, max_chars: int = 3000) -> str:
    path = _ensure_profile_file(workspace_root, filename, default_text)
    text = read_text_if_exists(path).strip()
    if not text:
        return ""
    return _truncate_text(text, limit=max_chars)


def _should_propose_soul_update(user_text: str) -> bool:
    text = (user_text or "").strip().lower()
    if not text:
        return False
    markers = [
        "以后",
        "总是",
        "不要",
        "规则",
        "记住这个规则",
        "默认",
        "from now on",
        "always",
        "never",
        "rule",
        "policy",
    ]
    return any(m in text for m in markers)


def _append_soul_rule(workspace_root: Path, rule_text: str) -> None:
    path = _ensure_soul_file(workspace_root)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"- {rule_text.strip()}\n")


def _prompt_soul_update(user_text: str, interactive: bool, input_reader: Callable[[str], str]) -> bool:
    if not interactive:
        return False
    _print_assistant("检测到你提出了可能长期有效的规则。")
    _print_assistant(f"建议写入 SOUL.md：{user_text.strip()}")
    answer = input_reader("是否写入 SOUL.md 作为长期规则？[y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _append_memory_entry(workspace_root: Path, scope: str, text: str, project: str | None) -> str:
    if scope == "longterm":
        path = long_term_file(workspace_root)
    elif scope == "daily":
        path = daily_memory_file(workspace_root)
    elif scope == "project":
        if not project:
            raise RuntimeError("`project` scope requires a project name.")
        register_project_memory(workspace_root, project)
        path = project_memory_file(workspace_root, project)
    else:
        raise RuntimeError(f"Unsupported memory scope: {scope}")

    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## {now_iso()}\n{text.strip()}\n")

    append_audit(
        workspace_root,
        {
            "ts": now_iso(),
            "user": getpass.getuser(),
            "action": "chat:memory_write",
            "status": "success",
            "exit_code": 0,
            "scope": scope,
            "path": str(path),
        },
    )
    return str(path)


def _tool_schemas() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "run_terminal",
                "description": "Run a shell command inside workspace. Must not access paths outside workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string"},
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a UTF-8 text file inside workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "max_chars": {"type": "integer", "default": 12000},
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Write or append UTF-8 text to a file inside workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "mode": {"type": "string", "enum": ["overwrite", "append"], "default": "overwrite"},
                    },
                    "required": ["path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List files/directories under a workspace path.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "default": "."},
                        "max_entries": {"type": "integer", "default": 200},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_files",
                "description": "Search plain-text files under workspace for a keyword.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "path": {"type": "string", "default": "."},
                        "max_hits": {"type": "integer", "default": 20},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "memory_search",
                "description": "Search memory markdown files (longterm/daily/project).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "default": 5},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "memory_write",
                "description": "Write important memory into markdown memory files.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "scope": {"type": "string", "enum": ["longterm", "daily", "project"]},
                        "text": {"type": "string"},
                    },
                    "required": ["scope", "text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "generate_report",
                "description": "Generate/update workspace report under reports/今日工作报告_YYYY-MM-DD.md.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "limit": {"type": "integer", "default": 50},
                    },
                },
            },
        },
    ]


def _safe_json_loads(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid tool arguments JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise RuntimeError("Tool arguments must be a JSON object.")
    return value


def _to_rel(path: Path, workspace_root: Path) -> str:
    try:
        return str(path.relative_to(workspace_root))
    except ValueError:
        return str(path)


def _build_input_reader() -> Callable[[str], str]:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return input
    if pt_prompt is None or InMemoryHistory is None:
        return input
    history = InMemoryHistory()

    def _reader(prompt_text: str) -> str:
        if ANSI is not None and _color_enabled():
            return str(pt_prompt(ANSI(prompt_text), history=history))
        return str(pt_prompt(prompt_text, history=history))

    return _reader


def _maybe_prompt_session_project(
    project: str | None,
    interactive: bool,
    input_reader: Callable[[str], str],
) -> str | None:
    if project and project.strip():
        return project.strip()
    if not interactive:
        return None
    _print_assistant(
        "可选：设置本次会话 project 名称（用于自动沉淀 `memory/projects/<project>.md` 与报告标记）。"
    )
    raw = input_reader("Project name (Enter=skip): ").strip()
    if not raw:
        _print_assistant("本会话不绑定 project（仅写 daily/longterm memory）。")
        return None
    chosen = raw.strip()
    _print_assistant(f"本会话 project: {chosen}")
    return chosen


def _format_sandbox_unavailable_error(exc: SandboxUnavailableError) -> str:
    diagnostics = getattr(exc, "diagnostics", {}) or {}
    version = diagnostics.get("docker_version", {})
    info = diagnostics.get("docker_info", {})
    hints = diagnostics.get("hints", [])
    parts = [str(exc)]
    if version:
        parts.append(
            f"docker version check: ok={version.get('ok')} rc={version.get('returncode')} "
            f"stderr={version.get('stderr', '')}"
        )
    if info:
        parts.append(
            f"docker info check: ok={info.get('ok')} rc={info.get('returncode')} "
            f"stderr={info.get('stderr', '')}"
        )
    if hints:
        parts.append("hints: " + " | ".join(str(h) for h in hints))
    return "\n".join(parts)


def _prompt_high_risk_approval(
    command: str,
    risks: list[str],
    preview: dict[str, Any],
    interactive: bool,
    input_reader: Callable[[str], str],
) -> bool:
    if not risks:
        return True
    if not interactive:
        return False
    labels = ", ".join(risks)
    _print_assistant(f"High-risk command detected ({labels}): {command}")
    for note in preview.get("notes", []):
        _print_assistant(f"note: {note}")
    affected = preview.get("affected_candidates") or []
    if affected:
        _print_assistant("potentially affected paths:")
        for path in affected:
            print(f"  - {path}")
        if preview.get("truncated"):
            _print_assistant("... (preview truncated)")
    else:
        _print_assistant("no concrete file preview available; proceed with caution.")
    answer = input_reader("Approve this command? [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _prompt_write_approval(command: str, interactive: bool, input_reader: Callable[[str], str]) -> bool:
    if not interactive:
        return False
    _print_assistant(f"Write-tier command requested: {command}")
    _print_assistant("This may modify files. Grant temporary write permission for this chat session?")
    answer = input_reader("Grant write-tier access for this session? [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _is_install_command(command: str) -> bool:
    text = command.lower()
    patterns = [
        r"\bconda\s+install\b",
        r"\bmamba\s+install\b",
        r"\bmicromamba\s+install\b",
        r"\bpip\s+install\b",
        r"\bpython3?\s+-m\s+pip\s+install\b",
        r"\bapt(-get)?\s+install\b",
        r"\byum\s+install\b",
        r"\bdnf\s+install\b",
        r"\bbrew\s+install\b",
        r"\bnpm\s+install\b",
        r"\bpnpm\s+add\b",
        r"\byarn\s+add\b",
    ]
    return any(re.search(p, text) for p in patterns)


def _is_conda_create_command(command: str) -> bool:
    text = command.lower()
    return bool(re.search(r"\b(conda|mamba|micromamba)\s+create\b", text))


def _extract_env_target_from_command(command: str) -> str:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    for i, tok in enumerate(tokens):
        if tok in {"-n", "--name"} and i + 1 < len(tokens):
            return f"name:{tokens[i + 1]}"
        if tok in {"-p", "--prefix"} and i + 1 < len(tokens):
            return f"path:{tokens[i + 1]}"
        if tok.startswith("--name="):
            return f"name:{tok.split('=', 1)[1]}"
        if tok.startswith("--prefix="):
            return f"path:{tok.split('=', 1)[1]}"

    m = re.search(r"(?:^|[;&|])\s*conda\s+activate\s+([^\s;&|]+)", command)
    if m:
        return f"name:{m.group(1)}"
    return ""


def _prompt_env_create_approval(command: str, interactive: bool, input_reader: Callable[[str], str]) -> bool:
    if not interactive:
        return False
    _print_assistant("检测到新建虚拟环境命令。为避免环境过多，创建前需要你确认。")
    _print_assistant("建议：默认复用 `bioinfo`。只有在版本冲突或复现要求时才新建环境。")
    _print_assistant(f"命令：{command}")
    answer = input_reader("是否允许本轮创建新环境？[y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _prompt_install_approval(command: str, interactive: bool, input_reader: Callable[[str], str]) -> bool:
    if not interactive:
        return False
    _print_assistant("检测到安装命令：该操作会下载或安装软件。")
    _print_assistant(f"命令：{command}")
    answer = input_reader("是否允许本轮执行安装？[y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _prompt_bulk_write_approval(paths: list[str], interactive: bool, input_reader: Callable[[str], str]) -> bool:
    if not interactive:
        return False
    _print_assistant("This action will create/modify multiple files in one turn:")
    for item in paths[:10]:
        print(f"  - {item}")
    if len(paths) > 10:
        _print_assistant("... (truncated)")
    answer = input_reader("Approve multi-file write for this turn? [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _user_intent_folder_only(user_text: str) -> bool:
    text = (user_text or "").strip().lower()
    if not text:
        return False
    patterns = [
        r"创建.*文件夹",
        r"新建.*文件夹",
        r"建立.*文件夹",
        r"create .*folder",
        r"create .*directory",
        r"make .*folder",
        r"make .*directory",
        r"mkdir\\b",
    ]
    return any(re.search(p, text) for p in patterns)


def _user_intent_install_only(user_text: str) -> bool:
    text = (user_text or "").strip().lower()
    if not text:
        return False
    patterns = [
        r"安装",
        r"install",
        r"setup",
        r"miniconda",
        r"conda",
        r"pip安装",
        r"apt",
        r"brew",
    ]
    return any(re.search(p, text) for p in patterns)


def _user_explicitly_allows_script_files(user_text: str) -> bool:
    text = (user_text or "").strip().lower()
    if not text:
        return False
    patterns = [
        r"允许.*脚本",
        r"可以.*脚本",
        r"生成.*脚本",
        r"write script",
        r"create script",
        r"allow .*script",
    ]
    return any(re.search(p, text) for p in patterns)


def _needs_autocontinue(content: str) -> bool:
    text = (content or "").strip()
    if not text:
        return False
    if text.endswith(("：", ":")):
        return True
    intent_markers = [
        "让我检查",
        "我来检查",
        "let me check",
        "i will check",
        "让我看一下",
        "i'll check",
    ]
    return any(m in text.lower() for m in [x.lower() for x in intent_markers])


def _build_host_env_for_command(workspace_root: Path, command: str, user_text: str) -> dict[str, str]:
    env: dict[str, str] = {}
    local_conda_bin = workspace_root / "software" / "miniconda3" / "bin"
    command_l = command.lower()
    user_l = user_text.lower()
    needs_local_conda = any(
        token in command_l
        for token in ["conda", "fastqc", "pip", "python", "mamba"]
    ) or any(token in user_l for token in ["conda", "fastqc", "安装", "install"])

    # Keep package caches/environments in workspace when doing install-like tasks.
    if needs_local_conda:
        # New default: use visible workspace-local miniconda dirs for easier activation.
        conda_store = workspace_root / "software" / "miniconda3"
        legacy_conda_store = workspace_root / ".bioclaw" / "conda"
        pip_cache = workspace_root / ".bioclaw" / "pip" / "cache"
        conda_store.mkdir(parents=True, exist_ok=True)
        (conda_store / "envs").mkdir(parents=True, exist_ok=True)
        (conda_store / "pkgs").mkdir(parents=True, exist_ok=True)
        pip_cache.mkdir(parents=True, exist_ok=True)

        env_paths = [str(conda_store / "envs")]
        if (legacy_conda_store / "envs").exists():
            # Backward-compatibility: still discover previously created envs.
            env_paths.append(str(legacy_conda_store / "envs"))
        env["CONDA_ENVS_PATH"] = os.pathsep.join(env_paths)
        env["CONDA_PKGS_DIRS"] = str(conda_store / "pkgs")
        env["PIP_CACHE_DIR"] = str(pip_cache)

    if not local_conda_bin.exists():
        return env

    if needs_local_conda:
        env["PATH"] = f"{local_conda_bin}:{os.environ.get('PATH', '')}"
        env["BIOCLAW_LOCAL_CONDA_BIN"] = str(local_conda_bin)
    return env


def _sandbox_failure_reason(command: str, result: dict[str, Any], network_mode: str) -> str | None:
    status = str(result.get("status", ""))
    if status == "success" or status == "timeout":
        return None

    text = f"{result.get('stdout', '')}\n{result.get('stderr', '')}".lower()
    try:
        exit_code = int(result.get("exit_code", 0))
    except (TypeError, ValueError):
        exit_code = 0

    if exit_code in {126, 127} or "command not found" in text or "executable file not found" in text:
        return "missing_command"

    network_markers = [
        "could not resolve host",
        "temporary failure in name resolution",
        "name or service not known",
        "network is unreachable",
        "failed to connect",
        "connection timed out",
    ]
    if network_mode == "none" and _is_install_command(command):
        return "network_restricted"
    if any(marker in text for marker in network_markers):
        return "network_unavailable"
    return None


def _cleanup_install_artifacts(workspace_root: Path, user_text: str) -> list[str]:
    if not _user_intent_install_only(user_text):
        return []
    removed: list[str] = []
    patterns = [
        "Miniconda3-*.sh",
        "Miniconda3*.sh",
        "Miniforge*.sh",
        "Mambaforge*.sh",
    ]
    for pattern in patterns:
        for path in workspace_root.rglob(pattern):
            if not path.is_file():
                continue
            try:
                path.unlink()
            except OSError:
                continue
            try:
                removed.append(str(path.relative_to(workspace_root)))
            except ValueError:
                removed.append(str(path))
    return removed


def _append_chat_exec_audit(
    workspace_root: Path,
    result: dict[str, Any],
    command: str,
    project: str | None,
    sandbox_enabled: bool,
    sandbox_mode: str,
) -> None:
    append_audit(
        workspace_root,
        {
            "ts": now_iso(),
            "user": getpass.getuser(),
            "action": "chat:exec",
            "status": result.get("status"),
            "exit_code": result.get("exit_code"),
            "command": command,
            "workspace_root": str(workspace_root),
            "duration_sec": result.get("duration_sec"),
            "project": project,
            "sandbox_enabled": sandbox_enabled,
            "sandbox_mode": sandbox_mode,
            "container_id": result.get("container_id", ""),
            "file_changes": result.get("file_changes", {}),
        },
    )


def _start_running_indicator() -> tuple[threading.Event, threading.Thread]:
    stop = threading.Event()

    def _run() -> None:
        start = time.time()
        first_hint_sec = 10
        interval_sec = 20
        while not stop.wait(1.0):
            elapsed = int(time.time() - start)
            if elapsed < first_hint_sec:
                continue
            if (elapsed - first_hint_sec) % interval_sec != 0:
                continue
            _print_assistant(f"[tool:running] {elapsed}s...")

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return stop, t


def _env_index_path(workspace_root: Path) -> Path:
    return workspace_root / "software" / "ENV_INDEX.md"


def _resolve_default_conda_env(workspace_root: Path, preferred_env: str) -> str:
    preferred = (preferred_env or "").strip() or "bioinfo"
    if preferred == "base":
        return "base"
    env_dir = workspace_root / "software" / "miniconda3" / "envs" / preferred
    if env_dir.exists():
        return preferred
    return "base"


def _update_env_index(
    workspace_root: Path,
    command: str,
    status: str,
    default_env: str,
) -> None:
    if status != "success":
        return
    text = command.lower()
    if not any(x in text for x in ["conda", "mamba", "micromamba"]):
        return
    target = _extract_env_target_from_command(command) or f"name:{default_env}"
    idx_path = _env_index_path(workspace_root)
    ensure_dir(idx_path.parent)
    if not idx_path.exists():
        idx_path.write_text(
            "# ENV_INDEX\n\n"
            f"- 首选环境名: `{default_env}`\n"
            "- 回退规则: 若该环境不存在，默认回退到 `base`。\n"
            "- 说明: 尽量复用单一环境，避免创建过多环境。\n\n"
            "## 环境记录\n",
            encoding="utf-8",
        )
    packages = ""
    if re.search(r"\b(conda|mamba|micromamba)\s+install\b", text):
        try:
            tokens = shlex.split(command, posix=True)
        except ValueError:
            tokens = command.split()
        kept: list[str] = []
        skip_next = False
        for i, tok in enumerate(tokens):
            if skip_next:
                skip_next = False
                continue
            if tok in {"conda", "mamba", "micromamba", "install", "-y", "--yes"}:
                continue
            if tok in {"-n", "--name", "-p", "--prefix", "-c", "--channel"}:
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            kept.append(tok)
        if kept:
            packages = ", ".join(kept[:20])
    with idx_path.open("a", encoding="utf-8") as fh:
        fh.write(f"- {now_iso()} | `{target}` | cmd: `{command}`\n")
        if packages:
            fh.write(f"  - packages: {packages}\n")


def _execute_tool(
    name: str,
    args: dict[str, Any],
    workspace_root: Path,
    config: dict[str, Any],
    project: str | None,
    interactive: bool,
    sandbox_enabled: bool,
    sandbox_mode: str,
    allow_host_exec: bool,
    sandbox_image: str,
    sandbox_network: str,
    allowed_read_commands: list[str],
    allowed_write_commands: list[str],
    enforce_command_whitelist: bool = False,
    require_write_approval: bool = True,
    confirm_high_risk: bool = True,
    default_conda_env: str = "bioinfo",
    require_explicit_env_on_install: bool = True,
    require_env_create_approval: bool = True,
    session_state: dict[str, Any] | None = None,
    input_reader: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    if session_state is None:
        session_state = {}
    if input_reader is None:
        input_reader = lambda _: "n"
    if name == "run_terminal":
        command = str(args.get("command", "")).strip()
        if not command:
            raise RuntimeError("run_terminal requires non-empty `command`.")
        _print_assistant(f"[tool:start] run_terminal: {command}")

        def _emit_stdout(chunk: str) -> None:
            text = chunk.rstrip("\n")
            if text:
                print(f"[stdout] {text}")

        def _emit_stderr(chunk: str) -> None:
            text = chunk.rstrip("\n")
            if text:
                print(f"[stderr] {text}")

        validate_exec_command(command, config)
        validate_command_workspace(command, workspace_root)
        head = command_head(command)
        if enforce_command_whitelist:
            allow_set = set(allowed_read_commands) | set(allowed_write_commands)
            if head not in allow_set:
                allowed = ", ".join(sorted(allow_set))
                raise CommandRiskError(f"Command `{head}` is not allowed by sandbox whitelist: {allowed}")
        if _is_conda_create_command(command) and require_env_create_approval:
            if not bool(session_state.get("env_create_approved_this_turn", False)):
                if not interactive:
                    raise CommandRiskError(
                        "新建环境命令需要人工确认；当前是非交互会话。"
                        "请改为交互式 `bioclaw chat` 后重试，"
                        "或在 workspace chat policy 中将 `require_env_create_approval` 设为 false。"
                    )
                approved = _prompt_env_create_approval(command, interactive=interactive, input_reader=input_reader)
                if not approved:
                    raise CommandRiskError("新建环境已拦截：你未确认。")
                session_state["env_create_approved_this_turn"] = True
        if _is_install_command(command):
            target = _extract_env_target_from_command(command)
            if require_explicit_env_on_install and not target:
                raise CommandRiskError(
                    "安装命令必须指定目标环境（`-n` 或 `-p`，或先 `conda activate`）。"
                    f"建议使用默认环境：`-n {default_conda_env}`。"
                )
            if not bool(session_state.get("install_approved_this_turn", False)):
                if not interactive:
                    raise CommandRiskError(
                        "Install command blocked until user confirms (non-interactive session). "
                        "Next step: run `bioclaw chat` interactively and approve the install, "
                        "or adjust chat policy approval settings."
                    )
                approved = _prompt_install_approval(command, interactive=interactive, input_reader=input_reader)
                if not approved:
                    raise CommandRiskError("Install command blocked until user confirms.")
                session_state["install_approved_this_turn"] = True
        if head in set(allowed_write_commands) and require_write_approval:
            if not bool(session_state.get("write_approved", False)):
                if not interactive:
                    raise CommandRiskError(
                        "Write-tier command blocked by session approval gate (non-interactive session). "
                        "Next step: run `bioclaw chat` interactively to approve writes for the session."
                    )
                approved = _prompt_write_approval(command, interactive=interactive, input_reader=input_reader)
                if not approved:
                    raise CommandRiskError("Write-tier command blocked by session approval gate.")
                session_state["write_approved"] = True

        risks = assess_command_risk(command)
        preview = build_risk_preview(command, workspace_root, max_items=20) if risks else {}
        if confirm_high_risk and risks:
            if not interactive:
                raise CommandRiskError(
                    "High-risk command blocked by approval gate (non-interactive session). "
                    "Next step: run in interactive mode and confirm the command."
                )
            approved = _prompt_high_risk_approval(
                command,
                risks,
                preview=preview,
                interactive=interactive,
                input_reader=input_reader,
            )
            if not approved:
                raise CommandRiskError(
                    "High-risk command blocked by approval gate. "
                    f"Preview: {json.dumps(preview, ensure_ascii=False)}"
                )

        limits = config.get("resource_limits", {})
        timeout_sec = int(limits.get("timeout_sec") or 0) or None
        cpu_seconds = int(limits.get("cpu_seconds") or 0) or None
        memory_mb = int(limits.get("memory_mb") or 0) or None

        def _run_host_guarded() -> dict[str, Any]:
            host_result = run_command_capture(
                workspace_root=workspace_root,
                command=command,
                timeout_sec=timeout_sec,
                cpu_seconds=cpu_seconds,
                memory_mb=memory_mb,
                project=project,
                action="chat:exec",
                memory_limit=int(config.get("memory", {}).get("search_default_limit", 5)),
                on_stdout_chunk=_emit_stdout,
                on_stderr_chunk=_emit_stderr,
                env_overrides=_build_host_env_for_command(
                    workspace_root=workspace_root,
                    command=command,
                    user_text=str(session_state.get("current_user_text", "")),
                ),
                skip_audit=True,
                skip_daily_memory=True,
            )
            host_result.setdefault("container_id", "")
            host_result.setdefault("file_changes", {})
            return host_result

        indicator_stop, indicator_thread = _start_running_indicator()
        try:
            if sandbox_enabled:
                if sandbox_mode != "all":
                    raise RuntimeError(f"Unsupported sandbox mode: {sandbox_mode}. Use mode=all.")
                try:
                    result = run_command_in_docker(
                        workspace_root=workspace_root,
                        command=command,
                        image=sandbox_image,
                        timeout_sec=timeout_sec,
                        memory_mb=memory_mb,
                        network_mode=sandbox_network,
                        on_stdout_chunk=_emit_stdout,
                        on_stderr_chunk=_emit_stderr,
                    )
                    fallback_reason = _sandbox_failure_reason(command, result, sandbox_network)
                    if fallback_reason and allow_host_exec:
                        _print_assistant(
                            f"[tool:warn] Sandbox command failed ({fallback_reason}); fallback to host guarded execution."
                        )
                        if fallback_reason == "network_restricted":
                            _print_assistant(
                                "[tool:hint] Current sandbox network is `none`; use `bridge` if you need downloads/API access."
                            )
                        result = _run_host_guarded()
                        result["sandbox_fallback"] = "host"
                        result["sandbox_failure_reason"] = fallback_reason
                except SandboxUnavailableError as exc:
                    if not allow_host_exec:
                        raise
                    _print_assistant("[tool:warn] Docker unavailable, fallback to host execution.")
                    _print_assistant(f"[tool:warn] {_format_sandbox_unavailable_error(exc)}")
                    result = _run_host_guarded()
                    result["sandbox_fallback"] = "host"
            else:
                if not allow_host_exec:
                    raise RuntimeError("Host execution is disabled. Enable sandbox or pass --allow-host-exec explicitly.")
                result = _run_host_guarded()
        finally:
            indicator_stop.set()
            indicator_thread.join(timeout=0.2)

        _append_chat_exec_audit(
            workspace_root=workspace_root,
            result=result,
            command=command,
            project=project,
            sandbox_enabled=sandbox_enabled,
            sandbox_mode=sandbox_mode,
        )
        append_daily_memory(
            workspace_root,
            f"chat:exec | {result.get('status')}",
            f"Command: `{command}`\nExit code: {result.get('exit_code')}\nDuration: {result.get('duration_sec')}s",
        )

        result["stdout"] = _truncate_text(str(result.get("stdout", "")))
        result["stderr"] = _truncate_text(str(result.get("stderr", "")))
        result["risk_labels"] = risks
        if preview:
            result["risk_preview"] = preview
        if result.get("status") == "success":
            _update_env_index(
                workspace_root=workspace_root,
                command=command,
                status=str(result.get("status")),
                default_env=default_conda_env,
            )
            removed = _cleanup_install_artifacts(
                workspace_root=workspace_root,
                user_text=str(session_state.get("current_user_text", "")),
            )
            if removed:
                result["cleanup_removed"] = removed
                _print_assistant("[tool:cleanup] removed installer artifacts:")
                for item in removed[:10]:
                    print(f"  - {item}")
                if len(removed) > 10:
                    _print_assistant("... (cleanup list truncated)")
        _print_assistant(
            "[tool:done] "
            f"status={result.get('status')} exit={result.get('exit_code')} "
            f"duration={result.get('duration_sec')}s"
        )
        return result

    if name == "read_file":
        path_arg = str(args.get("path", "")).strip()
        if not path_arg:
            raise RuntimeError("read_file requires `path`.")
        path = resolve_inside(workspace_root, path_arg)
        if not path.exists() or not path.is_file():
            raise RuntimeError(f"File not found: {path_arg}")
        max_chars = int(args.get("max_chars", 12000) or 12000)
        text = path.read_text(encoding="utf-8", errors="replace")
        return {
            "path": _to_rel(path, workspace_root),
            "content": _truncate_text(text, max(200, min(max_chars, 50000))),
        }

    if name == "write_file":
        path_arg = str(args.get("path", "")).strip()
        content = str(args.get("content", ""))
        if not path_arg:
            raise RuntimeError("write_file requires `path`.")
        user_text = str(session_state.get("current_user_text", ""))
        if _user_intent_folder_only(user_text):
            raise CommandRiskError(
                "Current user intent looks like folder creation only. "
                "Do not create files; use `run_terminal` with `mkdir -p <dir>`."
            )
        if _user_intent_install_only(user_text) and not _user_explicitly_allows_script_files(user_text):
            raise CommandRiskError(
                "Install task policy: do not generate script/markdown helper files by default. "
                "Run one direct terminal command and report the result. "
                "If user explicitly asks for script files, then write_file is allowed."
            )
        mode = str(args.get("mode", "overwrite"))
        path = resolve_output_inside(workspace_root, path_arg)
        path_rel = _to_rel(path, workspace_root)
        touched = session_state.setdefault("write_paths_this_turn", set())
        if isinstance(touched, set):
            touched.add(path_rel)
            if len(touched) > 2 and not bool(session_state.get("bulk_write_approved", False)):
                approved = _prompt_bulk_write_approval(
                    sorted([str(x) for x in touched]),
                    interactive=interactive,
                    input_reader=input_reader,
                )
                if not approved:
                    raise CommandRiskError("Multi-file write blocked by approval gate for this turn.")
                session_state["bulk_write_approved"] = True
        ensure_dir(path.parent)
        if mode == "append":
            with path.open("a", encoding="utf-8") as fh:
                fh.write(content)
        else:
            path.write_text(content, encoding="utf-8")

        append_audit(
            workspace_root,
            {
                "ts": now_iso(),
                "user": getpass.getuser(),
                "action": "chat:write_file",
                "status": "success",
                "exit_code": 0,
                "path": str(path),
                "mode": mode,
                "file_changes": {"modified": [str(path_rel)]},
            },
        )
        _print_assistant(f"[tool:done] write_file path={path_rel} bytes={len(content.encode('utf-8'))} mode={mode}")
        return {"path": path_rel, "bytes": len(content.encode("utf-8")), "mode": mode}

    if name == "list_files":
        path_arg = str(args.get("path", "."))
        root = resolve_inside(workspace_root, path_arg)
        if not root.exists() or not root.is_dir():
            raise RuntimeError(f"Directory not found: {path_arg}")
        max_entries = int(args.get("max_entries", 200) or 200)
        rows: list[str] = []
        for entry in sorted(root.iterdir(), key=lambda p: p.name)[: max(1, min(max_entries, 1000))]:
            suffix = "/" if entry.is_dir() else ""
            rows.append(_to_rel(entry, workspace_root) + suffix)
        return {"path": _to_rel(root, workspace_root), "entries": rows}

    if name == "search_files":
        query = str(args.get("query", "")).strip()
        if not query:
            raise RuntimeError("search_files requires `query`.")
        path_arg = str(args.get("path", "."))
        root = resolve_inside(workspace_root, path_arg)
        if not root.exists() or not root.is_dir():
            raise RuntimeError(f"Directory not found: {path_arg}")
        max_hits = int(args.get("max_hits", 20) or 20)
        hits: list[dict[str, Any]] = []

        for path in root.rglob("*"):
            if len(hits) >= max_hits:
                break
            if not path.is_file():
                continue
            if path.stat().st_size > 2 * 1024 * 1024:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for idx, line in enumerate(text.splitlines(), start=1):
                if query.lower() in line.lower():
                    hits.append(
                        {
                            "path": _to_rel(path, workspace_root),
                            "line": idx,
                            "text": _truncate_text(line.strip(), 240),
                        }
                    )
                    if len(hits) >= max_hits:
                        break
        return {"query": query, "hits": hits}

    if name == "memory_search":
        query = str(args.get("query", "")).strip()
        if not query:
            raise RuntimeError("memory_search requires `query`.")
        limit = int(args.get("limit", 5) or 5)
        return {"hits": search_memory(workspace_root, query=query, project=project, limit=limit)}

    if name == "memory_write":
        scope = str(args.get("scope", "")).strip()
        text = str(args.get("text", "")).strip()
        if not scope or not text:
            raise RuntimeError("memory_write requires `scope` and `text`.")
        path = _append_memory_entry(workspace_root, scope=scope, text=text, project=project)
        return {"scope": scope, "path": path}

    if name == "generate_report":
        rp = str(args.get("project", "")).strip() or project
        limit = int(args.get("limit", 50) or 50)
        content = build_pipeline_report(workspace_root, project=rp, limit=max(1, min(limit, 200)))
        main_path = daily_report_path(workspace_root)
        write_pipeline_report(content, main_path)
        cleanup_legacy_daily_report_aliases(workspace_root)
        return {
            "project": rp,
            "report_path": str(main_path),
            "bytes": len(content.encode("utf-8")),
        }

    raise RuntimeError(f"Unsupported tool: {name}")


def _build_system_prompt(
    workspace_root: Path,
    project: str | None,
    sandbox_enabled: bool,
    sandbox_mode: str,
    default_conda_env: str,
) -> str:
    memory_rules = textwrap.dedent(
        """
        Memory behavior (OpenClaw-style):
        - Memory lives in markdown files under workspace.
        - Durable preferences/decisions go to MEMORY.md (`memory_write` scope=longterm).
        - Day-to-day execution context goes to memory/daily/YYYY-MM-DD.md (`scope=daily`).
        - Do not log every turn. Write daily memory for meaningful outcomes only (decisions, results, failures, next steps).
        - Project-specific constraints go to memory/projects/<project>.md (`scope=project).
        - Use memory_search proactively before planning significant changes.
        - If user says "remember this", write it immediately.
        """
    ).strip()

    project_line = f"Current project: {project}" if project else "Current project: none"
    sandbox_line = f"Sandbox: enabled={sandbox_enabled}, mode={sandbox_mode}"
    return textwrap.dedent(
        f"""
        You are bioclaw chat agent for coding and bioinformatics workflows.
        Workspace root: {workspace_root}
        {project_line}
        {sandbox_line}

        Safety rules:
        - You may only operate within workspace root.
        - Do not suggest or run sudo.
        - Prefer reading files and then making precise edits.
        - Use tools instead of pretending execution succeeded.
        - Never run install/download commands until user explicitly confirms in this turn.
        - Prefer one shared environment `{default_conda_env}` unless user explicitly asks for a new env.
        - For install/setup tasks, run one terminal command at a time and report result; do not create script files unless user explicitly asks.
        - If user asks to generate/update report, call `generate_report` tool (do not only describe).

        {memory_rules}
        """
    ).strip()


def _should_write_longterm(user_text: str) -> bool:
    markers = ["记住", "remember", "默认", "偏好", "以后", "总是", "不要", "约定", "规则"]
    lower = user_text.lower()
    return any(m in lower for m in markers)


def _should_write_daily_turn(user_text: str, assistant_text: str, turn_meta: dict[str, Any]) -> bool:
    user = (user_text or "").strip().lower()
    assistant = (assistant_text or "").strip().lower()
    if not user and not assistant:
        return False
    if bool(turn_meta.get("tool_called", False)):
        return True
    if bool(turn_meta.get("tool_error", False)):
        return True
    important_markers = [
        "记住",
        "remember",
        "决定",
        "结论",
        "下一步",
        "todo",
        "plan",
        "完成",
        "失败",
        "error",
        "fix",
    ]
    return any(x in user for x in important_markers) or any(x in assistant for x in important_markers)


def _chat_config(workspace_root: Path, config: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    base = dict(config.get("chat", {}))
    override = load_chat_policy_file(workspace_root)
    errors = validate_chat_policy(override)
    if errors:
        raise RuntimeError("Invalid chat policy: " + "; ".join(errors))
    if override:
        base.update(override)
    allowed_legacy = base.get(
        "allowed_commands",
        [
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
    )
    read_cmds = base.get("allowed_read_commands") or allowed_legacy
    write_cmds = base.get("allowed_write_commands") or []
    # Ensure critical shell builtins/inspection commands remain available for older policy files.
    required_read = {"cd", "which", "uname", "pwd", "ls"}
    read_set = {str(x) for x in read_cmds}
    read_set.update(required_read)
    preferred_env = str(base.get("default_conda_env", "bioinfo"))
    effective_env = _resolve_default_conda_env(workspace_root, preferred_env)
    return {
        "sandbox_enabled": bool(base.get("sandbox_enabled", False)) if args.sandbox is None else bool(args.sandbox),
        "sandbox_mode": str(base.get("sandbox_mode", "all")) if args.sandbox_mode is None else str(args.sandbox_mode),
        "sandbox_image": str(base.get("sandbox_image", "python:3.11-slim")) if args.sandbox_image is None else str(args.sandbox_image),
        "sandbox_network": str(base.get("sandbox_network", "bridge")) if args.sandbox_network is None else str(args.sandbox_network),
        "allow_host_exec": bool(base.get("allow_host_exec", False)) if not args.allow_host_exec else True,
        "enforce_command_whitelist": bool(base.get("enforce_command_whitelist", False)),
        "confirm_high_risk": bool(base.get("confirm_high_risk", True)) if args.confirm_high_risk is None else bool(args.confirm_high_risk),
        "require_write_approval": bool(base.get("require_write_approval", True)),
        "allowed_read_commands": sorted(read_set),
        "allowed_write_commands": [str(x) for x in write_cmds],
        "default_conda_env": effective_env,
        "require_explicit_env_on_install": bool(base.get("require_explicit_env_on_install", True)),
        "require_env_create_approval": bool(base.get("require_env_create_approval", True)),
        "policy_file": str(workspace_root / CONFIG_DIR / CHAT_POLICY_FILE),
    }


def run_chat(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    config = load_config(root)
    chat_cfg = _chat_config(root, config, args)
    user_cfg = load_user_config()

    model = args.model or user_cfg.get("model") or "gpt-4.1-mini"
    api_base = args.api_base or user_cfg.get("api_base") or "https://api.openai.com/v1"
    api_key_env = args.api_key_env or user_cfg.get("api_key_env") or "OPENAI_API_KEY"
    api_key = args.api_key or user_cfg.get("api_key") or os.getenv(api_key_env)
    if not api_key:
        raise RuntimeError(
            f"Missing API key. Configure with `bioclaw config` (recommended) "
            f"or set environment variable `{api_key_env}`."
        )

    provider_profile = _resolve_provider_profile(str(model), str(api_base))
    if provider_profile.get("protocol") == "anthropic":
        client = AnthropicChatClient(
            api_key=api_key,
            model=model,
            api_base=api_base,
            timeout_sec=args.api_timeout_sec,
            temperature=args.temperature,
        )
        client.auth_mode = str(provider_profile.get("auth") or "x-api-key")
        vh = provider_profile.get("version_header")
        if isinstance(vh, tuple) and len(vh) == 2:
            client.version_header = (str(vh[0]), str(vh[1]))
        else:
            client.version_header = None
    else:
        client = OpenAIChatClient(
            api_key=api_key,
            model=model,
            api_base=api_base,
            timeout_sec=args.api_timeout_sec,
            temperature=args.temperature,
        )

    _print_chat_banner(root=root, model=model, chat_cfg=chat_cfg, runtime_text=_runtime_mode_text(chat_cfg))
    _print_conda_scope_hint(root, chat_cfg["default_conda_env"])

    def _maybe_run_heartbeat(force: bool = False) -> None:
        row = run_heartbeat_if_due(root, config, force=force)
        if not row:
            return
        if str(row.get("status")) == "ok":
            return
        _print_assistant(f"[heartbeat] warn_count={row.get('warn_count')}")
        for item in row.get("checks", []):
            if not isinstance(item, dict):
                continue
            if str(item.get("status")) != "WARN":
                continue
            _print_assistant(f"[heartbeat] {item.get('name')}: {item.get('detail')}")

    _maybe_run_heartbeat(force=False)

    interactive_session = args.message is None and sys.stdin.isatty()
    input_reader = _build_input_reader()
    session_project = _maybe_prompt_session_project(
        project=args.project,
        interactive=interactive_session,
        input_reader=input_reader,
    )

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": _build_system_prompt(
                root,
                session_project,
                sandbox_enabled=chat_cfg["sandbox_enabled"],
                sandbox_mode=chat_cfg["sandbox_mode"],
                default_conda_env=chat_cfg["default_conda_env"],
            ),
        }
    ]
    soul_text = _load_soul_text(root)
    if soul_text:
        messages.append({"role": "system", "content": f"SOUL rules (must follow):\n{soul_text}"})
    identity_text = _load_profile_text(root, IDENTITY_FILE, _default_identity_text())
    if identity_text:
        messages.append({"role": "system", "content": f"IDENTITY profile:\n{identity_text}"})
    user_profile_text = _load_profile_text(root, USER_FILE, _default_user_text())
    if user_profile_text:
        messages.append({"role": "system", "content": f"USER profile:\n{user_profile_text}"})
    snapshot = _memory_snapshot(root, session_project, config=config)
    messages.append({"role": "system", "content": f"Current memory snapshot:\n{snapshot}"})

    if args.message:
        user_inputs = [args.message]
    else:
        user_inputs = None

    tools = _tool_schemas()
    session_state: dict[str, Any] = {"write_approved": False}
    if args.message is None:
        _print_chat_welcome_hint(root)
    if session_project:
        register_project_memory(root, session_project)

    while True:
        if user_inputs is not None:
            if not user_inputs:
                break
            user_text = user_inputs.pop(0)
            _print_user(user_text)
        else:
            try:
                user_text = input_reader(f"{_user_prefix()} ").strip()
            except EOFError:
                print("")
                break
            except KeyboardInterrupt:
                print("")
                continue

        if not user_text:
            continue
        if user_text in {"/exit", "exit", "quit", "q", "/q"}:
            break
        if user_text == "/help":
            print("Type your request directly. Use /exit to leave.")
            continue

        mem_cfg = config.get("memory", {}) if isinstance(config, dict) else {}
        mem_search_days = int(mem_cfg.get("search_daily_days", 2) or 2)
        mem_archive_enabled = bool(mem_cfg.get("search_archive_enabled", True))
        mem_archive_limit = int(mem_cfg.get("search_archive_limit", 3) or 3)
        mem_hits = search_memory(
            root,
            query=user_text,
            project=session_project,
            limit=5,
            daily_days=mem_search_days,
            include_project_index=True,
            search_archive=mem_archive_enabled,
            archive_limit=mem_archive_limit,
        )
        session_state["current_user_text"] = user_text
        session_state["write_paths_this_turn"] = set()
        session_state["bulk_write_approved"] = False
        session_state["install_approved_this_turn"] = False
        session_state["env_create_approved_this_turn"] = False
        turn_meta: dict[str, Any] = {"tool_called": False, "tool_error": False, "project_memory_written": False}
        if mem_hits:
            lines = ["Relevant memory hits:"]
            for row in mem_hits:
                lines.append(f"- [{row['scope']}] {row['path']} score={row['score']} {row['preview']}")
            messages.append({"role": "system", "content": "\n".join(lines)})

        messages.append({"role": "user", "content": user_text})
        _maybe_run_heartbeat(force=False)

        assistant_text = ""
        auto_continue_count = 0
        max_auto_continue = max(0, int(getattr(args, "max_auto_continue", 4) or 0))
        for _ in range(max(1, args.max_tool_rounds)):
            response = client.chat(messages, tools)
            tool_calls = response.get("tool_calls") or []
            content = response.get("content") or ""
            assistant_msg: dict[str, Any] = {"role": "assistant", "content": content}
            if tool_calls:
                assistant_msg["tool_calls"] = tool_calls
            messages.append(assistant_msg)
            if content:
                assistant_text = content

            if not tool_calls:
                if _needs_autocontinue(content) and auto_continue_count < max_auto_continue:
                    auto_continue_count += 1
                    messages.append(
                        {
                            "role": "system",
                            "content": (
                                "You just promised an action. Execute it now using tools and then provide a complete result "
                                "with status, key outputs, and next action."
                            ),
                        }
                    )
                    continue
                break

            for call in tool_calls:
                call_id = call.get("id")
                fn = (call.get("function") or {}).get("name")
                raw_args = (call.get("function") or {}).get("arguments") or "{}"
                _print_assistant(f"[tool] {fn}")
                turn_meta["tool_called"] = True
                try:
                    parsed_args = _safe_json_loads(raw_args)
                    result = _execute_tool(
                        name=str(fn),
                        args=parsed_args,
                        workspace_root=root,
                        config=config,
                        project=session_project,
                        interactive=(user_inputs is None and sys.stdin.isatty()),
                        sandbox_enabled=chat_cfg["sandbox_enabled"],
                        sandbox_mode=chat_cfg["sandbox_mode"],
                        allow_host_exec=chat_cfg["allow_host_exec"],
                        sandbox_image=chat_cfg["sandbox_image"],
                        sandbox_network=chat_cfg["sandbox_network"],
                        allowed_read_commands=chat_cfg["allowed_read_commands"],
                        allowed_write_commands=chat_cfg["allowed_write_commands"],
                        enforce_command_whitelist=chat_cfg["enforce_command_whitelist"],
                        require_write_approval=chat_cfg["require_write_approval"],
                        confirm_high_risk=chat_cfg["confirm_high_risk"],
                        default_conda_env=chat_cfg["default_conda_env"],
                        require_explicit_env_on_install=chat_cfg["require_explicit_env_on_install"],
                        require_env_create_approval=chat_cfg["require_env_create_approval"],
                        session_state=session_state,
                        input_reader=input_reader,
                    )
                    if str(fn) == "memory_write" and str(parsed_args.get("scope", "")).strip() == "project":
                        turn_meta["project_memory_written"] = True
                    payload = {"ok": True, "result": result}
                except SandboxUnavailableError as exc:
                    err = _format_sandbox_unavailable_error(exc)
                    _print_assistant(f"[tool:error] {err}")
                    turn_meta["tool_error"] = True
                    payload = {"ok": False, "error": err}
                except (RuntimeError, WorkspaceCommandError, CommandRiskError) as exc:
                    err = str(exc)
                    _print_assistant(f"[tool:error] {err}")
                    turn_meta["tool_error"] = True
                    payload = {"ok": False, "error": err}
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(payload, ensure_ascii=False),
                    }
                )

        if assistant_text:
            _print_assistant(assistant_text)
        else:
            _print_assistant("(no content)")

        if getattr(args, "auto_report_update", True):
            try:
                report_path = append_chat_turn_report(
                    workspace_root=root,
                    user_text=user_text,
                    assistant_text=assistant_text,
                    project=session_project,
                    tool_called=bool(turn_meta.get("tool_called", False)),
                    tool_error=bool(turn_meta.get("tool_error", False)),
                )
                _print_assistant(f"[report] 已更新: {report_path}")
            except OSError as exc:
                _print_assistant(f"[report:warn] 自动更新失败: {exc}")

        if args.auto_daily_memory and _should_write_daily_turn(user_text, assistant_text, turn_meta):
            daily_note = (
                f"User: {_truncate_text(user_text, 500)}\n"
                f"Assistant: {_truncate_text(assistant_text, 700)}"
            )
            append_daily_memory(root, "chat_turn", daily_note)

        if (
            session_project
            and getattr(args, "auto_project_memory", True)
            and (not bool(turn_meta.get("project_memory_written", False)))
            and _should_write_daily_turn(user_text, assistant_text, turn_meta)
        ):
            project_note = (
                f"User: {_truncate_text(user_text, 500)}\n"
                f"Assistant: {_truncate_text(assistant_text, 700)}"
            )
            _append_memory_entry(
                root,
                scope="project",
                text=project_note,
                project=session_project,
            )

        if args.auto_longterm_memory and _should_write_longterm(user_text):
            _append_memory_entry(
                root,
                scope="longterm",
                text=f"User preference/constraint: {user_text}",
                project=session_project,
            )
            _print_assistant("已将该偏好写入 MEMORY.md")

        if _should_propose_soul_update(user_text):
            approved = _prompt_soul_update(
                user_text,
                interactive=(user_inputs is None and sys.stdin.isatty()),
                input_reader=input_reader,
            )
            if approved:
                _append_soul_rule(root, user_text)
                _print_assistant("已写入 SOUL.md。")

    return 0
