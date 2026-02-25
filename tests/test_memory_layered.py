import datetime as dt
from pathlib import Path

from bioclaw_app.core.memory import daily_memory_file, daily_index_file, rebuild_daily_memory_index, search_memory
from bioclaw_app.core.workspace import ensure_dir


def test_search_memory_can_hit_archive_daily_entries(workspace_root: Path) -> None:
    old_day = (dt.date.today() - dt.timedelta(days=10)).isoformat()
    old_file = daily_memory_file(workspace_root, old_day)
    ensure_dir(old_file.parent)
    old_file.write_text("archive marker: rnaseq-salmon-index", encoding="utf-8")

    today_file = daily_memory_file(workspace_root)
    today_file.write_text("today unrelated note", encoding="utf-8")

    rows = search_memory(
        workspace_root,
        query="rnaseq-salmon-index",
        project=None,
        limit=5,
        daily_days=2,
        search_archive=True,
        archive_limit=3,
    )
    assert any(row["scope"] == "daily_archive" for row in rows)
    assert any("rnaseq-salmon-index" in row["preview"] for row in rows)


def test_rebuild_daily_memory_index_creates_index_file(workspace_root: Path) -> None:
    day = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    path = daily_memory_file(workspace_root, day)
    ensure_dir(path.parent)
    path.write_text("genome assembly flye raven medaka", encoding="utf-8")

    result = rebuild_daily_memory_index(workspace_root, max_days=30)
    idx = daily_index_file(workspace_root)
    assert idx.exists()
    assert result["total_files"] >= 1
