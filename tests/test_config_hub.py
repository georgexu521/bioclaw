import argparse

from bioclaw_app.cli import main as cli_main


class _FakeStdin:
    def isatty(self) -> bool:
        return False


def test_config_without_subcommand_routes_to_hub() -> None:
    parser = cli_main.build_parser()
    args = parser.parse_args(["config"])
    assert args.func == cli_main.cmd_config_hub


def test_config_hub_non_interactive_returns_1(monkeypatch) -> None:
    monkeypatch.setattr(cli_main.sys, "stdin", _FakeStdin())
    rc = cli_main.cmd_config_hub(argparse.Namespace())
    assert rc == 1
