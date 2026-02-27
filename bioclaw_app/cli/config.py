import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from bioclaw_app.core.chat_policy import (
    chat_policy_path,
    default_chat_policy_payload,
    ensure_chat_policy_file,
    load_chat_policy_file,
    validate_chat_policy,
)
from bioclaw_app.core.constants import CONFIG_DIR, IDENTITY_FILE, USER_FILE
from bioclaw_app.core.sandbox_exec import docker_diagnostics
from bioclaw_app.core.user_config import (
    USER_CONFIG_FILE,
    clear_user_config_value,
    load_user_config,
    set_user_config_value,
    validate_user_config,
)
from bioclaw_app.core.workspace import ensure_dir, workspace_from_value


PROVIDER_CATALOG: dict[str, dict[str, object]] = {
    "openai": {
        "label": "OpenAI",
        "default_model": "gpt-5.1",
        "api_base": "https://api.openai.com/v1",
        "api_key_env": "OPENAI_API_KEY",
        "models": ["gpt-5.1", "gpt-5.1-mini", "gpt-5", "gpt-4.1", "gpt-4o"],
    },
    "gemini": {
        "label": "Gemini (Google)",
        "default_model": "gemini-3-pro-preview",
        "api_base": "https://generativelanguage.googleapis.com/v1beta/openai",
        "api_key_env": "GEMINI_API_KEY",
        "models": ["gemini-3-pro-preview", "gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.0-flash"],
    },
    "claude": {
        "label": "Claude (Anthropic)",
        "default_model": "claude-opus-4-6",
        "api_base": "https://api.anthropic.com/v1",
        "api_key_env": "ANTHROPIC_API_KEY",
        "models": ["claude-opus-4-6", "claude-sonnet-4-5"],
    },
    "deepseek": {
        "label": "DeepSeek",
        "default_model": "deepseek-chat",
        "api_base": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
        "models": ["deepseek-chat", "deepseek-reasoner", "deepseek-v3.1"],
    },
    "minimax": {
        "label": "MiniMax",
        "default_model": "MiniMax-M2.5",
        "api_base": "https://api.minimax.io/anthropic",
        "api_key_env": "MINIMAX_API_KEY",
        "models": [
            "MiniMax-M2.5",
            "MiniMax-M2.5-highspeed",
            "MiniMax-M2.1",
            "MiniMax-M2.1-highspeed",
            "MiniMax-M2",
        ],
    },
    "zhipu": {
        "label": "智谱 (Zhipu)",
        "default_model": "glm-4.7",
        "api_base": "https://api.z.ai/api/paas/v4",
        "api_key_env": "ZAI_API_KEY",
        "models": ["glm-4.7", "glm-4.6", "glm-4.5", "glm-4.5-air"],
    },
    "kimi": {
        "label": "Kimi (Moonshot)",
        "default_model": "kimi-k2.5",
        "api_base": "https://api.moonshot.cn/v1",
        "api_key_env": "MOONSHOT_API_KEY",
        "models": ["kimi-k2.5", "kimi-k2", "moonshot-v1-8k", "moonshot-v1-32k"],
    },
}

PROVIDER_ALIASES: dict[str, str] = {
    "anthropic": "claude",
    "moonshot": "kimi",
    "google": "gemini",
    "chatglm": "zhipu",
    "bigmodel": "zhipu",
}

KIMI_API_BASES: dict[str, str] = {
    "cn": "https://api.moonshot.cn/v1",
    "global": "https://api.moonshot.ai/v1",
}


def cmd_config_show(args: argparse.Namespace) -> int:
    cfg = load_user_config()
    if args.effective_workspace:
        try:
            root = workspace_from_value(args.workspace)
            print(str(root))
            return 0
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    print(json.dumps(cfg, indent=2, ensure_ascii=False))
    return 0


def cmd_config_get(args: argparse.Namespace) -> int:
    cfg = load_user_config()
    if args.key not in cfg:
        raise RuntimeError(f"Unknown config key: {args.key}")
    value = cfg.get(args.key)
    print("" if value is None else value)
    return 0


def cmd_config_set(args: argparse.Namespace) -> int:
    key = args.key
    value = args.value
    if key == "default_workspace":
        value = str(Path(value).expanduser().resolve())
        cfg_path = Path(value) / CONFIG_DIR / "config.json"
        if not cfg_path.exists():
            raise RuntimeError(
                f"Workspace is not initialized: {cfg_path}. Run `bioclaw init --workspace {value}` first."
            )
    cfg = set_user_config_value(key, value)
    errors = validate_user_config(cfg)
    if errors:
        raise RuntimeError("; ".join(errors))
    print(f"Set {key}={value}")
    return 0


