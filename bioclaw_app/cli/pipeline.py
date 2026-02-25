import argparse
import shlex
import sys
from pathlib import Path

from bioclaw_app.core.executor import run_command
from bioclaw_app.core.metadata import detect_tool_versions, hash_file, save_run_metadata
from bioclaw_app.core.policy import validate_exec_command
from bioclaw_app.core.report import build_pipeline_report, write_pipeline_report
from bioclaw_app.core.shell_guard import validate_command_workspace
from bioclaw_app.core.time_utils import now_iso, today_date
from bioclaw_app.core.workspace import load_config, resolve_inside, resolve_output_inside, workspace_from_value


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
    shell_params = {k: shlex.quote(v) for k, v in params.items()}

    try:
        command = tpl.format(**shell_params)
    except KeyError as exc:
        raise RuntimeError(f"Missing required pipeline parameter: {exc}") from exc
    validate_exec_command(command, cfg)
    validate_command_workspace(command, root)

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
    if exit_code == 0:
        try:
            report_path = _auto_update_run_reports(root, project=args.project)
            print(f"Auto report updated: {report_path}")
        except Exception as exc:
            print(f"Warning: run succeeded but report update failed: {exc}", file=sys.stderr)
    return exit_code


def _auto_update_run_reports(workspace_root: Path, project: str | None) -> Path:
    content = build_pipeline_report(workspace_root, project=project, limit=50)
    reports_dir = workspace_root / "reports"
    main_path = reports_dir / f"今日工作报告_{today_date()}.md"
    write_pipeline_report(content, main_path)
    # Keep student-facing reports simple: remove legacy auto-generated report names.
    legacy_latest = reports_dir / "latest.md"
    legacy_day = reports_dir / f"{today_date().replace('-', '')}.md"
    for legacy in (legacy_latest, legacy_day):
        try:
            if legacy.exists():
                legacy.unlink()
        except OSError:
            pass
    return main_path


def register_run_parser(subparsers: argparse._SubParsersAction) -> None:
    runp = subparsers.add_parser("run", help="Run built-in pipeline")
    runp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    runp.add_argument("--project", help="Project name for memory retrieval")
    runp.add_argument("--timeout-sec", type=int, help="Timeout override")
    runp.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    runp.add_argument("--memory-mb", type=int, help="Memory limit override")
    runp.add_argument("pipeline", help="Pipeline name (qc|align)")
    runp.add_argument("--param", action="append", default=[], help="Pipeline params as key=value")
    runp.set_defaults(func=cmd_run)
