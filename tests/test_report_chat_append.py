from pathlib import Path

from bioclaw_app.core.report import append_chat_turn_report, daily_report_path


def test_append_chat_turn_report_creates_daily_report(workspace_root: Path) -> None:
    path = append_chat_turn_report(
        workspace_root=workspace_root,
        user_text="请检查 fastqc 是否安装成功",
        assistant_text="已检查，fastqc 可用，版本为 0.12.1。",
        project="rnaseq",
        tool_called=True,
        tool_error=False,
    )
    assert path == daily_report_path(workspace_root)
    content = path.read_text(encoding="utf-8")
    assert "# 今日工作报告" in content
    assert "## Chat Timeline" in content
    assert "project: rnaseq" in content
    assert "tool_called: yes" in content


def test_append_chat_turn_report_appends_instead_of_overwrite(workspace_root: Path) -> None:
    path = append_chat_turn_report(
        workspace_root=workspace_root,
        user_text="第一轮任务",
        assistant_text="第一轮完成",
        project=None,
        tool_called=False,
        tool_error=False,
    )
    first = path.read_text(encoding="utf-8")

    append_chat_turn_report(
        workspace_root=workspace_root,
        user_text="第二轮任务",
        assistant_text="第二轮完成",
        project=None,
        tool_called=True,
        tool_error=False,
    )
    second = path.read_text(encoding="utf-8")

    assert second.count("# 今日工作报告") == 1
    assert "第一轮任务" in second
    assert "第二轮任务" in second
    assert len(second) > len(first)