def cmd_config_unset(args: argparse.Namespace) -> int:
    cfg = clear_user_config_value(args.key)
    errors = validate_user_config(cfg)
    if errors:
        raise RuntimeError("; ".join(errors))
    print(f"Unset {args.key}")
    return 0


def cmd_config_workspace_show(args: argparse.Namespace) -> int:
    cfg = load_user_config()
    ws = cfg.get("default_workspace")
    if not ws:
        print("(not set)")
        return 0
    cfg_path = Path(str(ws)) / CONFIG_DIR / "config.json"
    status = "initialized" if cfg_path.exists() else "missing-config"
    print(f"{ws} [{status}]")
    return 0


def cmd_config_workspace_set(args: argparse.Namespace, init_func: Callable[[argparse.Namespace], int]) -> int:
    ws = str(Path(args.path).expanduser().resolve())
    cfg_path = Path(ws) / CONFIG_DIR / "config.json"
    if not cfg_path.exists():
        if args.init_if_missing:
            init_args = argparse.Namespace(
                workspace=ws,
                force=False,
                timeout_sec=7200,
                cpu_seconds=3600,
                memory_mb=16384,
                max_concurrency=1,
            )
            rc = init_func(init_args)
            if rc != 0:
                return rc
        else:
            raise RuntimeError(
                f"Workspace not initialized: {cfg_path}. "
                f"Run `bioclaw init --workspace {ws}` or pass --init-if-missing."
            )
    set_user_config_value("default_workspace", ws)
    print(f"default_workspace={ws}")
    print(f"user_config={USER_CONFIG_FILE}")
    return 0


def cmd_config_workspace_clear(args: argparse.Namespace) -> int:
    clear_user_config_value("default_workspace")
    print("Cleared default_workspace")
    return 0


def cmd_config_migrate_conda_envs(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    legacy_envs = root / ".bioclaw" / "conda" / "envs"
    target_envs = root / "software" / "miniconda3" / "envs"
    conda_bin = root / "software" / "miniconda3" / "bin" / "conda"

    if not legacy_envs.exists():
        print(f"No legacy env dir found: {legacy_envs}")
        return 0

    env_dirs = sorted([p for p in legacy_envs.iterdir() if p.is_dir()])
    if not env_dirs:
        print(f"No environments found under: {legacy_envs}")
        return 0

    ensure_dir(target_envs)
    print(f"Workspace: {root}")
    print(f"From (legacy): {legacy_envs}")
    print(f"To (new): {target_envs}")

    if args.dry_run:
        print("Dry run:")
        for src in env_dirs:
            dst = target_envs / src.name
            state = "exists" if dst.exists() else "will-clone"
            print(f"- {src.name}: {state} ({src} -> {dst})")
        return 0

    if not conda_bin.exists():
        raise RuntimeError(
            f"Missing conda executable: {conda_bin}. "
            "Please install workspace miniconda first, then rerun.\n"
            f"Next step: install miniconda into `{root / 'software' / 'miniconda3'}`, "
            "then rerun `bioclaw config migrate-conda-envs --workspace <workspace>`."
        )

    cloned = 0
    skipped = 0
    failed = 0
    for src in env_dirs:
        dst = target_envs / src.name
        if dst.exists():
            if not args.overwrite:
                print(f"- skip {src.name}: target exists ({dst})")
                skipped += 1
                continue
            shutil.rmtree(dst)

        cmd = [str(conda_bin), "create", "-y", "-p", str(dst), "--clone", str(src)]
        print(f"- cloning {src.name} ...")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            failed += 1
            print(f"  FAIL {src.name}: exit={proc.returncode}")
            if proc.stderr.strip():
                print(f"  stderr: {proc.stderr.strip()}")
            continue
        cloned += 1
        print(f"  OK {src.name} -> {dst}")
        if args.cleanup_old:
            shutil.rmtree(src, ignore_errors=True)
            print(f"  removed legacy env: {src}")

    print(f"Summary: cloned={cloned} skipped={skipped} failed={failed}")
    return 1 if failed else 0


def _prompt_text(question: str, default: str | None = None) -> str:
    prompt = question
    if default is not None:
        prompt += f" [{default}]"
    prompt += ": "
    value = input(prompt).strip()
    if value == "" and default is not None:
        return default
    return value


def _prompt_bool(question: str, default_yes: bool = True) -> bool:
    suffix = "[Y/n]" if default_yes else "[y/N]"
    raw = input(f"{question} {suffix}: ").strip().lower()
    if raw == "":
        return default_yes
    return raw in {"y", "yes"}


def _is_valid_http_url(value: str | None) -> bool:
    if not value or not isinstance(value, str):
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _infer_provider_from_model(model: str | None) -> str:
    if not model:
        return "openai"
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


def _default_api_base_for_provider(provider: str) -> str:
    normalized = PROVIDER_ALIASES.get(provider.strip().lower(), provider.strip().lower())
    info = PROVIDER_CATALOG.get(normalized)
    if not info:
        return "https://api.openai.com/v1"
    return str(info.get("api_base") or "https://api.openai.com/v1")


def _default_model_for_provider(provider: str) -> str:
    normalized = PROVIDER_ALIASES.get(provider.strip().lower(), provider.strip().lower())
    info = PROVIDER_CATALOG.get(normalized)
    if not info:
        return "gpt-5.1"
    return str(info.get("default_model") or "gpt-5.1")


def _default_api_key_env_for_provider(provider: str) -> str:
    normalized = PROVIDER_ALIASES.get(provider.strip().lower(), provider.strip().lower())
    info = PROVIDER_CATALOG.get(normalized)
    if not info:
        return "OPENAI_API_KEY"
    return str(info.get("api_key_env") or "OPENAI_API_KEY")


def _normalize_kimi_region(value: str | None) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"", "cn", "china"}:
        return "cn"
    if raw in {"global", "intl", "international", "ai"}:
        return "global"
    raise RuntimeError(f"Invalid kimi region `{value}`. Use `cn` or `global`.")


