from pathlib import Path

import pytest

from bioclaw_app.core.chat_agent import (
    _build_host_env_for_command,
    _chat_config,
    _cleanup_install_artifacts,
    _execute_tool,
    _maybe_prompt_session_project,
    _sandbox_failure_reason,
    _needs_autocontinue,
)
from bioclaw_app.core.constants import CHAT_POLICY_FILE, CONFIG_DIR


def _run_tool(name: str, args: dict, workspace_root: Path, config: dict, project: str | None):
    return _execute_tool(
        name=name,
        args=args,
        workspace_root=workspace_root,
        config=config,
        project=project,
        interactive=False,
        sandbox_enabled=False,
        sandbox_mode="all",
        allow_host_exec=True,
        sandbox_image="python:3.11-slim",
        sandbox_network="none",
        allowed_read_commands=["echo", "cat", "python3", "ls"],
        allowed_write_commands=[],
        enforce_command_whitelist=False,
        require_write_approval=True,
        confirm_high_risk=False,
        session_state={"write_approved": False},
        input_reader=lambda _: "n",
    )


def test_write_and_read_file_tool_roundtrip(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }

    wrote = _run_tool("write_file", {"path": "notes/demo.md", "content": "hello", "mode": "overwrite"}, workspace_root, config, None)
    assert wrote["path"] == "notes/demo.md"

    read = _run_tool("read_file", {"path": "notes/demo.md"}, workspace_root, config, None)
    assert read["path"] == "notes/demo.md"
    assert "hello" in read["content"]


def test_memory_write_tool_creates_project_memory(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }

    result = _run_tool("memory_write", {"scope": "project", "text": "Use GRCh38 by default."}, workspace_root, config, "demo")
    path = Path(result["path"])
    assert path.exists()
    assert "GRCh38" in path.read_text(encoding="utf-8")


