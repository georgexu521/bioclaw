import time
from pathlib import Path

import bioclaw_app.daemon.service as daemon_service
from bioclaw_app.daemon.service import JobQueueDaemon


def test_daemon_job_lifecycle_with_worker(monkeypatch, workspace_root: Path) -> None:
    def fake_run_command_capture(**kwargs):
        on_process_started = kwargs.get("on_process_started")
        if on_process_started:
            on_process_started(12345)
        return {
            "exit_code": 0,
            "status": "success",
            "duration_sec": 0.01,
            "memory_hits": [],
            "stdout": "ok\n",
            "stderr": "",
        }

    monkeypatch.setattr(daemon_service, "run_command_capture", fake_run_command_capture)

    daemon = JobQueueDaemon(workspace_root)
    daemon._start_workers()
    job = daemon.submit_job(command="echo hi", project="demo", priority=10)

    deadline = time.time() + 3
    status = "queued"
    while time.time() < deadline:
        status = daemon.get_job(job.job_id)["status"]
        if status in {"success", "failed", "timeout", "canceled"}:
            break
        time.sleep(0.05)

    daemon.stop_event.set()
    for worker in daemon.workers:
        worker.join(timeout=1)

    final = daemon.get_job(job.job_id)
    assert status == "success"
    assert final["exit_code"] == 0
    assert Path(final["log_path"]).exists()

