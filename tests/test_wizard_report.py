import argparse

from bioclaw_app.cli import wizard as wizard_cli


def test_wizard_report_open_calls_default_app(monkeypatch, workspace_root) -> None:
    called: dict[str, str] = {}

    def _fake_open(path):
        called["path"] = str(path)
        return True, "ok"

    monkeypatch.setattr(wizard_cli, "_open_path_with_default_app", _fake_open)
    args = argparse.Namespace(
        workspace=str(workspace_root),
        project=None,
        limit=5,
        output="reports/test-report.md",
        open=True,
        print=False,
    )
    rc = wizard_cli.cmd_wizard_report(args)
    assert rc == 0
    assert called["path"].endswith("reports/test-report.md")
