import argparse
from collections.abc import Callable


def register_config_parser(
    subparsers: argparse._SubParsersAction,
    *,
    cmd_config_hub: Callable[[argparse.Namespace], int],
    cmd_config_show: Callable[[argparse.Namespace], int],
    cmd_config_get: Callable[[argparse.Namespace], int],
    cmd_config_set: Callable[[argparse.Namespace], int],
    cmd_config_unset: Callable[[argparse.Namespace], int],
    cmd_config_setup: Callable[[argparse.Namespace], int],
    cmd_config_workspace_show: Callable[[argparse.Namespace], int],
    cmd_config_workspace_set: Callable[[argparse.Namespace], int],
    cmd_config_workspace_clear: Callable[[argparse.Namespace], int],
    cmd_config_migrate_conda_envs: Callable[[argparse.Namespace], int],
) -> None:
    confp = subparsers.add_parser("config", help="Manage global bioclaw user config")
    confp.set_defaults(func=cmd_config_hub)
    confsub = confp.add_subparsers(dest="config_cmd", required=False)

    confshow = confsub.add_parser("show", help="Show user config")
    confshow.add_argument("--effective-workspace", action="store_true", help="Print resolved workspace and exit")
    confshow.add_argument("--workspace", help="Workspace hint for effective resolution")
    confshow.set_defaults(func=cmd_config_show)

    confget = confsub.add_parser("get", help="Get one user config key")
    confget.add_argument("key", choices=["default_workspace", "model", "api_base", "api_key", "api_key_env"])
    confget.set_defaults(func=cmd_config_get)

    confset = confsub.add_parser("set", help="Set one user config key")
    confset.add_argument("key", choices=["default_workspace", "model", "api_base", "api_key", "api_key_env"])
    confset.add_argument("value")
    confset.set_defaults(func=cmd_config_set)

    confunset = confsub.add_parser("unset", help="Unset one user config key")
    confunset.add_argument("key", choices=["default_workspace", "model", "api_base", "api_key", "api_key_env"])
    confunset.set_defaults(func=cmd_config_unset)

    confsetup = confsub.add_parser("setup", help="Interactive one-stop setup (recommended for beginners)")
    confsetup.add_argument("--workspace", help="Workspace path (AI full-control folder)")
    confsetup.add_argument("--init-if-missing", action="store_true", help="Initialize workspace automatically if missing")
    confsetup.add_argument("--provider", help="LLM provider name (openai/gemini/claude/deepseek/minimax/zhipu/kimi)")
    confsetup.add_argument(
        "--kimi-region",
        choices=["cn", "global"],
        help="Kimi endpoint region: cn (moonshot.cn) or global (moonshot.ai)",
    )
    confsetup.add_argument("--model", help="Default model")
    confsetup.add_argument("--api-base", help="Default API base URL")
    confsetup.add_argument("--api-key", help="Default API key")
    confsetup.add_argument("--save-api-key", action="store_true", help="Persist API key into local config file")
    confsetup.add_argument("--api-key-env", help="Default API key env var name")
    confsetup.add_argument("--sandbox", action=argparse.BooleanOptionalAction, default=None, help="Default sandbox enabled")
    confsetup.add_argument(
        "--confirm-high-risk",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Default high-risk command confirmation",
    )
    confsetup.add_argument(
        "--require-write-approval",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Default write-tier session approval",
    )
    confsetup.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    confsetup.set_defaults(func=cmd_config_setup)

    cws = confsub.add_parser("workspace", help="Manage default workspace")
    cwssub = cws.add_subparsers(dest="config_workspace_cmd", required=True)

    cwsshow = cwssub.add_parser("show", help="Show default workspace")
    cwsshow.set_defaults(func=cmd_config_workspace_show)

    cwsset = cwssub.add_parser("set", help="Set default workspace")
    cwsset.add_argument("path", help="Workspace path")
    cwsset.add_argument("--init-if-missing", action="store_true", help="Initialize workspace if missing")
    cwsset.set_defaults(func=cmd_config_workspace_set)

    cwsclear = cwssub.add_parser("clear", help="Clear default workspace")
    cwsclear.set_defaults(func=cmd_config_workspace_clear)

    confmig = confsub.add_parser(
        "migrate-conda-envs",
        help="Migrate legacy envs from .bioclaw/conda/envs to software/miniconda3/envs",
    )
    confmig.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    confmig.add_argument("--dry-run", action="store_true", help="Preview migration plan only")
    confmig.add_argument("--overwrite", action="store_true", help="Overwrite existing target env directories")
    confmig.add_argument("--cleanup-old", action="store_true", help="Delete legacy env dirs after successful clone")
    confmig.set_defaults(func=cmd_config_migrate_conda_envs)
