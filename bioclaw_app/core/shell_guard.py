import os
import re
import shlex
from pathlib import Path
from typing import Any


class WorkspaceCommandError(RuntimeError):
    pass


class CommandRiskError(RuntimeError):
    pass


def _is_inside_root(workspace_root: Path, candidate: Path) -> bool:
    root = workspace_root.resolve()
    target = candidate.resolve()
    return os.path.commonpath([str(root), str(target)]) == str(root)


def validate_command_workspace(command: str, workspace_root: Path) -> None:
    """
    Best-effort guard that blocks obvious attempts to access paths outside workspace.

    This is an application-level policy layer (not an OS sandbox).
    """
    if re.search(r"(^|[;&|])\s*cd\s+(\.\.|~)", command):
        raise WorkspaceCommandError("Command rejected: `cd` to outside-workspace location is not allowed.")
    if "../" in command or command.strip() == "..":
        raise WorkspaceCommandError("Command rejected: parent-directory traversal (`..`) is not allowed.")
    if "~/" in command:
        raise WorkspaceCommandError("Command rejected: home-directory paths (`~/`) are not allowed.")
    if "$(" in command or "`" in command:
        raise WorkspaceCommandError("Command rejected: command substitution is not allowed.")

    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as exc:
        raise WorkspaceCommandError(f"Invalid shell command syntax: {exc}") from exc

    for token in tokens:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", token):
            # Environment variable assignment prefix, e.g. FOO=/path cmd
            continue

        path_token = token
        redir_match = re.match(r"^(?:\d+)?(?:>>?|<)(.+)$", token)
        if redir_match:
            path_token = redir_match.group(1)
        elif "=" in token:
            # Option-like token containing a path, e.g. --output=/abs/path
            _, rhs = token.split("=", 1)
            if rhs:
                path_token = rhs

        if token in {"..", "../", "~"}:
            raise WorkspaceCommandError("Command rejected: path token escapes workspace.")
        if "/../" in path_token or path_token.startswith("../") or path_token.endswith("/.."):
            raise WorkspaceCommandError("Command rejected: parent-directory traversal is not allowed.")
        if path_token.startswith("$") and not re.match(r"^\$[0-9]+", path_token):
            raise WorkspaceCommandError("Command rejected: variable-based paths are not allowed.")
        if path_token.startswith("${"):
            raise WorkspaceCommandError("Command rejected: variable-based paths are not allowed.")
        if "$" in path_token and "/" in path_token:
            raise WorkspaceCommandError("Command rejected: variable-expanded paths are not allowed.")
        if path_token.startswith("~"):
            raise WorkspaceCommandError("Command rejected: home-directory expansion is not allowed.")
        if path_token.startswith("/"):
            candidate = Path(path_token)
            if not _is_inside_root(workspace_root, candidate):
                raise WorkspaceCommandError(
                    f"Command rejected: absolute path outside workspace is not allowed: {path_token}"
                )


def assess_command_risk(command: str) -> list[str]:
    risks: list[str] = []
    checks = [
        (r"(^|\s)rm\s+(-[^\n\r]*\s+)?", "deletion"),
        (r"(^|\s)find\s+.+-delete(\s|$)", "deletion"),
        (r"(^|\s)chmod\s+-R(\s|$)", "permission_change"),
        (r"(^|\s)chown\s+-R(\s|$)", "permission_change"),
        (r"(^|\s)sed\s+-i(\s|$)", "batch_rewrite"),
        (r"(^|\s)perl\s+-pi(\s|$)", "batch_rewrite"),
        (r"(^|\s)awk\s+.+>\s*.+", "batch_rewrite"),
        (r"(?:^|\s)(?:\d+)?(?:>>?|<)\s*/", "system_path_write"),
        (r"(^|\s)tee\s+(-a\s+)?/", "system_path_write"),
        (r"(^|\s)(curl|wget|aria2c)\s+", "external_download"),
        (r"(^|\s)git\s+clone(\s|$)", "external_download"),
    ]
    for pattern, label in checks:
        if re.search(pattern, command):
            risks.append(label)
    deduped = []
    for item in risks:
        if item not in deduped:
            deduped.append(item)
    return deduped


def command_head(command: str) -> str:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as exc:
        raise CommandRiskError(f"Invalid shell command syntax: {exc}") from exc
    if not tokens:
        raise CommandRiskError("Empty command is not allowed.")

    i = 0
    while i < len(tokens) and "=" in tokens[i] and not tokens[i].startswith("-"):
        lhs = tokens[i].split("=", 1)[0]
        if lhs and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", lhs):
            i += 1
            continue
        break
    if i >= len(tokens):
        raise CommandRiskError("Command must include an executable token.")

    return tokens[i]


def check_whitelisted_command(command: str, allowed_commands: list[str]) -> str:
    head = command_head(command)
    if head not in allowed_commands:
        allowed = ", ".join(sorted(allowed_commands))
        raise CommandRiskError(f"Command `{head}` is not allowed by sandbox whitelist: {allowed}")
    return head


def _candidate_paths_from_tokens(command: str, workspace_root: Path) -> list[Path]:
    separators = {"|", "||", "&&", ";", ">", ">>", "<"}
    command_words = {
        "bash",
        "sh",
        "rm",
        "find",
        "sed",
        "perl",
        "awk",
        "curl",
        "wget",
        "git",
        "clone",
    }
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return []

    out: list[Path] = []
    for token in tokens:
        if not token or token in separators or token in command_words:
            continue
        if token.startswith("-") or token.startswith("$"):
            continue
        if "://" in token:
            continue
        if "=" in token and "/" not in token and "." not in token:
            continue

        if token.startswith("/"):
            candidate = Path(token)
        else:
            candidate = workspace_root / token

        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if os.path.commonpath([str(workspace_root.resolve()), str(resolved)]) != str(workspace_root.resolve()):
            continue
        out.append(resolved)
    return out


def build_risk_preview(command: str, workspace_root: Path, max_items: int = 20) -> dict[str, Any]:
    risks = assess_command_risk(command)
    candidate_paths = _candidate_paths_from_tokens(command, workspace_root)
    affected: list[str] = []

    for candidate in candidate_paths:
        raw = str(candidate)
        if "*" in raw or "?" in raw:
            rel_pattern = str(candidate.relative_to(workspace_root))
            for matched in workspace_root.glob(rel_pattern):
                if matched.exists():
                    affected.append(str(matched.relative_to(workspace_root)))
                    if len(affected) >= max_items:
                        break
            if len(affected) >= max_items:
                break
            continue
        if candidate.exists():
            affected.append(str(candidate.relative_to(workspace_root)))
            if len(affected) >= max_items:
                break

    notes: list[str] = []
    if "external_download" in risks:
        notes.append("This command may fetch content from external sources.")
    if "deletion" in risks:
        notes.append("This command may delete files.")
    if "batch_rewrite" in risks:
        notes.append("This command may rewrite many files in-place.")
    if "permission_change" in risks:
        notes.append("This command may recursively change file permissions/ownership.")
    if "system_path_write" in risks:
        notes.append("This command may write to absolute system paths.")
    return {
        "risks": risks,
        "affected_candidates": affected,
        "truncated": len(affected) >= max_items,
        "notes": notes,
    }
