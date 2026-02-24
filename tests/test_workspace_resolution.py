import json
from pathlib import Path

from bioclaw_app.core.workspace import workspace_from_value


def _init_workspace(path: Path) -> None:
    (path / ".bioclaw").mkdir(parents=True, exist_ok=True)
    (path / ".bioclaw" / "config.json").write_text(
        json.dumps({"workspace_root": str(path.resolve())}),
        encoding="utf-8",
    )


def test_workspace_from_env(monkeypatch, tmp_path: Path) -> None:
    ws = tmp_path / "ws-env"
    ws.mkdir()
    _init_workspace(ws)
    monkeypatch.setenv("BIOCLAW_WORKSPACE", str(ws))
    root = workspace_from_value(None)
    assert root == ws.resolve()


def test_workspace_from_user_default(monkeypatch, tmp_path: Path) -> None:
    ws = tmp_path / "ws-default"
    ws.mkdir()
    _init_workspace(ws)

    class Dummy:
        @staticmethod
        def load_user_config():
            return {"default_workspace": str(ws), "model": None, "api_base": None, "api_key_env": None}

    # patch imported function in module namespace
    monkeypatch.setattr("bioclaw_app.core.workspace.load_user_config", Dummy.load_user_config)
    monkeypatch.delenv("BIOCLAW_WORKSPACE", raising=False)
    root = workspace_from_value(None)
    assert root == ws.resolve()
