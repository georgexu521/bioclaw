import json
from pathlib import Path

from bioclaw_app.core.executor import run_command_capture


def test_run_command_capture_records_outputs_and_audit(workspace_root: Path) -> None:
    result = run_command_capture(
        workspace_root=workspace_root,
        command="echo bioclaw-test",
        timeout_sec=5,
        cpu_seconds=2,
        memory_mb=256,
        project="demo",
        action="exec",
    )

    assert result["exit_code"] == 0
    assert result["status"] == "success"
    assert "bioclaw-test" in result["stdout"]

    audit_file = workspace_root / ".bioclaw" / "audit" / "audit.jsonl"
    assert audit_file.exists()
    last_line = audit_file.read_text(encoding="utf-8").strip().splitlines()[-1]
    entry = json.loads(last_line)
    assert entry["action"] == "exec"
    assert entry["status"] == "success"

    daily_dir = workspace_root / "memory" / "daily"
    daily_files = list(daily_dir.glob("*.md"))
    assert daily_files, "daily memory should be appended after command execution"

