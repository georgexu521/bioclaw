import argparse
import getpass
import json
import time
import sys
from pathlib import Path

from bioclaw_app.core.audit import append_audit
from bioclaw_app.core.constants import (
    AUDIT_FILE,
    CONFIG_DIR,
    DAILY_DIR,
    LONG_TERM_FILE,
    PROJECTS_DIR,
    RUNS_DIR,
)
from bioclaw_app.core.doctor import run_doctor
from bioclaw_app.core.executor import run_command
from bioclaw_app.core.install_guide import build_install_guide
from bioclaw_app.core.memory import (
    append_daily_memory,
    daily_memory_file,
    long_term_file,
    project_memory_file,
    search_memory,
)
from bioclaw_app.core.metadata import detect_tool_versions, hash_file, save_run_metadata
from bioclaw_app.core.policy import DEFAULT_DENIED_PATTERNS, validate_exec_command
from bioclaw_app.core.report import build_pipeline_report, write_pipeline_report
from bioclaw_app.core.time_utils import now_iso, today_date
from bioclaw_app.core.workspace import (
    ensure_dir,
    load_config,
    resolve_inside,
    resolve_output_inside,
    workspace_from_value,
    write_config,
)
from bioclaw_app.daemon.protocol import send_request
from bioclaw_app.daemon.service import daemon_endpoint_path, daemon_socket_path, run_daemon_forever
from bioclaw_app.pipelines.builtin import default_pipelines


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    ensure_dir(root)
    cfg_path = root / CONFIG_DIR / "config.json"
    if cfg_path.exists() and not args.force:
        print(f"Workspace already initialized: {root}", file=sys.stderr)
        print("Use --force to overwrite config.", file=sys.stderr)
        return 1

    config = {
        "version": 1,
        "workspace_root": str(root),
        "resource_limits": {
            "timeout_sec": args.timeout_sec,
            "cpu_seconds": args.cpu_seconds,
            "memory_mb": args.memory_mb,
            "max_concurrency": args.max_concurrency,
        },
        "memory": {
            "auto_daily_append": True,
            "search_default_limit": 5,
        },
        "execution_policy": {
            "enforce_safe_exec": True,
            "denied_patterns": DEFAULT_DENIED_PATTERNS,
        },
        "pipelines": default_pipelines(),
    }
    write_config(root, config)
    ensure_dir(root / CONFIG_DIR / "audit")
    ensure_dir(root / CONFIG_DIR / "runs")
    ensure_dir(root / DAILY_DIR)
    ensure_dir(root / PROJECTS_DIR)
    lt = root / LONG_TERM_FILE
    if not lt.exists():
        lt.write_text(
            "# Long-term Memory\n\nStable preferences, constraints, and recurring decisions.\n",
            encoding="utf-8",
        )
    append_daily_memory(root, "init", f"Initialized workspace at `{root}`")
    append_audit(
        root,
        {
            "ts": now_iso(),
            "user": getpass.getuser(),
            "action": "init",
            "status": "success",
            "exit_code": 0,
            "workspace_root": str(root),
        },
    )
    print(f"Initialized bioclaw workspace: {root}")
    return 0


