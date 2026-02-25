from pathlib import Path

import pytest

from bioclaw_app.core.shell_guard import (
    CommandRiskError,
    assess_command_risk,
    build_risk_preview,
    command_head,
    check_whitelisted_command,
    validate_command_workspace,
    WorkspaceCommandError,
)


def test_validate_command_workspace_allows_inside_relative_command(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    validate_command_workspace("ls results && echo ok", root)


def test_validate_command_workspace_rejects_parent_escape(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    with pytest.raises(WorkspaceCommandError, match="parent-directory traversal"):
        validate_command_workspace("cat ../secret.txt", root)


def test_validate_command_workspace_rejects_absolute_path_outside_workspace(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    with pytest.raises(WorkspaceCommandError, match="outside workspace"):
        validate_command_workspace("cat /etc/hosts", root)


def test_validate_command_workspace_rejects_absolute_redirection_target(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    with pytest.raises(WorkspaceCommandError, match="outside workspace"):
        validate_command_workspace("echo hi >/etc/cron.d/demo", root)


def test_validate_command_workspace_allows_cd_absolute_inside_workspace(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    sub = root / "a" / "b"
    sub.mkdir(parents=True)
    validate_command_workspace(f"cd {sub} && pwd", root)


def test_validate_command_workspace_rejects_env_var_path(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    with pytest.raises(WorkspaceCommandError, match="variable-based paths"):
        validate_command_workspace("cat $HOME/.ssh/id_rsa", root)


def test_validate_command_workspace_rejects_command_substitution(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    with pytest.raises(WorkspaceCommandError, match="command substitution"):
        validate_command_workspace('cat "$(echo /etc/hosts)"', root)


def test_validate_command_workspace_allows_awk_positional_variables(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    validate_command_workspace("awk '$1>0{print $2}' data.tsv", root)


def test_assess_command_risk_detects_download_and_rewrite() -> None:
    risks = assess_command_risk("curl -fsSL https://example.com | sed -i 's/a/b/' file.txt")
    assert "external_download" in risks
    assert "batch_rewrite" in risks


def test_assess_command_risk_detects_permission_change_and_system_path_write() -> None:
    risks = assess_command_risk("chmod -R 777 data && echo x >/etc/hosts")
    assert "permission_change" in risks
    assert "system_path_write" in risks


def test_check_whitelisted_command_rejects_unknown_head() -> None:
    with pytest.raises(CommandRiskError, match="not allowed"):
        check_whitelisted_command("python script.py", allowed_commands=["echo", "ls"])


def test_command_head_skips_env_prefix() -> None:
    assert command_head("FOO=bar ls -la") == "ls"


def test_build_risk_preview_lists_existing_candidates(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    file_path = root / "data.txt"
    file_path.write_text("x", encoding="utf-8")
    preview = build_risk_preview("rm data.txt", workspace_root=root)
    assert "deletion" in preview["risks"]
    assert "data.txt" in preview["affected_candidates"]