def _infer_kimi_region_from_api_base(api_base: str | None) -> str:
    base = str(api_base or "").strip().lower()
    if "moonshot.ai" in base:
        return "global"
    return "cn"


def _kimi_api_base_for_region(region: str) -> str:
    normalized = _normalize_kimi_region(region)
    return KIMI_API_BASES[normalized]


def _prompt_provider_choice(default_provider: str) -> str:
    provider_ids = list(PROVIDER_CATALOG.keys())
    if default_provider not in provider_ids:
        default_provider = "openai"
    default_index = provider_ids.index(default_provider) + 1

    print("Choose provider / 选择供应商:")
    for idx, provider_id in enumerate(provider_ids, start=1):
        info = PROVIDER_CATALOG[provider_id]
        marker = "  <= default" if provider_id == default_provider else ""
        api_base = str(info.get("api_base") or "")
        print(f"{idx}) {info['label']} [{provider_id}]")
        print(f"   api_base: {api_base}{marker}")

    while True:
        raw = input(f"Select provider [1-{len(provider_ids)}, Enter={default_index}]: ").strip().lower()
        if raw == "":
            return default_provider
        if raw.isdigit():
            n = int(raw)
            if 1 <= n <= len(provider_ids):
                return provider_ids[n - 1]
        mapped = PROVIDER_ALIASES.get(raw, raw)
        if mapped in PROVIDER_CATALOG:
            return mapped
        print(f"Invalid selection `{raw}`. Please input 1-{len(provider_ids)}.")


def _prompt_kimi_region(default_region: str) -> str:
    options = ["cn", "global"]
    if default_region not in options:
        default_region = "cn"
    default_index = options.index(default_region) + 1
    print("Kimi endpoint region / Kimi 区域端点:")
    print("1) cn      https://api.moonshot.cn/v1")
    print("2) global  https://api.moonshot.ai/v1")
    while True:
        raw = input(f"Select region [1-2, Enter={default_index}]: ").strip().lower()
        if raw == "":
            return default_region
        if raw == "1":
            return "cn"
        if raw == "2":
            return "global"
        try:
            return _normalize_kimi_region(raw)
        except RuntimeError:
            print("Invalid selection. Please input 1/2 or cn/global.")


def _docker_is_available() -> bool:
    diag = docker_diagnostics()
    version = diag.get("docker_version", {})
    info = diag.get("docker_info", {})
    return bool(version.get("ok")) and bool(info.get("ok"))


def _docker_install_suggestion() -> str:
    platform = sys.platform.lower()
    if platform.startswith("darwin"):
        return "brew install --cask docker  # then launch Docker Desktop once"
    if shutil.which("apt-get"):
        return "sudo apt-get update && sudo apt-get install -y docker.io"
    if shutil.which("dnf"):
        return "sudo dnf install -y docker"
    if shutil.which("yum"):
        return "sudo yum install -y docker"
    return "请联系管理员安装 Docker（并确保 `docker version` 可用）"


