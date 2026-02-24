from bioclaw_app.cli import main as cli_main


class _FakeStdinTTY:
    def isatty(self) -> bool:
        return True


def test_default_argv_goes_to_setup_when_config_missing(monkeypatch) -> None:
    monkeypatch.setattr(cli_main.config_cli, "load_user_config", lambda: {
        "default_workspace": None,
        "model": None,
        "api_base": None,
        "api_key": None,
        "api_key_env": None,
    })
    monkeypatch.setattr(cli_main.sys, "stdin", _FakeStdinTTY())
    argv = cli_main._default_argv_when_empty()
    assert argv == ["config", "setup"]


def test_default_argv_goes_to_chat_when_config_ready(monkeypatch) -> None:
    monkeypatch.setattr(cli_main.config_cli, "load_user_config", lambda: {
        "default_workspace": "/tmp/ws",
        "model": "gpt-4.1-mini",
        "api_base": "https://api.openai.com/v1",
        "api_key": "sk-test",
        "api_key_env": "OPENAI_API_KEY",
    })
    argv = cli_main._default_argv_when_empty()
    assert argv == ["chat"]
