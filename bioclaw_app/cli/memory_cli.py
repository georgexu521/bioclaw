import argparse
import getpass
import json

from bioclaw_app.core.audit import append_audit
from bioclaw_app.core.constants import AUDIT_FILE, CONFIG_DIR, RUNS_DIR
from bioclaw_app.core.memory import (
    daily_memory_file,
    long_term_file,
    project_memory_file,
    rebuild_daily_memory_index,
    search_memory,
)
from bioclaw_app.core.time_utils import now_iso, today_date
from bioclaw_app.core.workspace import ensure_dir, workspace_from_value


def cmd_logs(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    path = root / CONFIG_DIR / AUDIT_FILE
    if not path.exists():
        print("No audit log found.")
        return 0
    lines = path.read_text(encoding="utf-8").splitlines()
    tail = lines[-args.tail :] if args.tail > 0 else lines
    for line in tail:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            print(line)
            continue
        print(
            f"{row.get('ts')} | {row.get('action')} | {row.get('status')} | "
            f"exit={row.get('exit_code')} | user={row.get('user')}"
        )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    runs_dir = root / CONFIG_DIR / RUNS_DIR
    if not runs_dir.exists():
        print("No runs directory found.")
        return 0
    files = sorted(runs_dir.glob("*.json"))
    if not files:
        print("No recorded runs.")
        return 0
    show = files[-args.tail :] if args.tail > 0 else files
    for path in show:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print(f"{path.name} | invalid metadata")
            continue
        print(f"{path.name} | pipeline={data.get('pipeline')} | ts={data.get('ts')}")
    return 0


def cmd_remember_add(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    text = args.text.strip()
    if not text:
        raise RuntimeError("Empty memory text.")
    if args.scope == "longterm":
        path = long_term_file(root)
    elif args.scope == "daily":
        path = daily_memory_file(root)
    elif args.scope == "project":
        if not args.project:
            raise RuntimeError("--project is required for project scope.")
        path = project_memory_file(root, args.project)
    else:
        raise RuntimeError(f"Unsupported scope: {args.scope}")
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## {now_iso()}\n{text}\n")
    append_audit(
        root,
        {
            "ts": now_iso(),
            "user": getpass.getuser(),
            "action": "remember:add",
            "status": "success",
            "exit_code": 0,
            "scope": args.scope,
            "path": str(path),
        },
    )
    print(f"Wrote memory to: {path}")
    return 0


def cmd_remember_search(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    rows = search_memory(root, query=args.query, project=args.project, limit=args.limit)
    if not rows:
        print("No memory matches.")
        return 0
    for row in rows:
        print(f"[{row['scope']}] score={row['score']} {row['path']}")
        print(f"  {row['preview']}")
    return 0


def cmd_remember_get(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    if args.scope == "longterm":
        path = long_term_file(root)
    elif args.scope == "daily":
        day = args.date or today_date()
        path = daily_memory_file(root, day)
    elif args.scope == "project":
        if not args.project:
            raise RuntimeError("--project is required for project scope.")
        path = project_memory_file(root, args.project)
    else:
        raise RuntimeError(f"Unsupported scope: {args.scope}")
    if not path.exists():
        print(f"Memory not found: {path}")
        return 1
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_remember_reindex(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    result = rebuild_daily_memory_index(root, max_days=args.max_days)
    print(
        f"Reindexed daily memory: files={result['total_files']} updated={result['updated']} "
        f"path={result['index_path']}"
    )
    return 0


def register_memory_parsers(subparsers: argparse._SubParsersAction) -> None:
    logp = subparsers.add_parser("logs", help="Show audit logs")
    logp.add_argument("--workspace", help="Workspace root path")
    logp.add_argument("--tail", type=int, default=20, help="Tail count (0 for all)")
    logp.set_defaults(func=cmd_logs)

    stp = subparsers.add_parser("status", help="Show recent run metadata")
    stp.add_argument("--workspace", help="Workspace root path")
    stp.add_argument("--tail", type=int, default=20, help="Tail count (0 for all)")
    stp.set_defaults(func=cmd_status)

    remp = subparsers.add_parser("remember", help="Memory operations")
    remsub = remp.add_subparsers(dest="remember_cmd", required=True)

    addp = remsub.add_parser("add", help="Add a memory entry")
    addp.add_argument("--workspace", help="Workspace root path")
    addp.add_argument("--scope", choices=["longterm", "daily", "project"], default="daily")
    addp.add_argument("--project", help="Project name for project scope")
    addp.add_argument("text", help="Memory text")
    addp.set_defaults(func=cmd_remember_add)

    srchp = remsub.add_parser("search", help="Search memory")
    srchp.add_argument("--workspace", help="Workspace root path")
    srchp.add_argument("--project", help="Project name")
    srchp.add_argument("--limit", type=int, default=5, help="Maximum hits")
    srchp.add_argument("query", help="Search query")
    srchp.set_defaults(func=cmd_remember_search)

    getp = remsub.add_parser("get", help="Read memory file")
    getp.add_argument("--workspace", help="Workspace root path")
    getp.add_argument("--scope", choices=["longterm", "daily", "project"], default="daily")
    getp.add_argument("--project", help="Project name for project scope")
    getp.add_argument("--date", help="Date for daily scope (YYYY-MM-DD)")
    getp.set_defaults(func=cmd_remember_get)

    ridxp = remsub.add_parser("reindex", help="Rebuild archive index for daily memory")
    ridxp.add_argument("--workspace", help="Workspace root path")
    ridxp.add_argument("--max-days", type=int, default=365, help="Maximum daily files to index")
    ridxp.set_defaults(func=cmd_remember_reindex)
