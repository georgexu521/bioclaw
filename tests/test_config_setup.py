import argparse
import json
from pathlib import Path

from bioclaw_app.cli import main as cli_main
from bioclaw_app.core import user_config


def test_config_setup_non_interactive_init_and_policy(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))

    ws = tmp_path / "demo_ws"
    args = argparse.Namespace(
        workspace=str(ws),
        init_if_missing=True,
        provider=None,
        kimi_region=None,
        model="gpt-4.1-mini",
        api_base="https://api.openai.com/v1",
        api_key="sk-test",
        save_api_key=True,
        api_key_env="OPENAI_API_KEY",
        sandbox=True,
        confirm_high_risk=True,
        require_write_approval=True,
        no_prompt=True,
    )

    rc = cli_main.cmd_config_setup(args)
    assert rc == 0

    cfg = user_config.load_user_config()
    assert cfg["default_workspace"] == str(ws.resolve())
    assert cfg["model"] == "gpt-4.1-mini"
    assert cfg["api_key"] == "sk-test"

    ws_cfg = ws / ".bioclaw" / "config.json"
    assert ws_cfg.exists()
    policy_path = ws / ".bioclaw" / "chat_policy.json"
    assert policy_path.exists()
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    assert policy["sandbox_enabled"] is True
    assert policy["confirm_high_risk"] is True
    assert policy["require_write_approval"] is True


def test_config_setup_requires_workspace_in_non_interactive(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))

    args = argparse.Namespace(
        workspace=None,
        init_if_missing=False,
        provider=None,
        kimi_region=None,
        model=None,
        api_base=None,
        api_key=None,
        save_api_key=False,
        api_key_env=None,
        sandbox=None,
        confirm_high_risk=None,
        require_write_approval=None,
        no_prompt=True,
    )

    try:
        cli_main.cmd_config_setup(args)
    except RuntimeError as exc:
        assert "Workspace is required" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError")


def test_prompt_model_choice_by_number(monkeypatch) -> None:
    responses = iter(["1"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    model = cli_main._prompt_model_choice("deepseek-chat", provider="deepseek")
    assert model == "deepseek-chat"


def test_prompt_model_choice_custom(monkeypatch) -> None:
    responses = iter(["deepseek"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    model = cli_main._prompt_model_choice("gpt-4.1-mini")
    assert model == "deepseek"


def test_prompt_provider_choice_by_number(monkeypatch) -> None:
    responses = iter(["4"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    provider = cli_main._prompt_provider_choice("openai")
    assert provider == "deepseek"


def test_prompt_provider_choice_by_alias(monkeypatch) -> None:
    responses = iter(["anthropic"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    provider = cli_main._prompt_provider_choice("openai")
    assert provider == "claude"


def test_prompt_kimi_region_by_number(monkeypatch) -> None:
    responses = iter(["2"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    region = cli_main._prompt_kimi_region("cn")
    assert region == "global"


def test_infer_provider_and_default_base() -> None:
    assert cli_main._infer_provider_from_model("deepseek-chat") == "deepseek"
    assert cli_main._default_api_base_for_provider("deepseek") == "https://api.deepseek.com/v1"
    assert cli_main._infer_provider_from_model("gemini-2.5-flash") == "gemini"
    assert (
        cli_main._default_api_base_for_provider("gemini")
        == "https://generativelanguage.googleapis.com/v1beta/openai"
    )
    assert cli_main._infer_provider_from_model("claude-3-7-sonnet-latest") == "claude"
    assert cli_main._default_api_base_for_provider("claude") == "https://api.anthropic.com/v1"
    assert cli_main._infer_provider_from_model("MiniMax-M2.1") == "minimax"
    assert cli_main._default_api_base_for_provider("minimax") == "https://api.minimax.io/anthropic"
    assert cli_main._infer_provider_from_model("MiniMax-M2.5") == "minimax"
    assert cli_main._infer_provider_from_model("glm-4.7") == "zhipu"
    assert cli_main._default_api_base_for_provider("zhipu") == "https://api.z.ai/api/paas/v4"
    assert cli_main._infer_provider_from_model("kimi-k2.5") == "kimi"
    assert cli_main._default_api_base_for_provider("kimi") == "https://api.moonshot.cn/v1"
    assert cli_main._infer_provider_from_model("gpt-4.1-mini") == "openai"
    assert cli_main._default_api_base_for_provider("openai") == "https://api.openai.com/v1"


def test_valid_url_checker() -> None:
    assert cli_main._is_valid_http_url("https://api.openai.com/v1")
    assert not cli_main._is_valid_http_url("n")


def test_prompt_model_choice_enter_keeps_default(monkeypatch) -> None:
    responses = iter([""])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    model = cli_main._prompt_model_choice("MiniMax-M2.5", provider="minimax")
    assert model == "MiniMax-M2.5"


def test_config_setup_non_interactive_provider_autofill(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))

    ws = tmp_path / "demo_ws2"
    args = argparse.Namespace(
        workspace=str(ws),
        init_if_missing=True,
        provider="deepseek",
        kimi_region=None,
        model=None,
        api_base=None,
        api_key="sk-deepseek-test",
        save_api_key=False,
        api_key_env=None,
        sandbox=True,
        confirm_high_risk=True,
        require_write_approval=True,
        no_prompt=True,
    )

    rc = cli_main.cmd_config_setup(args)
    assert rc == 0

    cfg = user_config.load_user_config()
    assert cfg["model"] == "deepseek-chat"
    assert cfg["api_base"] == "https://api.deepseek.com/v1"
    assert cfg["api_key_env"] == "DEEPSEEK_API_KEY"
    assert cfg["api_key"] is None


def test_config_setup_non_interactive_kimi_region_global(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(user_config, "USER_CONFIG_DIR", tmp_path / "homecfg")
    monkeypatch.setattr(user_config, "USER_CONFIG_FILE", (tmp_path / "homecfg" / "settings.json"))

    ws = tmp_path / "demo_ws3"
    args = argparse.Namespace(
        workspace=str(ws),
        init_if_missing=True,
        provider="kimi",
        kimi_region="global",
        model=None,
        api_base=None,
        api_key=None,
        save_api_key=False,
        api_key_env=None,
        sandbox=None,
        confirm_high_risk=None,
        require_write_approval=None,
        no_prompt=True,
    )

    rc = cli_main.cmd_config_setup(args)
    assert rc == 0

    cfg = user_config.load_user_config()
    assert cfg["model"] == "kimi-k2.5"
    assert cfg["api_base"] == "https://api.moonshot.ai/v1"
    assert cfg["api_key_env"] == "MOONSHOT_API_KEY"
