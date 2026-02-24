from pathlib import Path

from bioclaw_app.core.chat_agent import _resolve_default_conda_env


def test_resolve_default_conda_env_prefers_existing_env(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    target = ws / "software" / "miniconda3" / "envs" / "bioinfo"
    target.mkdir(parents=True)
    assert _resolve_default_conda_env(ws, "bioinfo") == "bioinfo"


def test_resolve_default_conda_env_falls_back_to_base_when_missing(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir(parents=True)
    assert _resolve_default_conda_env(ws, "bioinfo") == "base"