def _try_install_docker_noninteractive() -> tuple[bool, str]:
    cmd = _docker_install_suggestion()
    if cmd.startswith("请联系管理员"):
        return False, cmd
    try:
        proc = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True)
    except Exception as exc:
        return False, str(exc)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return False, detail or f"exit={proc.returncode}"
    return True, "ok"


def _prompt_model_choice(default_model: str, provider: str | None = None) -> str:
    choices: list[str] = []
    provider_label = "selected provider"
    if provider:
        normalized = PROVIDER_ALIASES.get(provider.strip().lower(), provider.strip().lower())
        info = PROVIDER_CATALOG.get(normalized)
        if info:
            provider_label = str(info.get("label") or normalized)
            models_value = info.get("models")
            if isinstance(models_value, list):
                choices = [str(item) for item in models_value]
    if not choices:
        fallback_models = PROVIDER_CATALOG["openai"].get("models")
        if isinstance(fallback_models, list):
            choices = [str(item) for item in fallback_models]
        else:
            choices = ["gpt-5.1"]
    if default_model not in choices:
        choices.append(default_model)
    default_index = choices.index(default_model) + 1

    print(f"Choose model for {provider_label}:")
    for idx, model in enumerate(choices, start=1):
        marker = "  <= default" if model == default_model else ""
        print(f"{idx}) {model}{marker}")
    print(f"{len(choices) + 1}) Custom input")

    while True:
        raw = input(f"Select model [1-{len(choices)} | {len(choices) + 1}=custom, Enter={default_index}]: ").strip()
        if raw == "":
            return default_model
        if raw.isdigit():
            n = int(raw)
            if 1 <= n <= len(choices):
                return choices[n - 1]
            if n == len(choices) + 1:
                custom = _prompt_text("Custom model name")
                if custom.strip():
                    return custom.strip()
                print("Model name cannot be empty.")
                continue
        if raw:
            return raw
        print("Invalid selection. Try again.")


