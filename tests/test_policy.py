import pytest

from bioclaw_app.core.policy import validate_exec_command


def test_validate_exec_command_rejects_denied_pattern() -> None:
    config = {
        "execution_policy": {
            "enforce_safe_exec": True,
            "denied_patterns": [r"(^|\s)rm\s+-rf(\s|$)"],
        }
    }

    with pytest.raises(RuntimeError, match="Command rejected by execution policy"):
        validate_exec_command("rm -rf /tmp/foo", config)


def test_validate_exec_command_can_be_disabled() -> None:
    config = {
        "execution_policy": {
            "enforce_safe_exec": False,
            "denied_patterns": [r".*"],
        }
    }

    validate_exec_command("rm -rf /tmp/foo", config)


def test_validate_exec_command_rejects_recursive_permission_change() -> None:
    config = {
        "execution_policy": {
            "enforce_safe_exec": True,
        }
    }
    with pytest.raises(RuntimeError, match="Command rejected by execution policy"):
        validate_exec_command("chmod -R 777 /tmp/foo", config)
