import datetime as dt
import textwrap
from pathlib import Path
from typing import Any

from .constants import DAILY_DIR, LONG_TERM_FILE, PROJECTS_DIR
from .time_utils import now_iso, today_date
from .workspace import ensure_dir


def daily_memory_file(workspace_root: Path, day: str | None = None) -> Path:
    use_day = day or today_date()
    return workspace_root / DAILY_DIR / f"{use_day}.md"


def append_daily_memory(workspace_root: Path, title: str, text: str) -> None:
    path = daily_memory_file(workspace_root)
    ensure_dir(path.parent)
    block = f"\n## {now_iso()} | {title}\n{text.strip()}\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(block)


def long_term_file(workspace_root: Path) -> Path:
    return workspace_root / LONG_TERM_FILE


def project_memory_file(workspace_root: Path, project: str) -> Path:
    return workspace_root / PROJECTS_DIR / f"{project}.md"


def project_index_file(workspace_root: Path) -> Path:
    return workspace_root / PROJECTS_DIR / "INDEX.md"


def register_project_memory(workspace_root: Path, project: str) -> None:
    project = project.strip()
    if not project:
        return
    idx = project_index_file(workspace_root)
    ensure_dir(idx.parent)
    rel = f"memory/projects/{project}.md"
    line = f"- `{project}` -> `{rel}`"
    if not idx.exists():
        idx.write_text("# Project Memory Index\n\n", encoding="utf-8")
    text = idx.read_text(encoding="utf-8")
    if line not in text:
        with idx.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def read_text_if_exists(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def tokenize_query(text: str) -> set[str]:
    return {tok.lower() for tok in text.replace("\n", " ").split() if len(tok) > 2}


def score_memory(text: str, query_tokens: set[str]) -> int:
    hay = text.lower()
    return sum(1 for tok in query_tokens if tok in hay)


def recent_daily_sources(workspace_root: Path, days: int = 2) -> list[tuple[str, Path]]:
    total = max(0, int(days))
    out: list[tuple[str, Path]] = []
    for offset in range(total):
        day = (dt.date.today() - dt.timedelta(days=offset)).isoformat()
        scope = "daily_today" if offset == 0 else f"daily_{offset}d_ago"
        out.append((scope, daily_memory_file(workspace_root, day)))
    return out


def collect_memory_sources(
    workspace_root: Path,
    project: str | None,
    daily_days: int = 2,
    include_project_index: bool = True,
) -> list[tuple[str, Path]]:
    sources: list[tuple[str, Path]] = []
    sources.append(("longterm", long_term_file(workspace_root)))
    sources.extend(recent_daily_sources(workspace_root, days=daily_days))
    if project:
        sources.append(("project", project_memory_file(workspace_root, project)))
    if include_project_index:
        sources.append(("project_index", project_index_file(workspace_root)))
    return sources


def search_memory(
    workspace_root: Path,
    query: str,
    project: str | None,
    limit: int,
    daily_days: int = 2,
    include_project_index: bool = True,
) -> list[dict[str, Any]]:
    tokens = tokenize_query(query)
    rows: list[dict[str, Any]] = []
    for scope, path in collect_memory_sources(
        workspace_root,
        project,
        daily_days=daily_days,
        include_project_index=include_project_index,
    ):
        text = read_text_if_exists(path)
        if not text:
            continue
        score = score_memory(text, tokens)
        if score <= 0:
            continue
        preview = textwrap.shorten(" ".join(text.split()), width=260, placeholder="...")
        rows.append({"scope": scope, "path": str(path), "score": score, "preview": preview})
    rows.sort(key=lambda x: x["score"], reverse=True)
    return rows[:limit]
