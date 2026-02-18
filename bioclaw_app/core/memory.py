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


def read_text_if_exists(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def tokenize_query(text: str) -> set[str]:
    return {tok.lower() for tok in text.replace("\n", " ").split() if len(tok) > 2}


def score_memory(text: str, query_tokens: set[str]) -> int:
    hay = text.lower()
    return sum(1 for tok in query_tokens if tok in hay)


def collect_memory_sources(workspace_root: Path, project: str | None) -> list[tuple[str, Path]]:
    sources: list[tuple[str, Path]] = []
    sources.append(("longterm", long_term_file(workspace_root)))
    sources.append(("daily_today", daily_memory_file(workspace_root)))
    yday = dt.date.today() - dt.timedelta(days=1)
    sources.append(("daily_yesterday", daily_memory_file(workspace_root, yday.isoformat())))
    if project:
        sources.append(("project", project_memory_file(workspace_root, project)))
    return sources


def search_memory(workspace_root: Path, query: str, project: str | None, limit: int) -> list[dict[str, Any]]:
    tokens = tokenize_query(query)
    rows: list[dict[str, Any]] = []
    for scope, path in collect_memory_sources(workspace_root, project):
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
