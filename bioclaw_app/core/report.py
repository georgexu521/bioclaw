import json
import re
from pathlib import Path
from typing import Any

from .constants import AUDIT_FILE, CONFIG_DIR, RUNS_DIR
from .time_utils import now_iso, today_date
from .workspace import ensure_dir


def _load_audit_rows(workspace_root: Path) -> list[dict[str, Any]]:
    path = workspace_root / CONFIG_DIR / AUDIT_FILE
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _load_run_rows(workspace_root: Path) -> list[tuple[Path, dict[str, Any]]]:
    runs_dir = workspace_root / CONFIG_DIR / RUNS_DIR
    if not runs_dir.exists():
        return []
    rows: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(runs_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        rows.append((path, data))
    return rows


def _status_by_run_meta(audit_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in audit_rows:
        run_meta = row.get("run_meta")
        if not run_meta:
            continue
        out[str(run_meta)] = row
    return out


def _guess_advice(tool_versions: dict[str, Any]) -> list[str]:
    adv: list[str] = []
    for tool, version in tool_versions.items():
        if str(version).lower() == "unknown":
            adv.append(f"Install or add `{tool}` to PATH.")
    return adv


def build_pipeline_report(
    workspace_root: Path,
    project: str | None = None,
    limit: int = 20,
) -> str:
    run_rows = _load_run_rows(workspace_root)
    audit_rows = _load_audit_rows(workspace_root)
    audit_map = _status_by_run_meta(audit_rows)

    # newest first
    run_rows = list(reversed(run_rows))
    if project:
        run_rows = [(p, d) for (p, d) in run_rows if d.get("project") == project]
    if limit > 0:
        run_rows = run_rows[:limit]

    lines: list[str] = []
    lines.append("# BioClaw Pipeline Report")
    lines.append("")
    lines.append(f"- Generated: {now_iso()}")
    lines.append(f"- Workspace: {workspace_root}")
    if project:
        lines.append(f"- Project: {project}")
    lines.append(f"- Runs included: {len(run_rows)}")
    lines.append("")

    if not run_rows:
        lines.append("No run metadata found.")
        return "\n".join(lines) + "\n"

    pass_count = 0
    fail_count = 0
    unknown_count = 0

    lines.append("## Run Summary")
    lines.append("")
    for path, data in run_rows:
        audit = audit_map.get(str(path))
        status = audit.get("status") if audit else "unknown"
        exit_code = audit.get("exit_code") if audit else "unknown"
        pipeline = data.get("pipeline", "unknown")
        ts = data.get("ts", "unknown")
        if status == "success":
            pass_count += 1
        elif status in ("failed", "timeout", "canceled"):
            fail_count += 1
        else:
            unknown_count += 1
        lines.append(f"- `{ts}` | `{pipeline}` | status={status} | exit={exit_code}")
    lines.append("")
    lines.append(f"- PASS: {pass_count}")
    lines.append(f"- FAIL: {fail_count}")
    lines.append(f"- UNKNOWN: {unknown_count}")
    lines.append("")

    lines.append("## Run Details")
    lines.append("")
    for path, data in run_rows:
        audit = audit_map.get(str(path))
        status = audit.get("status") if audit else "unknown"
        exit_code = audit.get("exit_code") if audit else "unknown"
        pipeline = data.get("pipeline", "unknown")
        lines.append(f"### {pipeline} | {data.get('ts', 'unknown')}")
        lines.append(f"- status: {status}")
        lines.append(f"- exit_code: {exit_code}")
        lines.append(f"- metadata: `{path}`")
        params = data.get("params", {})
        if isinstance(params, dict) and params:
            lines.append("- params:")
            for k, v in params.items():
                lines.append(f"  - {k}: `{v}`")
        cmd = data.get("command")
        if cmd:
            lines.append(f"- command: `{cmd}`")
        advice = _guess_advice(data.get("tool_versions", {}))
        if status != "success" and advice:
            lines.append("- suggested_fixes:")
            for item in advice:
                lines.append(f"  - {item}")
        lines.append("")

    return "\n".join(lines) + "\n"


def write_pipeline_report(content: str, output_path: Path) -> None:
    ensure_dir(output_path.parent)
    output_path.write_text(content, encoding="utf-8")


def daily_report_path(workspace_root: Path, day: str | None = None) -> Path:
    report_day = day or today_date()
    return workspace_root / "reports" / f"今日工作报告_{report_day}.md"


def cleanup_legacy_daily_report_aliases(workspace_root: Path, day: str | None = None) -> None:
    report_day = (day or today_date()).replace("-", "")
    reports_dir = workspace_root / "reports"
    for legacy in (reports_dir / "latest.md", reports_dir / f"{report_day}.md"):
        try:
            if legacy.exists():
                legacy.unlink()
        except OSError:
            continue


def _one_line(text: str, max_chars: int) -> str:
    compact = re.sub(r"\s+", " ", (text or "").strip())
    if len(compact) <= max_chars:
        return compact
    return compact[: max(20, max_chars - 3)] + "..."


def append_chat_turn_report(
    workspace_root: Path,
    user_text: str,
    assistant_text: str,
    project: str | None,
    tool_called: bool,
    tool_error: bool,
    max_user_chars: int = 220,
    max_assistant_chars: int = 420,
) -> Path:
    path = daily_report_path(workspace_root)
    ensure_dir(path.parent)

    if not path.exists():
        path.write_text(
            "\n".join(
                [
                    "# 今日工作报告",
                    "",
                    f"- Date: {today_date()}",
                    f"- Workspace: {workspace_root}",
                    "",
                    "## Chat Timeline",
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

    project_label = project if (project and project.strip()) else "none"
    user_line = _one_line(user_text, max_user_chars)
    assistant_line = _one_line(assistant_text, max_assistant_chars)
    if not assistant_line:
        assistant_line = "(no assistant output)"

    block = "\n".join(
        [
            f"### {now_iso()}",
            f"- project: {project_label}",
            f"- tool_called: {'yes' if tool_called else 'no'}",
            f"- tool_error: {'yes' if tool_error else 'no'}",
            f"- user: {user_line}",
            f"- assistant: {assistant_line}",
            "",
        ]
    )
    with path.open("a", encoding="utf-8") as fh:
        fh.write(block)

    cleanup_legacy_daily_report_aliases(workspace_root)
    return path
