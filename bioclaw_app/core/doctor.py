import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .constants import CONFIG_DIR, CONFIG_FILE, DAILY_DIR, LONG_TERM_FILE, PROJECTS_DIR


@dataclass
class DoctorCheck:
    name: str
    status: str  # PASS | WARN | FAIL
    detail: str


def _format_gb(value_bytes: int) -> str:
    return f"{value_bytes / (1024 ** 3):.2f} GB"


def _check_exists_and_writable(path: Path, name: str) -> DoctorCheck:
    if not path.exists():
        return DoctorCheck(name=name, status="WARN", detail=f"Missing path: {path}")
    if not os.access(path, os.W_OK):
        return DoctorCheck(name=name, status="FAIL", detail=f"Not writable: {path}")
    return DoctorCheck(name=name, status="PASS", detail=f"Writable: {path}")


def _extract_pipeline_tools(config: dict[str, Any]) -> list[str]:
    tools: list[str] = ["bash", "python3"]
    pipelines = config.get("pipelines", {})
    for _, template in pipelines.items():
        raw = str(template).strip()
        if not raw:
            continue
        first = raw.split()[0]
        first = re.sub(r"[{}]", "", first)
        if first and first not in tools:
            tools.append(first)
    return tools


def run_doctor(workspace_root: Path, config: dict[str, Any], min_free_gb: int = 10) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    cfg_path = workspace_root / CONFIG_DIR / CONFIG_FILE
    checks.append(
        DoctorCheck(
            name="workspace_config",
            status="PASS" if cfg_path.exists() else "FAIL",
            detail=f"Config file: {cfg_path}",
        )
    )
    checks.append(_check_exists_and_writable(workspace_root, "workspace_root"))
    checks.append(_check_exists_and_writable(workspace_root / CONFIG_DIR, "bioclaw_config_dir"))
    checks.append(_check_exists_and_writable(workspace_root / DAILY_DIR, "memory_daily_dir"))
    checks.append(_check_exists_and_writable(workspace_root / PROJECTS_DIR, "memory_project_dir"))

    lt = workspace_root / LONG_TERM_FILE
    if lt.exists():
        checks.append(DoctorCheck(name="long_term_memory", status="PASS", detail=f"Exists: {lt}"))
    else:
        checks.append(DoctorCheck(name="long_term_memory", status="WARN", detail=f"Missing file: {lt}"))

    usage = shutil.disk_usage(workspace_root)
    min_free = min_free_gb * (1024 ** 3)
    if usage.free < min_free:
        checks.append(
            DoctorCheck(
                name="disk_free",
                status="WARN",
                detail=f"Low free space: {_format_gb(usage.free)} (threshold: {min_free_gb} GB)",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="disk_free",
                status="PASS",
                detail=f"Free space: {_format_gb(usage.free)}",
            )
        )

    pyver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info < (3, 10):
        checks.append(DoctorCheck(name="python_version", status="FAIL", detail=f"Python {pyver} < 3.10"))
    else:
        checks.append(DoctorCheck(name="python_version", status="PASS", detail=f"Python {pyver}"))

    tools = _extract_pipeline_tools(config)
    for tool in tools:
        found = shutil.which(tool)
        if found:
            checks.append(DoctorCheck(name=f"tool:{tool}", status="PASS", detail=f"Found at {found}"))
        else:
            checks.append(DoctorCheck(name=f"tool:{tool}", status="WARN", detail="Not found in PATH"))

    limits = config.get("resource_limits", {})
    timeout_sec = int(limits.get("timeout_sec", 0) or 0)
    max_concurrency = int(limits.get("max_concurrency", 0) or 0)
    if timeout_sec <= 0:
        checks.append(DoctorCheck(name="resource_timeout", status="WARN", detail="timeout_sec is not set"))
    else:
        checks.append(DoctorCheck(name="resource_timeout", status="PASS", detail=f"timeout_sec={timeout_sec}"))

    if max_concurrency <= 0:
        checks.append(
            DoctorCheck(
                name="resource_concurrency",
                status="WARN",
                detail=f"max_concurrency={max_concurrency}; jobs may remain queued",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="resource_concurrency",
                status="PASS",
                detail=f"max_concurrency={max_concurrency}",
            )
        )

    return checks