def test_run_terminal_blocks_non_whitelisted_command(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="not allowed by sandbox whitelist"):
        _execute_tool(
            name="run_terminal",
            args={"command": "git status"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=True,
            sandbox_image="python:3.11-slim",
            sandbox_network="none",
            allowed_read_commands=["echo"],
            allowed_write_commands=[],
            enforce_command_whitelist=True,
            require_write_approval=True,
            confirm_high_risk=False,
            session_state={"write_approved": False},
            input_reader=lambda _: "n",
        )


def test_run_terminal_high_risk_requires_approval(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="High-risk command blocked"):
        _execute_tool(
            name="run_terminal",
            args={"command": "rm tmp.txt"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=True,
            sandbox_image="python:3.11-slim",
            sandbox_network="none",
            allowed_read_commands=[],
            allowed_write_commands=["rm"],
            require_write_approval=False,
            confirm_high_risk=True,
            session_state={"write_approved": True},
            input_reader=lambda _: "n",
        )


def test_run_terminal_host_exec_disabled(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="Host execution is disabled"):
        _execute_tool(
            name="run_terminal",
            args={"command": "echo hi"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=False,
            sandbox_image="python:3.11-slim",
            sandbox_network="none",
            allowed_read_commands=["echo"],
            allowed_write_commands=[],
            require_write_approval=True,
            confirm_high_risk=False,
            session_state={"write_approved": False},
            input_reader=lambda _: "n",
        )


def test_run_terminal_write_tier_requires_session_approval(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="Write-tier command blocked"):
        _execute_tool(
            name="run_terminal",
            args={"command": "mkdir tmpdir"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=True,
            sandbox_image="python:3.11-slim",
            sandbox_network="none",
            allowed_read_commands=["echo"],
            allowed_write_commands=["mkdir"],
            require_write_approval=True,
            confirm_high_risk=False,
            session_state={"write_approved": False},
            input_reader=lambda _: "n",
        )


def test_run_terminal_install_requires_interactive_confirmation_when_noninteractive(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="non-interactive session"):
        _execute_tool(
            name="run_terminal",
            args={"command": "conda install -n bioinfo fastqc -y"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=True,
            sandbox_image="python:3.11-slim",
            sandbox_network="bridge",
            allowed_read_commands=["conda"],
            allowed_write_commands=[],
            require_write_approval=True,
            confirm_high_risk=False,
            session_state={"write_approved": False},
            input_reader=lambda _: "n",
        )


def test_write_file_blocked_when_user_intent_is_folder_only(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="folder creation only"):
        _execute_tool(
            name="write_file",
            args={"path": "software/README.md", "content": "x", "mode": "overwrite"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=True,
            sandbox_image="python:3.11-slim",
            sandbox_network="none",
            allowed_read_commands=["echo", "ls"],
            allowed_write_commands=["mkdir", "touch", "python3"],
            require_write_approval=True,
            confirm_high_risk=False,
            session_state={"write_approved": True, "current_user_text": "建立一个software文件夹"},
            input_reader=lambda _: "n",
        )


def test_write_file_blocked_for_install_intent_without_explicit_script_permission(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    with pytest.raises(RuntimeError, match="Install task policy"):
        _execute_tool(
            name="write_file",
            args={"path": "software/install.sh", "content": "echo hi", "mode": "overwrite"},
            workspace_root=workspace_root,
            config=config,
            project=None,
            interactive=False,
            sandbox_enabled=False,
            sandbox_mode="all",
            allow_host_exec=True,
            sandbox_image="python:3.11-slim",
            sandbox_network="bridge",
            allowed_read_commands=["echo", "ls"],
            allowed_write_commands=["mkdir", "touch", "python3"],
            require_write_approval=True,
            confirm_high_risk=False,
            session_state={"write_approved": True, "current_user_text": "安装miniconda"},
            input_reader=lambda _: "n",
        )


def test_run_terminal_install_intent_allows_multi_command_chain(workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }
    result = _execute_tool(
        name="run_terminal",
        args={"command": "echo a && echo b"},
        workspace_root=workspace_root,
        config=config,
        project=None,
        interactive=False,
        sandbox_enabled=False,
        sandbox_mode="all",
        allow_host_exec=True,
        sandbox_image="python:3.11-slim",
        sandbox_network="bridge",
        allowed_read_commands=["echo"],
        allowed_write_commands=[],
        require_write_approval=True,
        confirm_high_risk=False,
        session_state={"write_approved": True, "current_user_text": "install miniconda"},
        input_reader=lambda _: "n",
    )
    assert result["status"] == "success"
    assert result["exit_code"] == 0


def test_chat_config_override_file_applies(workspace_root: Path) -> None:
    cfg = {
        "chat": {
            "sandbox_enabled": True,
            "allow_host_exec": False,
            "allowed_read_commands": ["echo"],
        }
    }
    policy_path = workspace_root / CONFIG_DIR / CHAT_POLICY_FILE
    policy_path.write_text(
        """{
  "_comment": "test override",
  "sandbox_enabled": false,
  "allow_host_exec": true,
  "allowed_read_commands": ["ls", "cat"],
  "allowed_write_commands": ["mkdir"]
}
""",
        encoding="utf-8",
    )

    class Args:
        sandbox = None
        sandbox_mode = None
        sandbox_image = None
        sandbox_network = None
        allow_host_exec = False
        confirm_high_risk = None

    chat_cfg = _chat_config(workspace_root, cfg, Args())
    assert chat_cfg["sandbox_enabled"] is False
    assert chat_cfg["allow_host_exec"] is True
    assert "ls" in chat_cfg["allowed_read_commands"]
    assert "cat" in chat_cfg["allowed_read_commands"]
    assert "cd" in chat_cfg["allowed_read_commands"]
    assert "which" in chat_cfg["allowed_read_commands"]
    assert chat_cfg["allowed_write_commands"] == ["mkdir"]


def test_cleanup_install_artifacts_removes_miniconda_installer(workspace_root: Path) -> None:
    installer = workspace_root / "software" / "Miniconda3-latest-MacOSX-arm64.sh"
    installer.parent.mkdir(parents=True, exist_ok=True)
    installer.write_text("fake", encoding="utf-8")
    removed = _cleanup_install_artifacts(workspace_root, "安装miniconda")
    assert "software/Miniconda3-latest-MacOSX-arm64.sh" in removed
    assert not installer.exists()


def test_build_host_env_for_command_prefers_local_conda(workspace_root: Path) -> None:
    local_bin = workspace_root / "software" / "miniconda3" / "bin"
    local_bin.mkdir(parents=True, exist_ok=True)
    env = _build_host_env_for_command(workspace_root, "conda --version", "安装fastqc")
    assert env["BIOCLAW_LOCAL_CONDA_BIN"] == str(local_bin)
    assert env["PATH"].startswith(str(local_bin))


def test_needs_autocontinue_detects_dangling_intent() -> None:
    assert _needs_autocontinue("让我检查一下本地环境：")
    assert _needs_autocontinue("Let me check this for you")
    assert not _needs_autocontinue("安装完成，结果如下。")


def test_maybe_prompt_session_project_keeps_explicit_project() -> None:
    called = {"count": 0}

    def _reader(_: str) -> str:
        called["count"] += 1
        return "ignored"

    result = _maybe_prompt_session_project("rnaseq", interactive=True, input_reader=_reader)
    assert result == "rnaseq"
    assert called["count"] == 0


def test_maybe_prompt_session_project_interactive_input() -> None:
    result = _maybe_prompt_session_project(
        None,
        interactive=True,
        input_reader=lambda _: "  scrna  ",
    )
    assert result == "scrna"


def test_maybe_prompt_session_project_noninteractive_skips_prompt() -> None:
    def _reader(_: str) -> str:
        raise AssertionError("input_reader should not be called in non-interactive mode")

    result = _maybe_prompt_session_project(None, interactive=False, input_reader=_reader)
    assert result is None


def test_sandbox_failure_reason_detects_missing_command() -> None:
    reason = _sandbox_failure_reason(
        command="rg README.md",
        result={"status": "failed", "exit_code": 127, "stdout": "", "stderr": "bash: rg: command not found"},
        network_mode="bridge",
    )
    assert reason == "missing_command"


def test_sandbox_failure_reason_detects_network_restricted() -> None:
    reason = _sandbox_failure_reason(
        command="pip install pandas",
        result={"status": "failed", "exit_code": 1, "stdout": "", "stderr": "Could not resolve host"},
        network_mode="none",
    )
    assert reason == "network_restricted"


def test_run_terminal_sandbox_failure_falls_back_to_host(monkeypatch, workspace_root: Path) -> None:
    config = {
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
    }

    def fake_run_in_docker(**kwargs):
        return {
            "exit_code": 127,
            "status": "failed",
            "duration_sec": 0.01,
            "stdout": "",
            "stderr": "bash: rg: command not found",
            "container_id": "abc",
            "file_changes": {},
        }

    def fake_run_host(**kwargs):
        return {
            "exit_code": 0,
            "status": "success",
            "duration_sec": 0.01,
            "memory_hits": [],
            "stdout": "ok\n",
            "stderr": "",
        }

    monkeypatch.setattr("bioclaw_app.core.chat_agent.run_command_in_docker", fake_run_in_docker)
    monkeypatch.setattr("bioclaw_app.core.chat_agent.run_command_capture", fake_run_host)

    result = _execute_tool(
        name="run_terminal",
        args={"command": "rg README.md"},
        workspace_root=workspace_root,
        config=config,
        project=None,
        interactive=False,
        sandbox_enabled=True,
        sandbox_mode="all",
        allow_host_exec=True,
        sandbox_image="python:3.11-slim",
        sandbox_network="bridge",
        allowed_read_commands=["rg"],
        allowed_write_commands=[],
        require_write_approval=True,
        confirm_high_risk=False,
        session_state={"write_approved": False},
        input_reader=lambda _: "n",
    )

    assert result["status"] == "success"
    assert result["sandbox_fallback"] == "host"
    assert result["sandbox_failure_reason"] == "missing_command"
