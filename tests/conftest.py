import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bioclaw_app.core.workspace import ensure_dir, write_config


@pytest.fixture
def workspace_root(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    ensure_dir(root)
    config = {
        "version": 1,
        "workspace_root": str(root),
        "resource_limits": {
            "timeout_sec": 5,
            "cpu_seconds": 2,
            "memory_mb": 256,
            "max_concurrency": 1,
        },
        "memory": {
            "auto_daily_append": True,
            "search_default_limit": 5,
        },
        "execution_policy": {
            "enforce_safe_exec": True,
            "denied_patterns": [],
        },
        "pipelines": {},
    }
    write_config(root, config)
    ensure_dir(root / ".bioclaw" / "audit")
    ensure_dir(root / ".bioclaw" / "runs")
    ensure_dir(root / "memory" / "daily")
    ensure_dir(root / "memory" / "projects")
    return root