def cmd_exec(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    validate_exec_command(args.command, cfg)
    timeout = args.timeout_sec or cfg["resource_limits"]["timeout_sec"]
    cpu = args.cpu_seconds or cfg["resource_limits"]["cpu_seconds"]
    mem = args.memory_mb or cfg["resource_limits"]["memory_mb"]
    mem_limit = cfg.get("memory", {}).get("search_default_limit", 5)
    return run_command(
        workspace_root=root,
        command=args.command,
        timeout_sec=timeout,
        cpu_seconds=cpu,
        memory_mb=mem,
        project=args.project,
        action="exec",
        memory_limit=mem_limit,
    )


def cmd_doctor(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    checks = run_doctor(root, cfg, min_free_gb=args.min_free_gb)
    for check in checks:
        print(f"{check.status:4} | {check.name:22} | {check.detail}")
    fail_count = sum(1 for c in checks if c.status == "FAIL")
    warn_count = sum(1 for c in checks if c.status == "WARN")
    pass_count = sum(1 for c in checks if c.status == "PASS")
    print(f"Summary: PASS={pass_count} WARN={warn_count} FAIL={fail_count}")
    if fail_count > 0:
        return 2
    if args.strict and warn_count > 0:
        return 1
    return 0


def cmd_daemon_start(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    socket_path = daemon_socket_path(root)
    print(f"Starting bioclaw daemon (preferred socket): {socket_path}")
    run_daemon_forever(root)
    return 0


def _daemon_call(workspace_value: str | None, payload: dict[str, object]) -> dict[str, object]:
    root = workspace_from_value(workspace_value)
    response = send_request(daemon_endpoint_path(root), payload)
    if not response.get("ok"):
        raise RuntimeError(str(response.get("error", "daemon request failed")))
    return response


def cmd_daemon_submit(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    validate_exec_command(args.command, cfg)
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
    job = resp["job"]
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
        jobs = resp.get("jobs", [])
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
    job = resp["job"]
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
    job = resp["job"]
    print(f"{job.get('job_id')} | status={job.get('status')}")
    return 0


def cmd_daemon_retry(args: argparse.Namespace) -> int:
    resp = _daemon_call(args.workspace, {"action": "retry", "job_id": args.job_id})
    job = resp["job"]
    print(f"Retried as: {job.get('job_id')} (from {job.get('retried_from')})")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    name = args.pipeline
    tpl = cfg.get("pipelines", {}).get(name)
    if not tpl:
        raise RuntimeError(f"Unknown pipeline: {name}")
    params: dict[str, str] = {}
    for kv in args.param:
        if "=" not in kv:
            raise RuntimeError(f"Invalid --param format: {kv}. Use key=value.")
        k, v = kv.split("=", 1)
        params[k] = v

    for k, v in list(params.items()):
        checked = resolve_output_inside(root, v) if k.startswith("output_") else resolve_inside(root, v)
        params[k] = str(checked)

    try:
        command = tpl.format(**params)
    except KeyError as exc:
        raise RuntimeError(f"Missing required pipeline parameter: {exc}") from exc

    timeout = args.timeout_sec or cfg["resource_limits"]["timeout_sec"]
    cpu = args.cpu_seconds or cfg["resource_limits"]["cpu_seconds"]
    mem = args.memory_mb or cfg["resource_limits"]["memory_mb"]
    mem_limit = cfg.get("memory", {}).get("search_default_limit", 5)

    input_hashes: dict[str, str] = {}
    for k, v in params.items():
        if k.startswith("output_"):
            continue
        p = Path(v)
        if p.exists() and p.is_file():
            input_hashes[k] = hash_file(p)

    versions = detect_tool_versions(command)
    meta = {
        "ts": now_iso(),
        "pipeline": name,
        "project": args.project,
        "params": params,
        "command": command,
        "tool_versions": versions,
        "input_hashes": input_hashes,
    }
    meta_path = save_run_metadata(root, meta)

    exit_code = run_command(
        workspace_root=root,
        command=command,
        timeout_sec=timeout,
        cpu_seconds=cpu,
        memory_mb=mem,
        project=args.project,
        action=f"run:{name}",
        memory_limit=mem_limit,
        extra={"pipeline": name, "params": params, "run_meta": str(meta_path)},
    )
    print(f"Run metadata: {meta_path}")
    return exit_code


def _prompt_if_missing(current: str | None, label: str, default: str | None = None) -> str:
    if current:
        return current
    if not sys.stdin.isatty():
        raise RuntimeError(f"Missing required value: {label}")
    prompt = f"{label}"
    if default:
        prompt += f" [{default}]"
    prompt += ": "
    value = input(prompt).strip()
    if not value and default is not None:
        value = default
    if not value:
        raise RuntimeError(f"Missing required value: {label}")
    return value


def _prompt_yes_no(question: str, default_yes: bool = True) -> bool:
    if not sys.stdin.isatty():
        return default_yes
    suffix = "[Y/n]" if default_yes else "[y/N]"
    raw = input(f"{question} {suffix}: ").strip().lower()
    if raw == "":
        return default_yes
    return raw in ("y", "yes")


def cmd_wizard_qc(args: argparse.Namespace) -> int:
    workspace = args.workspace
    input_path = _prompt_if_missing(args.input, "FASTQ input path (inside workspace)")
    output_dir = _prompt_if_missing(args.output_dir, "QC output directory", default="results/qc")
    project = args.project
    if sys.stdin.isatty() and not project:
        maybe_project = input("Project name (optional): ").strip()
        project = maybe_project or None
    run_now = args.run_now
    if sys.stdin.isatty() and not args.no_prompt:
        run_now = _prompt_yes_no("Run QC now?", default_yes=True)
    if not run_now:
        print("Wizard prepared parameters:")
        print(f"  input={input_path}")
        print(f"  output_dir={output_dir}")
        if project:
            print(f"  project={project}")
        print("To execute later:")
        cmd = f'python3 bioclaw.py run qc --param input={input_path} --param output_dir={output_dir}'
        if project:
            cmd += f" --project {project}"
        if workspace:
            cmd += f" --workspace {workspace}"
        print(f"  {cmd}")
        return 0

    run_args = argparse.Namespace(
        workspace=workspace,
        project=project,
        timeout_sec=args.timeout_sec,
        cpu_seconds=args.cpu_seconds,
        memory_mb=args.memory_mb,
        pipeline="qc",
        param=[f"input={input_path}", f"output_dir={output_dir}"],
    )
    return cmd_run(run_args)


def cmd_wizard_align(args: argparse.Namespace) -> int:
    workspace = args.workspace
    reference = _prompt_if_missing(args.reference, "Reference path (inside workspace)")
    input_r1 = _prompt_if_missing(args.input_r1, "FASTQ R1 path (inside workspace)")
    input_r2 = _prompt_if_missing(args.input_r2, "FASTQ R2 path (inside workspace)")
    output_sam = _prompt_if_missing(args.output_sam, "Output SAM path", default="results/align/output.sam")
    project = args.project
    if sys.stdin.isatty() and not project:
        maybe_project = input("Project name (optional): ").strip()
        project = maybe_project or None
    run_now = args.run_now
    if sys.stdin.isatty() and not args.no_prompt:
        run_now = _prompt_yes_no("Run alignment now?", default_yes=True)
    if not run_now:
        print("Wizard prepared parameters:")
        print(f"  reference={reference}")
        print(f"  input_r1={input_r1}")
        print(f"  input_r2={input_r2}")
        print(f"  output_sam={output_sam}")
        if project:
            print(f"  project={project}")
        print("To execute later:")
        cmd = (
            "python3 bioclaw.py run align "
            f"--param reference={reference} --param input_r1={input_r1} "
            f"--param input_r2={input_r2} --param output_sam={output_sam}"
        )
        if project:
            cmd += f" --project {project}"
        if workspace:
            cmd += f" --workspace {workspace}"
        print(f"  {cmd}")
        return 0

    run_args = argparse.Namespace(
        workspace=workspace,
        project=project,
        timeout_sec=args.timeout_sec,
        cpu_seconds=args.cpu_seconds,
        memory_mb=args.memory_mb,
        pipeline="align",
        param=[
            f"reference={reference}",
            f"input_r1={input_r1}",
            f"input_r2={input_r2}",
            f"output_sam={output_sam}",
        ],
    )
    return cmd_run(run_args)


def _ensure_pipeline_template(workspace: str | None, pipeline_name: str) -> None:
    root = workspace_from_value(workspace)
    cfg = load_config(root)
    pipelines = cfg.setdefault("pipelines", {})
    defaults = default_pipelines()
    if pipeline_name in pipelines:
        return
    if pipeline_name not in defaults:
        raise RuntimeError(f"No default template for pipeline: {pipeline_name}")
    pipelines[pipeline_name] = defaults[pipeline_name]
    write_config(root, cfg)
    print(f"Added missing pipeline template `{pipeline_name}` into {root / CONFIG_DIR / 'config.json'}")


def cmd_wizard_variant(args: argparse.Namespace) -> int:
    workspace = args.workspace
    reference = _prompt_if_missing(args.reference, "Reference path (inside workspace)")
    input_bam = _prompt_if_missing(args.input_bam, "Input BAM path (inside workspace)")
    output_vcf = _prompt_if_missing(args.output_vcf, "Output VCF path", default="results/variant/output.vcf.gz")
    project = args.project
    if sys.stdin.isatty() and not project:
        maybe_project = input("Project name (optional): ").strip()
        project = maybe_project or None
    run_now = args.run_now
    if sys.stdin.isatty() and not args.no_prompt:
        run_now = _prompt_yes_no("Run variant calling now?", default_yes=True)
    if not run_now:
        print("Wizard prepared parameters:")
        print(f"  reference={reference}")
        print(f"  input_bam={input_bam}")
        print(f"  output_vcf={output_vcf}")
        if project:
            print(f"  project={project}")
        print("To execute later:")
        cmd = (
            "python3 bioclaw.py run variant "
            f"--param reference={reference} --param input_bam={input_bam} "
            f"--param output_vcf={output_vcf}"
        )
        if project:
            cmd += f" --project {project}"
        if workspace:
            cmd += f" --workspace {workspace}"
        print(f"  {cmd}")
        return 0

    _ensure_pipeline_template(workspace, "variant")
    run_args = argparse.Namespace(
        workspace=workspace,
        project=project,
        timeout_sec=args.timeout_sec,
        cpu_seconds=args.cpu_seconds,
        memory_mb=args.memory_mb,
        pipeline="variant",
        param=[
            f"reference={reference}",
            f"input_bam={input_bam}",
            f"output_vcf={output_vcf}",
        ],
    )
    return cmd_run(run_args)


def cmd_wizard_report(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    content = build_pipeline_report(root, project=args.project, limit=args.limit)
    output = args.output
    if not output:
        stamp = now_iso().replace(":", "").replace("+", "_").replace("-", "")
        output = f"reports/pipeline-report-{stamp}.md"
    output_path = root / output if not Path(output).is_absolute() else Path(output)
    write_pipeline_report(content, output_path)
    print(f"Report written: {output_path}")
    if args.print:
        print("")
        print(content)
    return 0


def cmd_wizard_install_tools(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    guide = build_install_guide(cfg)
    print(f"Workspace: {root}")
    print(f"Linux distro: {guide['linux_distro']}")
    print(f"Detected package manager: {guide['pkg_manager']}")
    missing = guide["missing_tools"]
    if not missing:
        print("All required tools are already available in PATH.")
        return 0
    print("Missing tools:")
    for tool in missing:
        print(f"- {tool}")
    print("")
    print("Suggested install command (not executed):")
    print(guide["suggested_command"])
    if args.show_doctor:
        print("")
        print("Tip: run `python3 bioclaw.py doctor --workspace "
              f"{root}` after installing tools.")
    return 0


def cmd_wizard_setup_project(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    project = args.project
    if not project and sys.stdin.isatty() and not args.no_prompt:
        project = input("Project name (optional, default: workspace root): ").strip() or None
    base_dir = root / "projects" / project if project else root
    dirs = [
        base_dir / "data" / "raw",
        base_dir / "data" / "processed",
        base_dir / "refs",
        base_dir / "results" / "qc",
        base_dir / "results" / "align",
        base_dir / "results" / "variant",
        base_dir / "reports",
        base_dir / "logs",
    ]
    for d in dirs:
        ensure_dir(d)

    readme = base_dir / "PROJECT_README.md"
    if not readme.exists() or args.overwrite:
        title = f"Project: {project}" if project else "Project Workspace"
        readme.write_text(
            "\n".join(
                [
                    f"# {title}",
                    "",
                    "## Suggested Layout",
                    "- `data/raw/`: original sequencing files",
                    "- `data/processed/`: cleaned/intermediate files",
                    "- `refs/`: reference genome and indices",
                    "- `results/qc/`: QC outputs",
                    "- `results/align/`: alignment outputs",
                    "- `results/variant/`: variant calling outputs",
                    "- `reports/`: summary markdown reports",
                    "- `logs/`: extra project logs",
                    "",
                    "## Suggested First Steps",
                    "1. Run `python3 bioclaw.py doctor --workspace <workspace>`",
                    "2. Run `python3 bioclaw.py wizard install-tools --workspace <workspace>` if tools are missing",
                    "3. Start with `wizard qc`, then `wizard align`, then `wizard variant`",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    print(f"Project scaffold created: {base_dir}")
    for d in dirs:
        print(f"- {d}")
    print(f"- {readme}")
    return 0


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bioclaw",
        description="Bioinformatics workspace-constrained agent CLI",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    initp = sub.add_parser("init", help="Initialize a bioclaw workspace")
    initp.add_argument("--workspace", default=".", help="Workspace root path")
    initp.add_argument("--force", action="store_true", help="Overwrite existing config")
    initp.add_argument("--timeout-sec", type=int, default=7200, help="Default command timeout")
    initp.add_argument("--cpu-seconds", type=int, default=3600, help="CPU time limit per command")
    initp.add_argument("--memory-mb", type=int, default=16384, help="Address space limit per command")
    initp.add_argument("--max-concurrency", type=int, default=1, help="Reserved for scheduler")
    initp.set_defaults(func=cmd_init)

    execp = sub.add_parser("exec", help="Execute a command in workspace")
    execp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    execp.add_argument("--project", help="Project name for memory retrieval")
    execp.add_argument("--timeout-sec", type=int, help="Timeout override")
    execp.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    execp.add_argument("--memory-mb", type=int, help="Memory limit override")
    execp.add_argument("command", help="Shell command to execute")
    execp.set_defaults(func=cmd_exec)

    docp = sub.add_parser("doctor", help="Run environment and workspace health checks")
    docp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    docp.add_argument("--min-free-gb", type=int, default=10, help="Minimum free disk threshold in GB")
    docp.add_argument("--strict", action="store_true", help="Return non-zero on warnings")
    docp.set_defaults(func=cmd_doctor)

    runp = sub.add_parser("run", help="Run built-in pipeline")
    runp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    runp.add_argument("--project", help="Project name for memory retrieval")
    runp.add_argument("--timeout-sec", type=int, help="Timeout override")
    runp.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    runp.add_argument("--memory-mb", type=int, help="Memory limit override")
    runp.add_argument("pipeline", help="Pipeline name (qc|align)")
    runp.add_argument("--param", action="append", default=[], help="Pipeline params as key=value")
    runp.set_defaults(func=cmd_run)

    wizp = sub.add_parser("wizard", help="Interactive guided workflows")
    wizsub = wizp.add_subparsers(dest="wizard_cmd", required=True)

    wizqc = wizsub.add_parser("qc", help="Guided QC workflow (fastqc)")
    wizqc.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizqc.add_argument("--project", help="Project name")
    wizqc.add_argument("--input", help="FASTQ input path (inside workspace)")
    wizqc.add_argument("--output-dir", help="QC output directory (inside workspace)")
    wizqc.add_argument("--timeout-sec", type=int, help="Timeout override")
    wizqc.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    wizqc.add_argument("--memory-mb", type=int, help="Memory limit override")
    wizqc.add_argument("--run-now", action="store_true", help="Run immediately without asking")
    wizqc.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    wizqc.set_defaults(func=cmd_wizard_qc)

    wizalign = wizsub.add_parser("align", help="Guided alignment workflow (bwa mem)")
    wizalign.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizalign.add_argument("--project", help="Project name")
    wizalign.add_argument("--reference", help="Reference path (inside workspace)")
    wizalign.add_argument("--input-r1", help="FASTQ R1 path (inside workspace)")
    wizalign.add_argument("--input-r2", help="FASTQ R2 path (inside workspace)")
    wizalign.add_argument("--output-sam", help="Output SAM path (inside workspace)")
    wizalign.add_argument("--timeout-sec", type=int, help="Timeout override")
    wizalign.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    wizalign.add_argument("--memory-mb", type=int, help="Memory limit override")
    wizalign.add_argument("--run-now", action="store_true", help="Run immediately without asking")
    wizalign.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    wizalign.set_defaults(func=cmd_wizard_align)

    wizvar = wizsub.add_parser("variant", help="Guided variant-calling workflow (bcftools)")
    wizvar.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizvar.add_argument("--project", help="Project name")
    wizvar.add_argument("--reference", help="Reference path (inside workspace)")
    wizvar.add_argument("--input-bam", help="Input BAM path (inside workspace)")
    wizvar.add_argument("--output-vcf", help="Output VCF path (inside workspace)")
    wizvar.add_argument("--timeout-sec", type=int, help="Timeout override")
    wizvar.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    wizvar.add_argument("--memory-mb", type=int, help="Memory limit override")
    wizvar.add_argument("--run-now", action="store_true", help="Run immediately without asking")
    wizvar.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    wizvar.set_defaults(func=cmd_wizard_variant)

    wizreport = wizsub.add_parser("report", help="Generate a Markdown summary report from recent runs")
    wizreport.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizreport.add_argument("--project", help="Filter runs by project")
    wizreport.add_argument("--limit", type=int, default=20, help="Maximum recent runs included")
    wizreport.add_argument("--output", help="Output markdown path (default: reports/pipeline-report-*.md)")
    wizreport.add_argument("--print", action="store_true", help="Print report content to stdout")
    wizreport.set_defaults(func=cmd_wizard_report)

    wizinst = wizsub.add_parser("install-tools", help="Show suggested commands to install missing tools")
    wizinst.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizinst.add_argument("--show-doctor", action="store_true", help="Print a doctor follow-up hint")
    wizinst.set_defaults(func=cmd_wizard_install_tools)

    wizsetup = wizsub.add_parser("setup-project", help="Create a beginner-friendly project folder scaffold")
    wizsetup.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizsetup.add_argument("--project", help="Project name (creates under workspace/projects/<name>)")
    wizsetup.add_argument("--overwrite", action="store_true", help="Overwrite PROJECT_README.md if it exists")
    wizsetup.add_argument("--no-prompt", action="store_true", help="Disable interactive project prompt")
    wizsetup.set_defaults(func=cmd_wizard_setup_project)

    logp = sub.add_parser("logs", help="Show audit logs")
    logp.add_argument("--workspace", help="Workspace root path")
    logp.add_argument("--tail", type=int, default=20, help="Tail count (0 for all)")
    logp.set_defaults(func=cmd_logs)

    stp = sub.add_parser("status", help="Show recent run metadata")
    stp.add_argument("--workspace", help="Workspace root path")
    stp.add_argument("--tail", type=int, default=20, help="Tail count (0 for all)")
    stp.set_defaults(func=cmd_status)

    remp = sub.add_parser("remember", help="Memory operations")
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

    daemonp = sub.add_parser("daemon", help="Daemon operations")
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

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
