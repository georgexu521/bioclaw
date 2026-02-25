import re
from pathlib import Path
from typing import Any

from .constants import SKILLS_DIR
from .memory import project_memory_file, read_text_if_exists
from .time_utils import now_iso
from .workspace import ensure_dir


def skills_root(workspace_root: Path) -> Path:
    return workspace_root / SKILLS_DIR


def normalize_skill_name(raw: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower())
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text or "project-skill"


def skill_dir(workspace_root: Path, skill_name: str) -> Path:
    return skills_root(workspace_root) / normalize_skill_name(skill_name)


def skill_index_path(workspace_root: Path) -> Path:
    return skills_root(workspace_root) / "INDEX.md"


def _extract_experience_points(text: str, limit: int = 8) -> list[str]:
    points: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip().lstrip("-").strip()
        if not line:
            continue
        if line.startswith("#"):
            continue
        if len(line) < 6:
            continue
        points.append(line)
        if len(points) >= limit:
            break
    return points


def _render_skill_markdown(
    skill_name: str,
    description: str,
    source_project: str,
    points: list[str],
) -> str:
    bullets = "\n".join([f"- {item}" for item in points]) if points else "- (fill from references/project-memory.md)"
    return (
        "---\n"
        f"name: {skill_name}\n"
        f"description: {description}\n"
        "---\n\n"
        f"# {skill_name}\n\n"
        "## Purpose\n\n"
        f"- Source project: `{source_project}`\n"
        "- This skill is AI-generated from project memory and should be refined over time.\n"
        f"- Last generated: `{now_iso()}`\n\n"
        "## Workflow Checklist\n\n"
        "1. Clarify sample metadata, reference versions, and expected outputs.\n"
        "2. Reuse existing commands/configs from `references/project-memory.md` first.\n"
        "3. Run one stage at a time and record key decisions back to memory.\n"
        "4. Capture reproducibility settings (software version, parameters, environment).\n\n"
        "## Experience Points\n\n"
        f"{bullets}\n\n"
        "## References\n\n"
        "- Raw notes: `references/project-memory.md`\n"
    )


def _update_skill_index(workspace_root: Path, skill_name: str, source_project: str) -> None:
    index_path = skill_index_path(workspace_root)
    ensure_dir(index_path.parent)
    if not index_path.exists():
        index_path.write_text("# Skill Index\n\n", encoding="utf-8")
    line = f"- `{skill_name}` -> `skills/{skill_name}/SKILL.md` (source: `{source_project}`)"
    content = index_path.read_text(encoding="utf-8")
    if line in content:
        return
    with index_path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def promote_project_memory_to_skill(
    workspace_root: Path,
    project: str,
    skill_name: str | None = None,
    description: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    project_name = project.strip()
    if not project_name:
        raise RuntimeError("Project name is required.")

    source_path = project_memory_file(workspace_root, project_name)
    source_text = read_text_if_exists(source_path)
    if not source_text.strip():
        raise RuntimeError(
            f"Project memory is empty or missing: {source_path}\n"
            f"Next step: `bioclaw remember add --workspace {workspace_root} --scope project "
            f"--project {project_name} \"<your key lesson>\"`\n"
            f"Then rerun: `bioclaw skill promote --workspace {workspace_root} --project {project_name}`"
        )

    final_name = normalize_skill_name(skill_name or project_name)
    final_description = (
        description.strip()
        if description and description.strip()
        else f"Reusable workflow and lessons for {project_name} projects in this workspace."
    )
    target_dir = skill_dir(workspace_root, final_name)
    if target_dir.exists() and not overwrite:
        raise RuntimeError(f"Skill already exists: {target_dir}. Use --overwrite to regenerate.")

    refs_dir = target_dir / "references"
    ensure_dir(refs_dir)
    points = _extract_experience_points(source_text)
    skill_md = _render_skill_markdown(
        skill_name=final_name,
        description=final_description,
        source_project=project_name,
        points=points,
    )
    (target_dir / "SKILL.md").write_text(skill_md, encoding="utf-8")
    (refs_dir / "project-memory.md").write_text(source_text, encoding="utf-8")
    _update_skill_index(workspace_root, final_name, source_project=project_name)

    return {
        "name": final_name,
        "description": final_description,
        "skill_dir": str(target_dir),
        "skill_file": str(target_dir / "SKILL.md"),
        "source_project": project_name,
        "source_memory": str(source_path),
    }


def list_skills(workspace_root: Path) -> list[dict[str, str]]:
    root = skills_root(workspace_root)
    if not root.exists():
        return []
    rows: list[dict[str, str]] = []
    for path in sorted(root.iterdir()):
        if not path.is_dir():
            continue
        skill_file = path / "SKILL.md"
        if not skill_file.exists():
            continue
        rows.append({"name": path.name, "path": str(skill_file)})
    return rows
