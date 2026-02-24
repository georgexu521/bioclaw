import json
import stat
from pathlib import Path

from bioclaw_app.core import user_config


def test_load_user_config_defaults_when_missing(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))
    cfg = user_config.load_user_config()
    assert cfg["default_workspace"] is None
    assert cfg["model"] is None


def test_set_user_config_value_roundtrip(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))
    user_config.set_user_config_value("model", "gpt-4.1-mini")
    cfg = user_config.load_user_config()
    assert cfg["model"] == "gpt-4.1-mini"


def test_validate_user_config_workspace_must_be_initialized(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    cfg = {
        "default_workspace": str(ws),
        "model": None,
        "api_base": None,
        "api_key_env": None,
    }
    errs = user_config.validate_user_config(cfg)
    assert any("not initialized" in item for item in errs)


def test_user_config_file_permissions(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))
    user_config.set_user_config_value("model", "gpt-5.1")
    mode = stat.S_IMODE(user_config.USER_CONFIG_FILE.stat().st_mode)
    assert mode == 0o600
