from pathlib import Path

import pytest

from bioclaw_app.core.workspace import load_config, resolve_inside, resolve_output_inside, workspace_from_value, write_config


def test_resolve_inside_allows_path_within_workspace(workspace_root: Path) -> None:
    resolved = resolve_inside(workspace_root, "results/out.txt")
    assert str(resolved).startswith(str(workspace_root))


def test_resolve_inside_rejects_escape_path(workspace_root: Path) -> None:
    with pytest.raises(RuntimeError, match="Path escapes workspace root"):
        resolve_inside(workspace_root, "../escape.txt")


def test_resolve_output_inside_rejects_parent_escape(workspace_root: Path) -> None:
    with pytest.raises(RuntimeError, match="Output path escapes workspace root"):
        resolve_output_inside(workspace_root, "../outside/out.txt")


def test_workspace_from_value_detects_config_mismatch(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    write_config(root, {"workspace_root": str(tmp_path / "another")})

    with pytest.raises(RuntimeError, match="Workspace mismatch"):
        workspace_from_value(str(root))


def test_load_config_missing_has_next_step_guidance(tmp_path: Path) -> None:
    root = tmp_path / "missing-workspace"
    root.mkdir()
    with pytest.raises(RuntimeError, match="Next step: initialize workspace"):
        load_config(root)
