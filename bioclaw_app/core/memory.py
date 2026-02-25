import datetime as dt
import json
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


def daily_index_file(workspace_root: Path) -> Path:
    return workspace_root / "memory" / ".index" / "daily_index.json"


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
    cleaned = text.replace("\n", " ")
    return {tok.lower() for tok in cleaned.split() if len(tok) > 2}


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


def _token_list_for_index(text: str, max_items: int = 220) -> list[str]:
    tokens = sorted(tokenize_query(text))
    return tokens[:max_items]


def rebuild_daily_memory_index(workspace_root: Path, max_days: int = 365) -> dict[str, Any]:
    idx_path = daily_index_file(workspace_root)
    ensure_dir(idx_path.parent)

    previous: dict[str, Any] = {"files": {}}
    if idx_path.exists():
        try:
            raw = json.loads(idx_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                previous = raw
        except json.JSONDecodeError:
            previous = {"files": {}}
    prev_files = previous.get("files", {})
    if not isinstance(prev_files, dict):
        prev_files = {}

    daily_dir = workspace_root / DAILY_DIR
    files = sorted(daily_dir.glob("*.md"), reverse=True) if daily_dir.exists() else []
    selected = files[: max(0, int(max_days))]
    keep_keys = set()
    entries: dict[str, Any] = {}
    updated = 0

    for path in selected:
        key = path.stem
        keep_keys.add(key)
        st = path.stat()
        mtime_ns = int(st.st_mtime_ns)
        size = int(st.st_size)
        old = prev_files.get(key, {})
        if (
            isinstance(old, dict)
            and int(old.get("mtime_ns", -1)) == mtime_ns
            and int(old.get("size", -1)) == size
            and isinstance(old.get("tokens"), list)
        ):
            entries[key] = old
            continue

        text = path.read_text(encoding="utf-8")
        tokens = _token_list_for_index(text)
        entries[key] = {
            "path": f"{DAILY_DIR}/{path.name}",
            "mtime_ns": mtime_ns,
            "size": size,
            "tokens": tokens,
        }
        updated += 1

    for key in list(prev_files.keys()):
        if key not in keep_keys:
            updated += 1

    payload = {"version": 1, "updated_at": now_iso(), "files": entries}
    idx_path.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")
    return {"index_path": str(idx_path), "total_files": len(entries), "updated": updated}


def _archive_hits_from_index(
    workspace_root: Path,
    query_tokens: set[str],
    hot_paths: set[str],
    limit: int,
    max_days: int = 365,
) -> list[dict[str, Any]]:
    rebuild_daily_memory_index(workspace_root, max_days=max_days)
    idx_path = daily_index_file(workspace_root)
    try:
        payload = json.loads(idx_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    files = payload.get("files", {})
    if not isinstance(files, dict):
        return []

    rows: list[dict[str, Any]] = []
    for day, meta in files.items():
        if not isinstance(meta, dict):
            continue
        rel = str(meta.get("path", ""))
        if not rel:
            continue
        full = str(workspace_root / rel)
        if full in hot_paths:
            continue
        tokens = meta.get("tokens", [])
        if not isinstance(tokens, list):
            continue
        token_set = {str(tok) for tok in tokens}
        score = sum(1 for tok in query_tokens if tok in token_set)
        if score <= 0:
            continue
        rows.append(
            {
                "scope": "daily_archive",
                "path": full,
                "score": score,
                "day": str(day),
            }
        )
    rows.sort(key=lambda x: (int(x["score"]), str(x["day"])), reverse=True)
    return rows[:limit]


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
    search_archive: bool = True,
    archive_limit: int = 3,
    archive_max_days: int = 365,
) -> list[dict[str, Any]]:
    tokens = tokenize_query(query)
    rows: list[dict[str, Any]] = []
    hot_paths: set[str] = set()
    for scope, path in collect_memory_sources(
        workspace_root,
        project,
        daily_days=daily_days,
        include_project_index=include_project_index,
    ):
        text = read_text_if_exists(path)
        if not text:
            continue
        hot_paths.add(str(path))
        score = score_memory(text, tokens)
        if score <= 0:
            continue
        preview = textwrap.shorten(" ".join(text.split()), width=260, placeholder="...")
        rows.append({"scope": scope, "path": str(path), "score": score, "preview": preview})

    if search_archive and len(rows) < limit and tokens:
        remain = max(0, min(limit - len(rows), archive_limit))
        if remain > 0:
            for item in _archive_hits_from_index(
                workspace_root,
                query_tokens=tokens,
                hot_paths=hot_paths,
                limit=remain,
                max_days=archive_max_days,
            ):
                text = read_text_if_exists(Path(item["path"]))
                if not text:
                    continue
                preview = textwrap.shorten(" ".join(text.split()), width=260, placeholder="...")
                rows.append(
                    {
                        "scope": item["scope"],
                        "path": item["path"],
                        "score": item["score"],
                        "preview": preview,
                    }
                )

    rows.sort(key=lambda x: x["score"], reverse=True)
    return rows[:limit]
