from pathlib import Path

import pytest

from bioclaw_app.core.memory import project_memory_file
from bioclaw_app.core.skills import list_skills, promote_project_memory_to_skill
from bioclaw_app.core.workspace import ensure_dir


def test_promote_project_memory_to_skill_creates_skill_files(workspace_root: Path) -> None:
    src = project_memory_file(workspace_root, "rnaseq")
    ensure_dir(src.parent)
    src.write_text(
        "# RNASeq Notes\n\n- use fastp for cleaning\n- use salmon quant\n- keep strandedness explicit\n",
        encoding="utf-8",
    )

    result = promote_project_memory_to_skill(workspace_root, project="rnaseq")
    skill_file = Path(result["skill_file"])
    ref_file = skill_file.parent / "references" / "project-memory.md"
    idx = workspace_root / "skills" / "INDEX.md"

    assert skill_file.exists()
    assert ref_file.exists()
    assert idx.exists()
    assert "rnaseq" in skill_file.read_text(encoding="utf-8")


def test_list_skills_returns_generated_skill(workspace_root: Path) -> None:
    src = project_memory_file(workspace_root, "scrna")
    ensure_dir(src.parent)
    src.write_text("single-cell notes", encoding="utf-8")
    promote_project_memory_to_skill(workspace_root, project="scrna")
    rows = list_skills(workspace_root)
    assert any(row["name"] == "scrna" for row in rows)


def test_promote_empty_project_memory_shows_repair_hint(workspace_root: Path) -> None:
    with pytest.raises(RuntimeError, match="Next step:"):
        promote_project_memory_to_skill(workspace_root, project="empty-project")
