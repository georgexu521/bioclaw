import argparse
import json
import sys

from bioclaw_app.core.chat_policy import (
    chat_policy_path,
    default_chat_policy_payload,
    ensure_chat_policy_file,
    load_chat_policy_file,
    open_policy_editor,
    validate_chat_policy,
)
from bioclaw_app.core.workspace import workspace_from_value


def cmd_chat_policy_show(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    path = ensure_chat_policy_file(root)
    if args.effective:
        payload = load_chat_policy_file(root)
    else:
        payload = json.loads(path.read_text(encoding="utf-8"))
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def cmd_chat_policy_validate(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    policy = load_chat_policy_file(root)
    errors = validate_chat_policy(policy)
    path = chat_policy_path(root)
    if errors:
        print(f"Invalid policy: {path}")
        for item in errors:
            print(f"- {item}")
        return 1
    print(f"Policy OK: {path}")
    return 0


def cmd_chat_policy_edit(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    path = ensure_chat_policy_file(root)
    if args.print_path:
        print(path)
        return 0
    if not sys.stdin.isatty():
        print(path)
        return 0
    opened = open_policy_editor(root)
    print(f"Edited: {opened}")
    errors = validate_chat_policy(load_chat_policy_file(root))
    if errors:
        print("Validation errors:")
        for item in errors:
            print(f"- {item}")
        return 1
    print("Policy validation passed.")
    return 0


def cmd_chat_policy_profile(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    path = ensure_chat_policy_file(root)
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        current = default_chat_policy_payload()
    if not isinstance(current, dict):
        current = default_chat_policy_payload()

    base = dict(default_chat_policy_payload())
    base.update(current)
    profile = str(args.profile).strip().lower()
    if profile == "hybrid":
        base["sandbox_enabled"] = True
        base["allow_host_exec"] = True
        base["sandbox_network"] = "bridge"
        base["confirm_high_risk"] = True
        base["require_write_approval"] = True
    elif profile == "docker":
        base["sandbox_enabled"] = True
        base["allow_host_exec"] = False
        base["sandbox_network"] = "bridge"
        base["confirm_high_risk"] = True
        base["require_write_approval"] = True
    elif profile == "host":
        base["sandbox_enabled"] = False
        base["allow_host_exec"] = True
        base["sandbox_network"] = "bridge"
        base["confirm_high_risk"] = True
        base["require_write_approval"] = True
    else:
        raise RuntimeError(f"Unknown profile: {args.profile}")

    errors = validate_chat_policy({k: v for k, v in base.items() if not str(k).startswith("_")})
    if errors:
        raise RuntimeError("Invalid policy profile: " + "; ".join(errors))
    path.write_text(json.dumps(base, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Applied chat policy profile `{profile}`: {path}")
    return 0


def register_chat_policy_parser(subparsers: argparse._SubParsersAction) -> None:
    cpp = subparsers.add_parser("chat-policy", help="Manage workspace chat policy")
    cpsub = cpp.add_subparsers(dest="chat_policy_cmd", required=True)

    cpshow = cpsub.add_parser("show", help="Show chat policy JSON")
    cpshow.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    cpshow.add_argument("--effective", action="store_true", help="Show effective policy (without comment keys)")
    cpshow.set_defaults(func=cmd_chat_policy_show)

    cpval = cpsub.add_parser("validate", help="Validate chat policy JSON")
    cpval.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    cpval.set_defaults(func=cmd_chat_policy_validate)

    cpedit = cpsub.add_parser("edit", help="Open chat policy in $EDITOR")
    cpedit.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    cpedit.add_argument("--print-path", action="store_true", help="Only print policy path")
    cpedit.set_defaults(func=cmd_chat_policy_edit)

    cpprof = cpsub.add_parser("profile", help="Apply preset chat policy profile")
    cpprof.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    cpprof.add_argument("profile", choices=["hybrid", "docker", "host"], help="Preset profile name")
    cpprof.set_defaults(func=cmd_chat_policy_profile)
