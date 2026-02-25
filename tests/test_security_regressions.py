import argparse
import shlex
from pathlib import Path

import pytest

import bioclaw_app.cli.daemon as daemon_cli
import bioclaw_app.cli.pipeline as pipeline_cli
from bioclaw_app.cli.init_exec import cmd_exec
from bioclaw_app.core.workspace import load_config, workspace_from_value, write_config
from bioclaw_app.daemon.service import JobQueueDaemon


def test_cmd_exec_rejects_outside_workspace_write(workspace_root: Path) -> None:
    args = argparse.Namespace(
        workspace=str(workspace_root),
        project=None,
        timeout_sec=None,
        cpu_seconds=None,
        memory_mb=None,
        command="echo denied >/tmp/bioclaw-outside.txt",
    )
    with pytest.raises(RuntimeError, match="outside workspace"):
        cmd_exec(args)


def test_cmd_daemon_submit_rejects_outside_workspace_write(monkeypatch, workspace_root: Path) -> None:
    called = {"value": False}

    def fake_daemon_call(workspace_value: str | None, payload: dict[str, object]) -> dict[str, object]:
        called["value"] = True
        return {"ok": True, "job": {"job_id": "job-1", "status": "queued"}}

    monkeypatch.setattr(daemon_cli, "_daemon_call", fake_daemon_call)
    args = argparse.Namespace(
        workspace=str(workspace_root),
        project=None,
        timeout_sec=None,
        cpu_seconds=None,
        memory_mb=None,
        priority=100,
        command="echo denied >/tmp/bioclaw-daemon-outside.txt",
    )
    with pytest.raises(RuntimeError, match="outside workspace"):
        daemon_cli.cmd_daemon_submit(args)
    assert called["value"] is False


def test_daemon_service_submit_job_rejects_outside_workspace_write(workspace_root: Path) -> None:
    daemon = JobQueueDaemon(workspace_root)
    with pytest.raises(RuntimeError, match="outside workspace"):
        daemon.submit_job("echo denied >/tmp/bioclaw-daemon-service-outside.txt")


def test_daemon_service_clamps_max_concurrency_to_at_least_one(workspace_root: Path) -> None:
    cfg = load_config(workspace_root)
    cfg["resource_limits"]["max_concurrency"] = 0
    write_config(workspace_root, cfg)

    daemon = JobQueueDaemon(workspace_root)
    assert daemon.max_concurrency == 1


def test_workspace_from_value_expands_user_home(monkeypatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "fake-home"
    ws = fake_home / "demo"
    ws.mkdir(parents=True)
    write_config(ws, {"workspace_root": str(ws.resolve())})
    monkeypatch.setenv("HOME", str(fake_home))

    resolved = workspace_from_value("~/demo")
    assert resolved == ws.resolve()


def test_pipeline_quotes_params_before_template_format(monkeypatch, workspace_root: Path) -> None:
    cfg = load_config(workspace_root)
    cfg["pipelines"] = {"qc": "fastqc {input} -o {output_dir}"}
    write_config(workspace_root, cfg)

    captured: dict[str, str] = {}

    def fake_run_command(**kwargs) -> int:  # type: ignore[no-untyped-def]
        captured["command"] = kwargs["command"]
        return 1

    monkeypatch.setattr(pipeline_cli, "run_command", fake_run_command)

    args = argparse.Namespace(
        workspace=str(workspace_root),
        project=None,
        timeout_sec=None,
        cpu_seconds=None,
        memory_mb=None,
        pipeline="qc",
        param=[
            "input=reads.fastq;touch marker.txt",
            "output_dir=results",
        ],
    )
    rc = pipeline_cli.cmd_run(args)
    assert rc == 1

    command = captured["command"]
    tokens = shlex.split(command, posix=True)
    assert tokens[0] == "fastqc"
    assert len(tokens) == 4
    assert tokens[2] == "-o"
    assert ";touch " in tokens[1]
