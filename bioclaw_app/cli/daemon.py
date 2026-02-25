import argparse
import time
from pathlib import Path
from typing import Any, cast

from bioclaw_app.core.policy import validate_exec_command
from bioclaw_app.core.shell_guard import validate_command_workspace
from bioclaw_app.core.time_utils import now_iso
from bioclaw_app.core.workspace import load_config, workspace_from_value
from bioclaw_app.daemon.protocol import send_request
from bioclaw_app.daemon.service import daemon_endpoint_path, daemon_socket_path, run_daemon_forever


def cmd_daemon_start(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    socket_path = daemon_socket_path(root)
    print(f"Starting bioclaw daemon (preferred socket): {socket_path}")
    run_daemon_forever(root)
    return 0


def _daemon_call(workspace_value: str | None, payload: dict[str, object]) -> dict[str, object]:
    root = workspace_from_value(workspace_value)
    endpoint = daemon_endpoint_path(root)
    try:
        response = send_request(endpoint, payload)
    except RuntimeError as exc:
        detail = str(exc)
        guidance = (
            f"{detail}\n"
            f"Next step: start daemon first -> `bioclaw daemon start --workspace {root}`\n"
            f"If daemon is already running, verify endpoint/socket under `{root / '.bioclaw' / 'daemon'}`."
        )
        raise RuntimeError(guidance) from exc
    if not response.get("ok"):
        err = str(response.get("error", "daemon request failed"))
        raise RuntimeError(
            f"{err}\n"
            f"Next step: run `bioclaw daemon jobs --workspace {root}` to inspect queue status."
        )
    return response


def cmd_daemon_submit(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    validate_exec_command(args.command, cfg)
    validate_command_workspace(args.command, root)
    payload = {
        "action": "submit",
        "command": args.command,
        "project": args.project,
        "timeout_sec": args.timeout_sec,
        "cpu_seconds": args.cpu_seconds,
        "memory_mb": args.memory_mb,
        "priority": args.priority,
        "job_action": "daemon:exec",
    }
    resp = _daemon_call(args.workspace, payload)
    job = cast(dict[str, Any], resp["job"])
    print(f"Submitted job: {job['job_id']} status={job['status']}")
    return 0


def cmd_daemon_jobs(args: argparse.Namespace) -> int:
    payload = {
        "action": "jobs",
        "limit": args.limit,
        "status": args.status,
        "sort_by": args.sort_by,
        "order": args.order,
    }

    def _print_once() -> None:
        resp = _daemon_call(args.workspace, payload)
        jobs = cast(list[dict[str, Any]], resp.get("jobs", []))
        if not jobs:
            print("No jobs.")
            return
        for job in jobs:
            print(
                f"{job.get('job_id')} | {job.get('status')} | exit={job.get('exit_code')} | "
                f"prio={job.get('priority')} | project={job.get('project')} | cmd={job.get('command')}"
            )

    if not args.watch:
        _print_once()
        return 0

    if args.interval <= 0:
        raise RuntimeError("--interval must be greater than 0.")
    try:
        while True:
            print(f"--- {now_iso()} ---")
            _print_once()
            print("")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    return 0


def cmd_daemon_job(args: argparse.Namespace) -> int:
    resp = _daemon_call(args.workspace, {"action": "job", "job_id": args.job_id})
    job = cast(dict[str, Any], resp["job"])
    print(
        f"{job.get('job_id')} | {job.get('status')} | exit={job.get('exit_code')} | "
        f"project={job.get('project')}"
    )
    print(f"command: {job.get('command')}")
    print(f"priority: {job.get('priority')}")
    print(f"created_at: {job.get('created_at')}")
    print(f"started_at: {job.get('started_at')}")
    print(f"finished_at: {job.get('finished_at')}")
    print(f"log_path: {job.get('log_path')}")
    if args.tail and args.tail > 0:
        log_path = job.get("log_path")
        if log_path and Path(log_path).exists():
            lines = Path(log_path).read_text(encoding="utf-8").splitlines()
            print("--- log tail ---")
            for line in lines[-args.tail :]:
                print(line)
        else:
            print("No log file found.")
    return 0


def cmd_daemon_stop(args: argparse.Namespace) -> int:
    resp = _daemon_call(args.workspace, {"action": "stop"})
    print(str(resp.get("message", "stopping")))
    return 0


def cmd_daemon_cancel(args: argparse.Namespace) -> int:
    resp = _daemon_call(args.workspace, {"action": "cancel", "job_id": args.job_id})
    job = cast(dict[str, Any], resp["job"])
    print(f"{job.get('job_id')} | status={job.get('status')}")
    return 0


def cmd_daemon_retry(args: argparse.Namespace) -> int:
    resp = _daemon_call(args.workspace, {"action": "retry", "job_id": args.job_id})
    job = cast(dict[str, Any], resp["job"])
    print(f"Retried as: {job.get('job_id')} (from {job.get('retried_from')})")
    return 0


def register_daemon_parser(subparsers: argparse._SubParsersAction) -> None:
    daemonp = subparsers.add_parser("daemon", help="Daemon operations")
    dsub = daemonp.add_subparsers(dest="daemon_cmd", required=True)

    dstart = dsub.add_parser("start", help="Start bioclaw daemon in foreground")
    dstart.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    dstart.set_defaults(func=cmd_daemon_start)

    dsubmit = dsub.add_parser("submit", help="Submit command to daemon queue")
    dsubmit.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    dsubmit.add_argument("--project", help="Project name for memory retrieval")
    dsubmit.add_argument("--timeout-sec", type=int, help="Timeout override")
    dsubmit.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    dsubmit.add_argument("--memory-mb", type=int, help="Memory limit override")
    dsubmit.add_argument("--priority", type=int, default=100, help="Queue priority (lower runs first)")
    dsubmit.add_argument("command", help="Shell command to enqueue")
    dsubmit.set_defaults(func=cmd_daemon_submit)

    djobs = dsub.add_parser("jobs", help="List daemon jobs")
    djobs.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    djobs.add_argument("--limit", type=int, default=20, help="Maximum jobs to list")
    djobs.add_argument(
        "--status",
        choices=["queued", "running", "canceling", "canceled", "success", "failed", "timeout"],
        help="Filter by job status",
    )
    djobs.add_argument(
        "--sort-by",
        choices=["created_at", "priority", "status"],
        default="created_at",
        help="Sort field",
    )
    djobs.add_argument(
        "--order",
        choices=["asc", "desc"],
        default="asc",
        help="Sort direction",
    )
    djobs.add_argument("--watch", action="store_true", help="Refresh output continuously")
    djobs.add_argument("--interval", type=int, default=2, help="Watch refresh interval in seconds")
    djobs.set_defaults(func=cmd_daemon_jobs)

    djob = dsub.add_parser("job", help="Show daemon job details")
    djob.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    djob.add_argument("--tail", type=int, default=0, help="Show last N lines from job log")
    djob.add_argument("job_id", help="Job ID")
    djob.set_defaults(func=cmd_daemon_job)

    dcancel = dsub.add_parser("cancel", help="Cancel daemon job")
    dcancel.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    dcancel.add_argument("job_id", help="Job ID")
    dcancel.set_defaults(func=cmd_daemon_cancel)

    dretry = dsub.add_parser("retry", help="Retry failed/canceled/timeout job")
    dretry.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    dretry.add_argument("job_id", help="Job ID")
    dretry.set_defaults(func=cmd_daemon_retry)

    dstop = dsub.add_parser("stop", help="Stop daemon")
    dstop.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    dstop.set_defaults(func=cmd_daemon_stop)
