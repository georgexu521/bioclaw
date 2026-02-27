import argparse
import os
import sys

from bioclaw_app.cli.chat_policy import cmd_chat_policy_profile, register_chat_policy_parser
from bioclaw_app.cli.chat import register_chat_parser
import bioclaw_app.cli.config as config_cli
from bioclaw_app.cli.config_parser import register_config_parser
from bioclaw_app.cli.daemon import register_daemon_parser
from bioclaw_app.cli.doctor import register_doctor_parser
from bioclaw_app.cli.heartbeat import register_heartbeat_parser
import bioclaw_app.cli.init_exec as init_exec_cli
from bioclaw_app.cli.init_exec import register_init_exec_parsers
from bioclaw_app.cli.memory_cli import register_memory_parsers
from bioclaw_app.cli.pipeline import register_run_parser
from bioclaw_app.cli.skill import register_skill_parser
from bioclaw_app.cli.wizard import register_wizard_parser


def cmd_init(args: argparse.Namespace) -> int:
    return init_exec_cli.cmd_init(args)


def cmd_exec(args: argparse.Namespace) -> int:
    return init_exec_cli.cmd_exec(args)


def cmd_config_show(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_show(args)


def cmd_config_get(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_get(args)


def cmd_config_set(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_set(args)


def cmd_config_unset(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_unset(args)


def cmd_config_workspace_show(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_workspace_show(args)


def cmd_config_workspace_set(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_workspace_set(args, init_func=cmd_init)


def cmd_config_workspace_clear(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_workspace_clear(args)


def cmd_config_migrate_conda_envs(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_migrate_conda_envs(args)


def _is_valid_http_url(value: str | None) -> bool:
    return config_cli._is_valid_http_url(value)


def _infer_provider_from_model(model: str | None) -> str:
    return config_cli._infer_provider_from_model(model)


def _default_api_base_for_provider(provider: str) -> str:
    return config_cli._default_api_base_for_provider(provider)


def _default_model_for_provider(provider: str) -> str:
    return config_cli._default_model_for_provider(provider)


def _prompt_kimi_region(default_region: str) -> str:
    return config_cli._prompt_kimi_region(default_region)


def _prompt_provider_choice(default_provider: str) -> str:
    return config_cli._prompt_provider_choice(default_provider)


def _prompt_model_choice(default_model: str, provider: str | None = None) -> str:
    return config_cli._prompt_model_choice(default_model, provider=provider)


def cmd_config_setup(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_setup(args, init_func=cmd_init)


def cmd_config_hub(args: argparse.Namespace) -> int:
    return config_cli.cmd_config_hub(
        args,
        config_setup_func=cmd_config_setup,
        config_workspace_set_func=cmd_config_workspace_set,
        config_set_func=cmd_config_set,
        config_show_func=cmd_config_show,
        chat_policy_profile_func=cmd_chat_policy_profile,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bioclaw",
        description="Bioinformatics workspace-constrained agent CLI",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    register_init_exec_parsers(sub)

    register_doctor_parser(sub)

    register_run_parser(sub)
    register_wizard_parser(sub)

    register_memory_parsers(sub)

    register_skill_parser(sub)

    register_daemon_parser(sub)

    register_heartbeat_parser(sub)

    register_chat_parser(sub)

    register_chat_policy_parser(sub)

    register_config_parser(
        sub,
        cmd_config_hub=cmd_config_hub,
        cmd_config_show=cmd_config_show,
        cmd_config_get=cmd_config_get,
        cmd_config_set=cmd_config_set,
        cmd_config_unset=cmd_config_unset,
        cmd_config_setup=cmd_config_setup,
        cmd_config_workspace_show=cmd_config_workspace_show,
        cmd_config_workspace_set=cmd_config_workspace_set,
        cmd_config_workspace_clear=cmd_config_workspace_clear,
        cmd_config_migrate_conda_envs=cmd_config_migrate_conda_envs,
    )

    return parser


def _config_missing_for_quickstart() -> tuple[bool, list[str]]:
    cfg = config_cli.load_user_config()

    missing: list[str] = []
    for key in ("default_workspace", "model", "api_base"):
        value = cfg.get(key)
        if not isinstance(value, str) or not value.strip():
            missing.append(key)

    api_key = cfg.get("api_key")
    if not (isinstance(api_key, str) and api_key.strip()):
        key_env = cfg.get("api_key_env")
        env_name = str(key_env).strip() if isinstance(key_env, str) and key_env.strip() else "OPENAI_API_KEY"
        if not os.getenv(env_name):
            missing.append("api_key")

    return bool(missing), missing


def _default_argv_when_empty() -> list[str]:
    missing_config, missing_keys = _config_missing_for_quickstart()
    if not missing_config:
        return ["chat"]
    if not sys.stdin.isatty():
        return ["chat"]
    missing_text = ", ".join(missing_keys)
    print(f"检测到首次配置未完成（{missing_text}），将进入一键 setup。")
    return ["config", "setup"]


def main() -> int:
    parser = build_parser()
    argv = sys.argv[1:]
    # Student-friendly default:
    # - configured user: `bioclaw` -> `chat`
    # - first-time user (TTY): `bioclaw` -> `config setup`
    if not argv:
        argv = _default_argv_when_empty()
    # Backward-compatible alias: `bioclaw chat policy ...` -> `bioclaw chat-policy ...`
    if len(argv) >= 2 and argv[0] == "chat" and argv[1] == "policy":
        argv = ["chat-policy", *argv[2:]]
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
