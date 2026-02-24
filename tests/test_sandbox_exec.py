from bioclaw_app.core.sandbox_exec import summarize_file_changes


def test_summarize_file_changes_detects_added_deleted_modified() -> None:
    before = {
        "a.txt": (1, 10),
        "b.txt": (1, 10),
    }
    after = {
        "b.txt": (2, 11),
        "c.txt": (1, 1),
    }
    summary = summarize_file_changes(before, after)
    assert summary["added"] == ["c.txt"]
    assert summary["deleted"] == ["a.txt"]
    assert summary["modified"] == ["b.txt"]
