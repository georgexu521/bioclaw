import argparse
import json
import time

from bioclaw_app.core.heartbeat import read_heartbeat_history, run_heartbeat_if_due
from bioclaw_app.core.workspace import load_config, workspace_from_value, write_config


def _print_row(row: dict[str, object]) -> None:
    ts = str(row.get("ts", ""))
    status = str(row.get("status", ""))
    warn_count = int(row.get("warn_count", 0) or 0)
    print(f"{ts} | status={status} warn_count={warn_count}")
    checks = row.get("checks")
    if isinstance(checks, list):
        for item in checks:
            if not isinstance(item, dict):
                continue
            print(f"  - {item.get('name')}: {item.get('status')} | {item.get('detail')}")


def cmd_heartbeat_run(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    row = run_heartbeat_if_due(root, cfg, force=bool(args.force))
    if row is None:
        print("Heartbeat skipped (disabled or not due). Use --force to run immediately.")
        return 0
    _print_row(row)
    return 0


def cmd_heartbeat_status(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    rows = read_heartbeat_history(root, tail=args.tail)
    if not rows:
        print("No heartbeat history found.")
        return 0
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    for row in rows:
        _print_row(row)
    return 0


def cmd_heartbeat_watch(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    interval = max(10, int(args.interval_sec))
    ticks = max(0, int(args.ticks))

    count = 0
    try:
        while True:
            row = run_heartbeat_if_due(root, cfg, force=True)
            if row:
                _print_row(row)
            count += 1
            if ticks and count >= ticks:
                break
            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    return 0


def cmd_heartbeat_set(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    hb = cfg.get("heartbeat", {})
    if not isinstance(hb, dict):
        hb = {}

    if args.enabled is not None:
        hb["enabled"] = bool(args.enabled)
    if args.interval_sec is not None:
        hb["interval_sec"] = max(60, int(args.interval_sec))
    if args.min_free_gb is not None:
        hb["min_free_gb"] = max(1, int(args.min_free_gb))
    if args.max_queue_warn is not None:
        hb["max_queue_warn"] = max(1, int(args.max_queue_warn))
    if args.warn_on_failed_jobs is not None:
        hb["warn_on_failed_jobs"] = bool(args.warn_on_failed_jobs)

    cfg["heartbeat"] = hb
    write_config(root, cfg)
    print(
        "Updated heartbeat config: "
        f"enabled={hb.get('enabled', False)} interval_sec={hb.get('interval_sec', 1800)} "
        f"min_free_gb={hb.get('min_free_gb', 10)} max_queue_warn={hb.get('max_queue_warn', 20)} "
        f"warn_on_failed_jobs={hb.get('warn_on_failed_jobs', True)}"
    )
    return 0


def register_heartbeat_parser(subparsers: argparse._SubParsersAction) -> None:
    hbp = subparsers.add_parser("heartbeat", help="Heartbeat checks for workspace runtime health")
    hbsub = hbp.add_subparsers(dest="heartbeat_cmd", required=True)

    hbrun = hbsub.add_parser("run", help="Run heartbeat if due")
    hbrun.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    hbrun.add_argument("--force", action="store_true", help="Run heartbeat regardless of due interval")
    hbrun.set_defaults(func=cmd_heartbeat_run)

    hbstatus = hbsub.add_parser("status", help="Show recent heartbeat history")
    hbstatus.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    hbstatus.add_argument("--tail", type=int, default=10, help="Tail count (0 for all)")
    hbstatus.add_argument("--json", action="store_true", help="Print raw JSON rows")
    hbstatus.set_defaults(func=cmd_heartbeat_status)

    hbwatch = hbsub.add_parser("watch", help="Run heartbeat repeatedly")
    hbwatch.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    hbwatch.add_argument("--interval-sec", type=int, default=30, help="Sleep seconds between runs")
    hbwatch.add_argument("--ticks", type=int, default=0, help="Stop after N runs (0 = infinite)")
    hbwatch.set_defaults(func=cmd_heartbeat_watch)

    hbset = hbsub.add_parser("set", help="Update heartbeat settings in workspace config")
    hbset.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    hbset.add_argument("--enabled", action=argparse.BooleanOptionalAction, default=None, help="Enable heartbeat")
    hbset.add_argument("--interval-sec", type=int, help="Heartbeat interval seconds (>=60)")
    hbset.add_argument("--min-free-gb", type=int, help="Warn when free disk below this GB")
    hbset.add_argument("--max-queue-warn", type=int, help="Warn when queued jobs exceed this value")
    hbset.add_argument(
        "--warn-on-failed-jobs",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Warn when daemon has failed/timeout jobs",
    )
    hbset.set_defaults(func=cmd_heartbeat_set)
