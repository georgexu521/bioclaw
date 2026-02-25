import json
from pathlib import Path

from bioclaw_app.core import doctor


def test_load_workspace_config_safe_invalid_json(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".bioclaw").mkdir(parents=True)
    (ws / ".bioclaw" / "config.json").write_text("{ bad json", encoding="utf-8")
    cfg, err = doctor.load_workspace_config_safe(ws)
    assert cfg is None
    assert err is not None
    assert "Invalid JSON" in err


def test_repair_workspace_creates_required_files(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    cfg, actions = doctor.repair_workspace(ws, None)
    assert cfg["workspace_root"] == str(ws.resolve())
    assert (ws / ".bioclaw" / "config.json").exists()
    assert (ws / ".bioclaw" / "chat_policy.json").exists()
    assert (ws / "MEMORY.md").exists()
    assert (ws / "memory" / "daily").exists()
    assert (ws / "memory" / "projects").exists()
    assert "create_workspace_config" in actions


def test_repair_workspace_fixes_workspace_root_mismatch(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".bioclaw").mkdir(parents=True)
    bad_cfg = {"workspace_root": str(tmp_path / "other"), "pipelines": {}}
    (ws / ".bioclaw" / "config.json").write_text(json.dumps(bad_cfg), encoding="utf-8")
    cfg, actions = doctor.repair_workspace(ws, bad_cfg)
    assert cfg["workspace_root"] == str(ws.resolve())
    assert "fix_workspace_root" in actions


def test_repair_global_config_clears_invalid_default_workspace(monkeypatch, tmp_path: Path) -> None:
    calls = {}

    def fake_load_user_config():
        return {
            "default_workspace": str(tmp_path / "missing-ws"),
            "model": None,
            "api_base": None,
            "api_key_env": None,
        }

    def fake_save_user_config(cfg):
        calls["saved"] = cfg

    monkeypatch.setattr(doctor, "load_user_config", fake_load_user_config)
    monkeypatch.setattr(doctor, "save_user_config", fake_save_user_config)

    actions = doctor.repair_global_config()
    assert "clear_invalid_default_workspace" in actions
    assert calls["saved"]["default_workspace"] is None


def test_run_global_doctor_warns_protocol_mismatch(monkeypatch) -> None:
    def fake_load_user_config():
        return {
            "default_workspace": None,
            "model": "MiniMax-M2.5",
            "api_base": "https://api.example.com/openai/v1",
            "api_key": None,
            "api_key_env": "MINIMAX_API_KEY",
        }

    monkeypatch.setattr(doctor, "load_user_config", fake_load_user_config)
    checks = doctor.run_global_doctor()
    row = [c for c in checks if c.name == "llm_protocol_match"][0]
    assert row.status == "WARN"
    assert "expects anthropic style" in row.detail


def test_run_workspace_doctor_warns_when_sandbox_network_none(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    cfg = doctor.default_workspace_config(ws)
    cfg["chat"]["sandbox_enabled"] = True
    cfg["chat"]["sandbox_network"] = "none"
    checks = doctor.run_workspace_doctor(ws, cfg, min_free_gb=0)
    row = [c for c in checks if c.name == "chat_sandbox_network"][0]
    assert row.status == "WARN"


def test_default_workspace_config_uses_student_friendly_chat_defaults(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    cfg = doctor.default_workspace_config(ws)
    chat = cfg["chat"]
    assert chat["sandbox_enabled"] is False
    assert chat["sandbox_network"] == "bridge"
    assert chat["allow_host_exec"] is True
