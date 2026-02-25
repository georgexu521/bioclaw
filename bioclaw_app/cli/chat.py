import argparse

from bioclaw_app.core.chat_agent import run_chat


def register_chat_parser(subparsers: argparse._SubParsersAction) -> None:
    chatp = subparsers.add_parser("chat", help="Interactive chat agent with tool use")
    chatp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    chatp.add_argument("--project", help="Project name for memory context")
    chatp.add_argument("--model", help="LLM model name (fallback: user config or gpt-4.1-mini)")
    chatp.add_argument("--api-base", help="LLM API base URL (fallback: user config or OpenAI default)")
    chatp.add_argument("--api-key", help="API key (fallback: user config, then env var)")
    chatp.add_argument("--api-key-env", help="API key env var (fallback: user config or OPENAI_API_KEY)")
    chatp.add_argument("--api-timeout-sec", type=int, default=120, help="LLM API timeout")
    chatp.add_argument("--max-tool-rounds", type=int, default=8, help="Max assistant/tool loop rounds per turn")
    chatp.add_argument(
        "--max-auto-continue",
        type=int,
        default=4,
        help="Max times to auto-continue when assistant says it will keep checking/running",
    )
    chatp.add_argument("--temperature", type=float, default=0.2, help="Model sampling temperature")
    chatp.add_argument("--message", help="Single-turn message (non-interactive mode)")
    chatp.add_argument(
        "--sandbox",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable Docker sandbox for terminal tool execution",
    )
    chatp.add_argument("--sandbox-mode", choices=["all"], default=None, help="Sandbox mode policy")
    chatp.add_argument("--sandbox-image", default=None, help="Docker image used for sandbox execution")
    chatp.add_argument("--sandbox-network", choices=["none", "bridge"], default=None, help="Docker network mode")
    chatp.add_argument("--allow-host-exec", action="store_true", help="Allow host execution when sandbox is disabled")
    chatp.add_argument(
        "--confirm-high-risk",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Require human confirmation for high-risk commands",
    )
    chatp.add_argument(
        "--auto-daily-memory",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto append each chat turn into daily memory markdown",
    )
    chatp.add_argument(
        "--auto-longterm-memory",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto store durable user preferences into MEMORY.md by heuristic",
    )
    chatp.add_argument(
        "--auto-project-memory",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto append meaningful turns into memory/projects/<project>.md when --project is set",
    )
    chatp.add_argument(
        "--auto-report-update",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto append each chat turn into reports/今日工作报告_YYYY-MM-DD.md",
    )
    chatp.set_defaults(func=run_chat)
