import argparse
from pathlib import Path

from bioclaw_app.core.doctor import DoctorCheck, load_workspace_config_safe, repair_global_config, repair_workspace, run_doctor, run_global_doctor
from bioclaw_app.core.workspace import workspace_from_value


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[DoctorCheck] = []
    checks.extend(run_global_doctor())

    target_root: Path | None = None
    cfg: dict | None = None
    resolve_error: str | None = None

    if not args.global_only:
        if args.workspace:
            target_root = Path(args.workspace).expanduser().resolve()
        else:
            try:
                target_root = workspace_from_value(None)
            except RuntimeError as exc:
                resolve_error = str(exc)

        if target_root is not None:
            cfg, cfg_error = load_workspace_config_safe(target_root)
            if cfg_error:
                checks.append(DoctorCheck(name="workspace_load", status="FAIL", detail=cfg_error))
            else:
                assert cfg is not None
                checks.extend(run_doctor(target_root, cfg, min_free_gb=args.min_free_gb))
        elif resolve_error:
            checks.append(DoctorCheck(name="workspace_resolve", status="FAIL", detail=resolve_error))

    repair_actions: list[str] = []
    if args.repair:
        repair_actions.extend(repair_global_config())
        if not args.global_only:
            repair_target = target_root
            if repair_target is None and args.workspace:
                repair_target = Path(args.workspace).expanduser().resolve()
            if repair_target is not None:
                cfg_for_repair = cfg
                if cfg_for_repair is None:
                    cfg_for_repair, _ = load_workspace_config_safe(repair_target)
                _, ws_actions = repair_workspace(repair_target, cfg_for_repair)
                repair_actions.extend(ws_actions)
            else:
                repair_actions.append("skip_workspace_repair:no_workspace")

        checks = []
        checks.extend(run_global_doctor())
        if not args.global_only:
            if target_root is None and args.workspace:
                target_root = Path(args.workspace).expanduser().resolve()
            if target_root is not None:
                cfg, cfg_error = load_workspace_config_safe(target_root)
                if cfg_error:
                    checks.append(DoctorCheck(name="workspace_load", status="FAIL", detail=cfg_error))
                else:
                    assert cfg is not None
                    checks.extend(run_doctor(target_root, cfg, min_free_gb=args.min_free_gb))
            else:
                checks.append(
                    DoctorCheck(
                        name="workspace_resolve",
                        status="FAIL",
                        detail="Unable to resolve workspace after repair.",
                    )
                )

    if repair_actions:
        print("Repair actions:")
        for item in repair_actions:
            print(f"- {item}")
        print("")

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


def register_doctor_parser(subparsers: argparse._SubParsersAction) -> None:
    docp = subparsers.add_parser("doctor", help="Run environment and workspace health checks")
    docp.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    docp.add_argument("--min-free-gb", type=int, default=10, help="Minimum free disk threshold in GB")
    docp.add_argument("--strict", action="store_true", help="Return non-zero on warnings")
    docp.add_argument("--global-only", action="store_true", help="Only check global/user environment")
    docp.add_argument("--repair", action="store_true", help="Attempt to auto-repair common config issues")
    docp.set_defaults(func=cmd_doctor)
