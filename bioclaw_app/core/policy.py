import re
from typing import Any


DEFAULT_DENIED_PATTERNS = [
    r"(^|\s)rm\s+-rf(\s|$)",
    r"(^|\s)chmod\s+-R(\s|$)",
    r"(^|\s)chown\s+-R(\s|$)",
    r"(^|\s)mkfs(\s|$)",
    r"(^|\s)dd\s+if=",
    r"(^|\s)sudo(\s|$)",
    r"(^|\s)shutdown(\s|$)",
    r"(^|\s)reboot(\s|$)",
]


def validate_exec_command(command: str, config: dict[str, Any]) -> None:
    policy = config.get("execution_policy", {})
    enforce = bool(policy.get("enforce_safe_exec", True))
    if not enforce:
        return
    patterns = policy.get("denied_patterns") or DEFAULT_DENIED_PATTERNS
    for pattern in patterns:
        if re.search(pattern, command):
            raise RuntimeError(f"Command rejected by execution policy: matched `{pattern}`")
