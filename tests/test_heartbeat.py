import json
from pathlib import Path

import bioclaw_app.core.heartbeat as heartbeat
from bioclaw_app.core.workspace import ensure_dir, write_config


def _cfg(workspace_root: Path, *, enabled: bool, interval_sec: int = 1800) -> dict:
    cfg = {
        "version": 1,
        "workspace_root": str(workspace_root),
        "resource_limits": {"timeout_sec": 5, "cpu_seconds": 2, "memory_mb": 256, "max_concurrency": 1},
        "memory": {"search_default_limit": 5},
        "execution_policy": {"enforce_safe_exec": True, "denied_patterns": []},
        "pipelines": {},
        "heartbeat": {
            "enabled": enabled,
            "interval_sec": interval_sec,
            "min_free_gb": 1,
            "max_queue_warn": 20,
            "warn_on_failed_jobs": True,
        },
    }
    return cfg


def test_run_heartbeat_once_writes_state_and_history(monkeypatch, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ensure_dir(ws / ".bioclaw")
    cfg = _cfg(ws, enabled=True)
    write_config(ws, cfg)

    monkeypatch.setattr(
        heartbeat,
        "docker_diagnostics",
        lambda: {"docker_version": {"ok": True, "returncode": 0}, "docker_info": {"ok": True, "returncode": 0}},
    )

    row = heartbeat.run_heartbeat_once(ws, cfg)
    assert row["status"] in {"ok", "warn"}
    assert heartbeat.heartbeat_state_path(ws).exists()
    assert heartbeat.heartbeat_history_path(ws).exists()


def test_run_heartbeat_if_due_respects_interval(monkeypatch, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ensure_dir(ws / ".bioclaw")
    cfg = _cfg(ws, enabled=True, interval_sec=99999)
    write_config(ws, cfg)
    state = heartbeat.heartbeat_state_path(ws)
    ensure_dir(state.parent)
    state.write_text(json.dumps({"last_run_unix": 10**12}), encoding="utf-8")

    row = heartbeat.run_heartbeat_if_due(ws, cfg, force=False)
    assert row is None

    monkeypatch.setattr(
        heartbeat,
        "docker_diagnostics",
        lambda: {"docker_version": {"ok": True, "returncode": 0}, "docker_info": {"ok": True, "returncode": 0}},
    )
    forced = heartbeat.run_heartbeat_if_due(ws, cfg, force=True)
    assert forced is not None
