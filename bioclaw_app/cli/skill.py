import argparse

from bioclaw_app.core.skills import list_skills, promote_project_memory_to_skill
from bioclaw_app.core.workspace import workspace_from_value


def cmd_skill_list(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    rows = list_skills(root)
    if not rows:
        print("No skills found.")
        return 0
    for row in rows:
        print(f"{row['name']} | {row['path']}")
    return 0


def cmd_skill_promote(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    result = promote_project_memory_to_skill(
        workspace_root=root,
        project=args.project,
        skill_name=args.name,
        description=args.description,
        overwrite=bool(args.overwrite),
    )
    print(f"Created skill: {result['name']}")
    print(f"- skill_file: {result['skill_file']}")
    print(f"- source_memory: {result['source_memory']}")
    return 0


def register_skill_parser(subparsers: argparse._SubParsersAction) -> None:
    skillp = subparsers.add_parser("skill", help="Skill library operations")
    sksub = skillp.add_subparsers(dest="skill_cmd", required=True)

    sklist = sksub.add_parser("list", help="List generated skills in workspace")
    sklist.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    sklist.set_defaults(func=cmd_skill_list)

    skpromote = sksub.add_parser("promote", help="Generate a reusable skill from project memory")
    skpromote.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    skpromote.add_argument("--project", required=True, help="Project name under memory/projects/<project>.md")
    skpromote.add_argument("--name", help="Optional target skill name (default from project name)")
    skpromote.add_argument("--description", help="Optional skill description")
    skpromote.add_argument("--overwrite", action="store_true", help="Overwrite existing skill content")
    skpromote.set_defaults(func=cmd_skill_promote)
