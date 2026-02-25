import json
import shutil
import time
from pathlib import Path
from typing import Any

from .constants import HEARTBEAT_DIR, HEARTBEAT_HISTORY_FILE, HEARTBEAT_STATE_FILE
from .sandbox_exec import docker_diagnostics
from .time_utils import now_iso
from .workspace import ensure_dir


def heartbeat_dir(workspace_root: Path) -> Path:
    return workspace_root / HEARTBEAT_DIR


def heartbeat_state_path(workspace_root: Path) -> Path:
    return heartbeat_dir(workspace_root) / HEARTBEAT_STATE_FILE


def heartbeat_history_path(workspace_root: Path) -> Path:
    return heartbeat_dir(workspace_root) / HEARTBEAT_HISTORY_FILE


def heartbeat_config(config: dict[str, Any]) -> dict[str, Any]:
    raw = config.get("heartbeat", {}) if isinstance(config, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    interval_sec = int(raw.get("interval_sec", 1800) or 1800)
    min_free_gb = int(raw.get("min_free_gb", 10) or 10)
    max_queue_warn = int(raw.get("max_queue_warn", 20) or 20)
    return {
        "enabled": bool(raw.get("enabled", False)),
        "interval_sec": max(60, interval_sec),
        "min_free_gb": max(1, min_free_gb),
        "max_queue_warn": max(1, max_queue_warn),
        "warn_on_failed_jobs": bool(raw.get("warn_on_failed_jobs", True)),
    }


def _daemon_jobs_summary(workspace_root: Path) -> dict[str, int]:
    path = workspace_root / ".bioclaw" / "daemon" / "jobs.json"
    if not path.exists():
        return {"queued": 0, "running": 0, "failed": 0, "timeout": 0, "canceled": 0}
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"queued": 0, "running": 0, "failed": 0, "timeout": 0, "canceled": 0}
    counts = {"queued": 0, "running": 0, "failed": 0, "timeout": 0, "canceled": 0}
    if not isinstance(rows, list):
        return counts
    for item in rows:
        status = str((item or {}).get("status", "")).lower()
        if status in counts:
            counts[status] += 1
    return counts


def run_heartbeat_once(workspace_root: Path, config: dict[str, Any]) -> dict[str, Any]:
    hb = heartbeat_config(config)
    checks: list[dict[str, Any]] = []

    docker = docker_diagnostics().get("docker_version", {})
    docker_ok = bool(docker.get("ok"))
    checks.append(
        {
            "name": "docker",
            "status": "PASS" if docker_ok else "WARN",
            "detail": f"docker_ok={docker_ok} rc={docker.get('returncode')}",
        }
    )

    usage = shutil.disk_usage(workspace_root)
    free_gb = usage.free / (1024**3)
    disk_ok = free_gb >= float(hb["min_free_gb"])
    checks.append(
        {
            "name": "disk_free",
            "status": "PASS" if disk_ok else "WARN",
            "detail": f"free_gb={free_gb:.2f} threshold={hb['min_free_gb']}",
        }
    )

    daemon_counts = _daemon_jobs_summary(workspace_root)
    backlog_warn = daemon_counts["queued"] > int(hb["max_queue_warn"])
    failed_warn = bool(hb["warn_on_failed_jobs"]) and (daemon_counts["failed"] > 0 or daemon_counts["timeout"] > 0)
    checks.append(
        {
            "name": "daemon_jobs",
            "status": "WARN" if (backlog_warn or failed_warn) else "PASS",
            "detail": (
                f"queued={daemon_counts['queued']} running={daemon_counts['running']} "
                f"failed={daemon_counts['failed']} timeout={daemon_counts['timeout']}"
            ),
        }
    )

    warn_count = sum(1 for item in checks if item["status"] == "WARN")
    status = "warn" if warn_count > 0 else "ok"
    payload = {
        "ts": now_iso(),
        "status": status,
        "warn_count": warn_count,
        "checks": checks,
    }

    hdir = heartbeat_dir(workspace_root)
    ensure_dir(hdir)
    with heartbeat_history_path(workspace_root).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=True) + "\n")
    heartbeat_state_path(workspace_root).write_text(
        json.dumps(
            {
                "last_run_unix": time.time(),
                "last_ts": payload["ts"],
                "last_status": payload["status"],
                "warn_count": payload["warn_count"],
            },
            indent=2,
            ensure_ascii=True,
        ),
        encoding="utf-8",
    )
    return payload


def heartbeat_due(workspace_root: Path, config: dict[str, Any]) -> bool:
    hb = heartbeat_config(config)
    if not hb["enabled"]:
        return False
    state_path = heartbeat_state_path(workspace_root)
    if not state_path.exists():
        return True
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return True
    last = float(state.get("last_run_unix", 0.0) or 0.0)
    return (time.time() - last) >= float(hb["interval_sec"])


def run_heartbeat_if_due(workspace_root: Path, config: dict[str, Any], force: bool = False) -> dict[str, Any] | None:
    if not force and not heartbeat_due(workspace_root, config):
        return None
    return run_heartbeat_once(workspace_root, config)


def read_heartbeat_history(workspace_root: Path, tail: int = 20) -> list[dict[str, Any]]:
    path = heartbeat_history_path(workspace_root)
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    sample = lines[-tail:] if tail > 0 else lines
    out: list[dict[str, Any]] = []
    for line in sample:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out