def cmd_config_setup(args: argparse.Namespace, init_func: Callable[[argparse.Namespace], int]) -> int:
    interactive = sys.stdin.isatty() and (not args.no_prompt)
    cfg = load_user_config()

    workspace_value = args.workspace
    if not workspace_value and interactive:
        suggested = str(Path.cwd())
        default_ws = cfg.get("default_workspace")
        if isinstance(default_ws, str) and default_ws.strip():
            suggested = default_ws
        workspace_value = _prompt_text("Workspace path (AI full-control folder)", default=suggested)
    if not workspace_value:
        raise RuntimeError("Workspace is required. Pass --workspace or run in interactive mode.")
    workspace = str(Path(workspace_value).expanduser().resolve())

    init_if_missing = bool(args.init_if_missing)
    if interactive and not args.init_if_missing:
        init_if_missing = _prompt_bool("Initialize workspace if missing?", default_yes=True)

    cfg_path = Path(workspace) / CONFIG_DIR / "config.json"
    if not cfg_path.exists():
        if not init_if_missing:
            raise RuntimeError(
                f"Workspace not initialized: {cfg_path}. Use --init-if-missing or run `bioclaw init --workspace {workspace}`."
            )
        init_args = argparse.Namespace(
            workspace=workspace,
            force=False,
            timeout_sec=7200,
            cpu_seconds=3600,
            memory_mb=16384,
            max_concurrency=1,
        )
        rc = init_func(init_args)
        if rc != 0:
            return rc

    selected_provider = ""
    if hasattr(args, "provider") and isinstance(args.provider, str) and args.provider.strip():
        selected_provider = PROVIDER_ALIASES.get(args.provider.strip().lower(), args.provider.strip().lower())
    elif model := args.model:
        selected_provider = _infer_provider_from_model(model)
    else:
        selected_provider = _infer_provider_from_model(cfg.get("model"))
    if interactive:
        selected_provider = _prompt_provider_choice(selected_provider or "openai")
    provider_default_model = _default_model_for_provider(selected_provider or "openai")

    model = args.model
    if not model and interactive:
        existing_model = str(cfg.get("model") or "").strip()
        default_model = existing_model or provider_default_model
        model = _prompt_model_choice(default_model=default_model, provider=selected_provider)
    if not model and not interactive:
        existing_model = str(cfg.get("model") or "").strip()
        model = existing_model or provider_default_model
    if model:
        set_user_config_value("model", model)

    api_base = args.api_base
    provider = selected_provider or _infer_provider_from_model(model or cfg.get("model"))
    if interactive and provider == "claude":
        print("Note: Claude official API may require non-OpenAI protocol.")
        print("If requests fail, use an OpenAI-compatible gateway URL for Claude models.")
    if interactive and provider == "minimax":
        print("Note: OpenClaw docs often show MiniMax via Anthropic protocol endpoints.")
        print("BioClaw supports both OpenAI and Anthropic protocol styles based on provider/api_base routing.")
    inferred_base = _default_api_base_for_provider(provider)
    if provider == "kimi":
        kimi_region_arg = getattr(args, "kimi_region", None)
        if kimi_region_arg:
            kimi_region = _normalize_kimi_region(kimi_region_arg)
            inferred_base = _kimi_api_base_for_region(kimi_region)
        elif interactive:
            existing_base = cfg.get("api_base")
            default_region = _infer_kimi_region_from_api_base(existing_base)
            kimi_region = _prompt_kimi_region(default_region)
            inferred_base = _kimi_api_base_for_region(kimi_region)

    if not api_base and interactive:
        existing = cfg.get("api_base")
        default_api = existing if _is_valid_http_url(existing) else inferred_base
        if default_api == inferred_base:
            print(f"Suggested API base from model/provider: {default_api}")
        api_base = _prompt_text("API base URL", default=default_api)
    if not api_base and not interactive:
        existing = cfg.get("api_base")
        if not _is_valid_http_url(existing):
            api_base = inferred_base
    if api_base and not _is_valid_http_url(api_base):
        if interactive:
            print(f"Invalid URL `{api_base}`, fallback to suggested default: {inferred_base}")
            api_base = inferred_base
        else:
            raise RuntimeError(f"Invalid API base URL: {api_base}")
    if api_base:
        set_user_config_value("api_base", api_base)

    api_key_env = args.api_key_env
    if interactive and not api_key_env:
        existing_env = str(cfg.get("api_key_env") or "").strip()
        default_env = existing_env or _default_api_key_env_for_provider(provider)
        api_key_env = _prompt_text("API key env name", default=default_env).strip()
    if not interactive and not api_key_env:
        existing_env = str(cfg.get("api_key_env") or "").strip()
        if not existing_env:
            api_key_env = _default_api_key_env_for_provider(provider)
    if api_key_env:
        set_user_config_value("api_key_env", str(api_key_env).strip())

    api_key = args.api_key
    save_api_key = bool(getattr(args, "save_api_key", False))
    if interactive and api_key is None:
        existing_key = cfg.get("api_key")
        if isinstance(existing_key, str) and existing_key.strip():
            raw = _prompt_text("API key (leave blank to keep current)", default="")
            api_key = existing_key if raw.strip() == "" else raw.strip()
        else:
            api_key = _prompt_text("API key", default="")
    if interactive:
        save_api_key = _prompt_bool("Save API key to local config file (less secure)?", default_yes=False)
    if api_key is not None and str(api_key).strip():
        if save_api_key:
            set_user_config_value("api_key", str(api_key).strip())
        else:
            clear_user_config_value("api_key")
            env_name = str(api_key_env or _default_api_key_env_for_provider(provider)).strip()
            print(
                f"Tip: API key is not stored on disk. Export it to env variable `{env_name}` before running chat."
            )

    set_user_config_value("default_workspace", workspace)

    root = Path(workspace)
    policy_path = ensure_chat_policy_file(root)
    try:
        current_policy = json.loads(policy_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        current_policy = default_chat_policy_payload()
    if not isinstance(current_policy, dict):
        current_policy = default_chat_policy_payload()
    merged_policy = dict(default_chat_policy_payload())
    merged_policy.update({k: v for k, v in current_policy.items() if isinstance(k, str)})

    docker_ok = _docker_is_available()
    if interactive and not docker_ok:
        print("Docker 当前不可用。")
        print(f"建议安装命令: {_docker_install_suggestion()}")
        want_install = _prompt_bool("现在尝试安装 Docker 吗？", default_yes=False)
        if want_install:
            is_root = hasattr(os, "geteuid") and os.geteuid() == 0
            if (not is_root) and shutil.which("sudo") is None:
                print("当前无 root/sudo 权限，无法自动安装 Docker。")
            else:
                ok, detail = _try_install_docker_noninteractive()
                if ok:
                    print("Docker 安装命令已执行。")
                else:
                    print(f"Docker 安装失败: {detail}")
            docker_ok = _docker_is_available()
            if not docker_ok:
                use_host = _prompt_bool("Docker 仍不可用，是否改用当前策略（host-guarded）？", default_yes=True)
                if use_host:
                    merged_policy["sandbox_enabled"] = False
                    merged_policy["allow_host_exec"] = True
        else:
            use_host = _prompt_bool("跳过 Docker，是否改用当前策略（host-guarded）？", default_yes=True)
            if use_host:
                merged_policy["sandbox_enabled"] = False
                merged_policy["allow_host_exec"] = True

    if args.sandbox is not None:
        merged_policy["sandbox_enabled"] = bool(args.sandbox)
    elif interactive:
        merged_policy["sandbox_enabled"] = _prompt_bool(
            "Enable sandbox by default?",
            default_yes=bool(merged_policy.get("sandbox_enabled", True)),
        )
    if merged_policy.get("sandbox_enabled") and not docker_ok and interactive:
        fallback = _prompt_bool(
            "检测到 Docker 仍不可用。是否启用自动回退到 host-guarded？",
            default_yes=True,
        )
        merged_policy["allow_host_exec"] = bool(fallback)
    if args.confirm_high_risk is not None:
        merged_policy["confirm_high_risk"] = bool(args.confirm_high_risk)
    elif interactive:
        merged_policy["confirm_high_risk"] = _prompt_bool(
            "Require high-risk command confirmation?",
            default_yes=bool(merged_policy.get("confirm_high_risk", True)),
        )
    if args.require_write_approval is not None:
        merged_policy["require_write_approval"] = bool(args.require_write_approval)
    elif interactive:
        merged_policy["require_write_approval"] = _prompt_bool(
            "Require write-tier session approval?",
            default_yes=bool(merged_policy.get("require_write_approval", True)),
        )

    policy_errors = validate_chat_policy({k: v for k, v in merged_policy.items() if not str(k).startswith("_")})
    if policy_errors:
        raise RuntimeError("Invalid chat policy in setup: " + "; ".join(policy_errors))
    policy_path.write_text(json.dumps(merged_policy, indent=2, ensure_ascii=False), encoding="utf-8")

    final_cfg = load_user_config()
    final_errors = validate_user_config(final_cfg)
    if final_errors:
        raise RuntimeError("; ".join(final_errors))

    print("Configuration completed.")
    print(f"- default_workspace: {workspace}")
    print(f"- model: {final_cfg.get('model') or '(not set)'}")
    print(f"- api_base: {final_cfg.get('api_base') or '(not set)'}")
    has_key = bool(str(final_cfg.get("api_key") or "").strip())
    print(f"- api_key: {'(saved)' if has_key else '(not set)'}")
    print(f"- chat_policy: {policy_path}")
    preferred_env = str(merged_policy.get("default_conda_env") or "bioinfo")
    env_dir = root / "software" / "miniconda3" / "envs" / preferred_env
    effective_env = preferred_env if env_dir.exists() else "base"
    print(f"- preferred_env: {preferred_env} (effective: {effective_env})")
    print("Conda tip: avoid bare `conda activate <name>` when shell conda points to system anaconda.")
    print(f"- recommended_activate: {_recommended_conda_activate_cmd(root, effective_env)}")
    if has_key:
        print("Next step: run `bioclaw chat`.")
    else:
        print("Next step: set API key via `bioclaw config` or export env var, then run `bioclaw chat`.")
    return 0


def _resolve_workspace_for_policy(workspace_hint: str | None = None) -> Path:
    if workspace_hint:
        return Path(workspace_hint).expanduser().resolve()
    try:
        return workspace_from_value(None)
    except RuntimeError:
        cfg = load_user_config()
        ws = cfg.get("default_workspace")
        if isinstance(ws, str) and ws.strip():
            return Path(ws).expanduser().resolve()
    raise RuntimeError("No workspace available. Set workspace first.")


def _recommended_conda_activate_cmd(workspace: Path, default_env: str) -> str:
    activate_bin = workspace / "software" / "miniconda3" / "bin" / "activate"
    if default_env == "base":
        target_env = workspace / "software" / "miniconda3"
    else:
        target_env = workspace / "software" / "miniconda3" / "envs" / default_env
    return f'source "{activate_bin}" "{target_env}"'


def _parse_profile_kv(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*-\s*([a-zA-Z0-9_]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        out[m.group(1).strip()] = m.group(2).strip()
    return out


def _read_profile_kv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return _parse_profile_kv(path.read_text(encoding="utf-8"))


def _write_identity_profile(path: Path, profile: dict[str, str]) -> None:
    ensure_dir(path.parent)
    lines = [
        "# IDENTITY",
        "",
        "- ai_name: " + profile.get("ai_name", "BioClaw"),
        "- personality: " + profile.get("personality", "专业、简洁、可靠"),
        "- speaking_style: " + profile.get("speaking_style", "先结论后步骤，命令可直接复制"),
        "- boundaries: " + profile.get("boundaries", "仅在 workspace 内操作，关键操作先确认"),
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def _write_user_profile(path: Path, profile: dict[str, str]) -> None:
    ensure_dir(path.parent)
    lines = [
        "# USER",
        "",
        "- name: " + profile.get("name", ""),
        "- role: " + profile.get("role", "student"),
        "- interests: " + profile.get("interests", ""),
        "- background: " + profile.get("background", "编程基础一般"),
        "- preference: " + profile.get("preference", "中文、步骤清晰、少术语"),
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def _config_edit_identity(workspace: Path) -> None:
    path = workspace / IDENTITY_FILE
    cur = _read_profile_kv(path)
    print("编辑 IDENTITY.md（助手身份）")
    ai_name = _prompt_text("AI 名字", default=cur.get("ai_name", "BioClaw"))
    personality = _prompt_text("AI 性格", default=cur.get("personality", "专业、简洁、可靠"))
    style = _prompt_text("回答风格", default=cur.get("speaking_style", "先结论后步骤，命令可直接复制"))
    boundaries = _prompt_text("安全边界说明", default=cur.get("boundaries", "仅在 workspace 内操作，关键操作先确认"))
    _write_identity_profile(
        path,
        {
            "ai_name": ai_name,
            "personality": personality,
            "speaking_style": style,
            "boundaries": boundaries,
        },
    )
    print(f"已更新: {path}")


def _config_edit_user(workspace: Path) -> None:
    path = workspace / USER_FILE
    cur = _read_profile_kv(path)
    print("编辑 USER.md（用户画像）")
    name = _prompt_text("用户姓名", default=cur.get("name", ""))
    role = _prompt_text("角色", default=cur.get("role", "student"))
    interests = _prompt_text("爱好/研究兴趣", default=cur.get("interests", ""))
    background = _prompt_text("编程背景", default=cur.get("background", "编程基础一般"))
    preference = _prompt_text("沟通偏好", default=cur.get("preference", "中文、步骤清晰、少术语"))
    _write_user_profile(
        path,
        {
            "name": name,
            "role": role,
            "interests": interests,
            "background": background,
            "preference": preference,
        },
    )
    print(f"已更新: {path}")


def cmd_config_hub(
    args: argparse.Namespace,
    *,
    config_setup_func: Callable[[argparse.Namespace], int],
    config_workspace_set_func: Callable[[argparse.Namespace], int],
    config_set_func: Callable[[argparse.Namespace], int],
    config_show_func: Callable[[argparse.Namespace], int],
    chat_policy_profile_func: Callable[[argparse.Namespace], int],
) -> int:
    if not sys.stdin.isatty():
        print("Use `bioclaw config setup --no-prompt ...` or `bioclaw config --help` in non-interactive mode.")
        return 1

    while True:
        cfg = load_user_config()
        ws = cfg.get("default_workspace") or "(not set)"
        model = cfg.get("model") or "(not set)"
        api_base = cfg.get("api_base") or "(not set)"
        has_key = bool(str(cfg.get("api_key") or "").strip())

        print("")
        print("bioclaw config center")
        print(f"workspace: {ws}")
        print(f"model: {model}")
        print(f"api_base: {api_base}")
        print(f"api_key: {'(saved)' if has_key else '(not set)'}")
        print("")
        print("1) Setup wizard (recommended)")
        print("2) Set workspace")
        print("3) Set provider + model (auto API base)")
        print("4) Set API base (manual override)")
        print("5) Set API key")
        print("6) Security toggles (sandbox/risk/write approval)")
        print("7) Docker mode switch (hybrid/docker/host)")
        print("8) Validate config")
        print("9) Show config JSON")
        print("10) Edit USER profile (USER.md)")
        print("11) Edit AI identity (IDENTITY.md)")
        print("0) Finish")
        choice = input("Choose an option: ").strip()

        if choice == "0":
            print("Done.")
            return 0
        if choice == "1":
            setup_args = argparse.Namespace(
                workspace=None,
                init_if_missing=False,
                provider=None,
                kimi_region=None,
                model=None,
                api_base=None,
                api_key=None,
                save_api_key=False,
                api_key_env=None,
                sandbox=None,
                confirm_high_risk=None,
                require_write_approval=None,
                no_prompt=False,
            )
            config_setup_func(setup_args)
            continue
        if choice == "2":
            raw = _prompt_text("Workspace path (AI full-control folder)", default=str(cfg.get("default_workspace") or Path.cwd()))
            set_args = argparse.Namespace(path=raw, init_if_missing=True)
            config_workspace_set_func(set_args)
            continue
        if choice == "3":
            existing_model = str(cfg.get("model") or "").strip()
            guessed_provider = _infer_provider_from_model(existing_model or None)
            provider = _prompt_provider_choice(guessed_provider or "openai")
            default_model = existing_model or _default_model_for_provider(provider)
            model = _prompt_model_choice(default_model=default_model, provider=provider)
            print(f"Selected provider: {provider}")
            print(f"Selected model: {model}")
            config_set_func(argparse.Namespace(key="model", value=model))
            guessed_base = _default_api_base_for_provider(provider)
            print(f"Suggested API base: {guessed_base}")
            keep_base = _prompt_bool(f"Also set API base to provider default ({guessed_base})?", default_yes=True)
            if keep_base:
                config_set_func(argparse.Namespace(key="api_base", value=guessed_base))
            env_default = _default_api_key_env_for_provider(provider)
            print(f"Suggested API key env: {env_default}")
            keep_env = _prompt_bool(f"Also set API key env to {env_default}?", default_yes=True)
            if keep_env:
                config_set_func(argparse.Namespace(key="api_key_env", value=env_default))
            continue
        if choice == "4":
            val = _prompt_text("API base URL", default=str(cfg.get("api_base") or "https://api.openai.com/v1"))
            config_set_func(argparse.Namespace(key="api_base", value=val))
            continue
        if choice == "5":
            val = _prompt_text("API key")
            config_set_func(argparse.Namespace(key="api_key", value=val))
            continue
        if choice == "6":
            workspace = _resolve_workspace_for_policy(None)
            policy_path = ensure_chat_policy_file(workspace)
            current = json.loads(policy_path.read_text(encoding="utf-8"))
            if not isinstance(current, dict):
                current = default_chat_policy_payload()
            base = dict(default_chat_policy_payload())
            base.update(current)
            base["sandbox_enabled"] = _prompt_bool(
                "Enable sandbox by default?",
                default_yes=bool(base.get("sandbox_enabled", True)),
            )
            base["confirm_high_risk"] = _prompt_bool(
                "Require high-risk confirmation?",
                default_yes=bool(base.get("confirm_high_risk", True)),
            )
            base["require_write_approval"] = _prompt_bool(
                "Require write-tier session approval?",
                default_yes=bool(base.get("require_write_approval", True)),
            )
            errors = validate_chat_policy({k: v for k, v in base.items() if not str(k).startswith("_")})
            if errors:
                raise RuntimeError("Invalid policy update: " + "; ".join(errors))
            policy_path.write_text(json.dumps(base, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Updated security policy: {policy_path}")
            continue
        if choice == "7":
            workspace = _resolve_workspace_for_policy(None)
            print("选择 Docker 模式：")
            print("1) hybrid  (Docker优先，失败回退host)")
            print("2) docker  (仅Docker，不回退)")
            print("3) host    (仅host-guarded)")
            mode = input("Select [1/2/3]: ").strip()
            mapping = {"1": "hybrid", "2": "docker", "3": "host"}
            profile = mapping.get(mode, "")
            if not profile:
                print("Invalid selection.")
                continue
            chat_policy_profile_func(argparse.Namespace(workspace=str(workspace), profile=profile))
            continue
        if choice == "8":
            ucfg = load_user_config()
            uerrs = validate_user_config(ucfg)
            if uerrs:
                print("User config errors:")
                for item in uerrs:
                    print(f"- {item}")
            else:
                print("User config: OK")
            try:
                workspace = _resolve_workspace_for_policy(None)
                perrs = validate_chat_policy(load_chat_policy_file(workspace))
                if perrs:
                    print("Chat policy errors:")
                    for item in perrs:
                        print(f"- {item}")
                else:
                    print(f"Chat policy: OK ({chat_policy_path(workspace)})")
            except RuntimeError as exc:
                print(f"Chat policy: skipped ({exc})")
            continue
        if choice == "9":
            config_show_func(argparse.Namespace(effective_workspace=False, workspace=None))
            continue
        if choice == "10":
            workspace = _resolve_workspace_for_policy(None)
            _config_edit_user(workspace)
            continue
        if choice == "11":
            workspace = _resolve_workspace_for_policy(None)
            _config_edit_identity(workspace)
            continue
        print("Unknown option. Choose 0-11.")
