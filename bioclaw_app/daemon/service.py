import json
import os
import queue
import secrets
import socketserver
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bioclaw_app.core.executor import run_command_capture
from bioclaw_app.core.policy import validate_exec_command
from bioclaw_app.core.shell_guard import validate_command_workspace
from bioclaw_app.core.time_utils import now_iso
from bioclaw_app.core.workspace import ensure_dir, load_config


def daemon_socket_path(workspace_root: Path) -> Path:
    return workspace_root / ".bioclaw" / "daemon" / "bioclawd.sock"


def daemon_state_path(workspace_root: Path) -> Path:
    return workspace_root / ".bioclaw" / "daemon" / "jobs.json"


def daemon_endpoint_path(workspace_root: Path) -> Path:
    return workspace_root / ".bioclaw" / "daemon" / "endpoint.json"


def daemon_logs_dir(workspace_root: Path) -> Path:
    return workspace_root / ".bioclaw" / "daemon" / "logs"


def _atomic_write_text(path: Path, content: str, mode: int | None = None) -> None:
    ensure_dir(path.parent)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{int(time.time() * 1000)}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode if mode is not None else 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(path))
        if mode is not None:
            try:
                os.chmod(path, mode)
            except OSError:
                pass
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


@dataclass
class Job:
    job_id: str
    command: str
    project: str | None
    timeout_sec: int | None
    cpu_seconds: int | None
    memory_mb: int | None
    action: str
    priority: int
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    status: str = "queued"
    exit_code: int | None = None
    error: str | None = None
    log_path: str | None = None
    retried_from: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "command": self.command,
            "project": self.project,
            "timeout_sec": self.timeout_sec,
            "cpu_seconds": self.cpu_seconds,
            "memory_mb": self.memory_mb,
            "action": self.action,
            "priority": self.priority,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "status": self.status,
            "exit_code": self.exit_code,
            "error": self.error,
            "log_path": self.log_path,
            "retried_from": self.retried_from,
        }


class JobQueueDaemon:
    def __init__(self, workspace_root: Path):
        self.workspace_root = workspace_root
        self.config = load_config(workspace_root)
        self.socket_path = daemon_socket_path(workspace_root)
        self.state_path = daemon_state_path(workspace_root)
        self.endpoint_path = daemon_endpoint_path(workspace_root)
        self.logs_dir = daemon_logs_dir(workspace_root)
        ensure_dir(self.socket_path.parent)
        ensure_dir(self.logs_dir)
        self.auth_token = secrets.token_urlsafe(32)
        self.jobs: dict[str, Job] = {}
        self.jobs_lock = threading.Lock()
        self.job_queue: queue.PriorityQueue[tuple[int, float, str]] = queue.PriorityQueue()
        self.stop_event = threading.Event()
        self.server: socketserver.UnixStreamServer | None = None
        self.workers: list[threading.Thread] = []
        self.cancel_events: dict[str, threading.Event] = {}
        self.running_pids: dict[str, int] = {}
        self.memory_limit = self.config.get("memory", {}).get("search_default_limit", 5)
        limits = self.config.get("resource_limits", {})
        self.default_timeout = limits.get("timeout_sec")
        self.default_cpu = limits.get("cpu_seconds")
        self.default_mem = limits.get("memory_mb")
        raw_concurrency = limits.get("max_concurrency", 1)
        try:
            self.max_concurrency = int(raw_concurrency)
        except (TypeError, ValueError):
            self.max_concurrency = 1
        if self.max_concurrency < 1:
            self.max_concurrency = 1
        self._load_state()

    def _enqueue(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if not job:
            return
        self.job_queue.put((int(job.priority), time.time(), job_id))

    def _load_state(self) -> None:
        if not self.state_path.exists():
            return
        try:
            rows = json.loads(self.state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        for row in rows:
            job = Job(
                job_id=row["job_id"],
                command=row["command"],
                project=row.get("project"),
                timeout_sec=row.get("timeout_sec"),
                cpu_seconds=row.get("cpu_seconds"),
                memory_mb=row.get("memory_mb"),
                action=row.get("action", "daemon:exec"),
                priority=int(row.get("priority", 100)),
                created_at=row.get("created_at", now_iso()),
                started_at=row.get("started_at"),
                finished_at=row.get("finished_at"),
                status=row.get("status", "queued"),
                exit_code=row.get("exit_code"),
                error=row.get("error"),
                log_path=row.get("log_path"),
                retried_from=row.get("retried_from"),
            )
            self.jobs[job.job_id] = job
            self.cancel_events[job.job_id] = threading.Event()
            if job.status in ("queued", "running", "canceling"):
                job.status = "queued"
                job.started_at = None
                job.finished_at = None
                job.exit_code = None
                job.error = None
                self._enqueue(job.job_id)
        self._save_state()

    def _save_state(self) -> None:
        rows = [job.to_dict() for job in self.jobs.values()]
        _atomic_write_text(self.state_path, json.dumps(rows, indent=2, ensure_ascii=True))

    def _start_workers(self) -> None:
        for idx in range(self.max_concurrency):
            thread = threading.Thread(target=self._worker_loop, name=f"bioclawd-worker-{idx}", daemon=True)
            thread.start()
            self.workers.append(thread)

    def _worker_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                _, _, job_id = self.job_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            with self.jobs_lock:
                job = self.jobs.get(job_id)
                if not job:
                    self.job_queue.task_done()
                    continue
                if job.status == "canceled":
                    self.job_queue.task_done()
                    continue
                job.status = "running"
                job.started_at = now_iso()
                if not job.log_path:
                    job.log_path = str(self.logs_dir / f"{job.job_id}.log")
                self._save_state()
            try:
                cancel_event = self.cancel_events.setdefault(job.job_id, threading.Event())

                def _cancel_requested() -> bool:
                    return cancel_event.is_set()

                def _on_process_started(pid: int) -> None:
                    with self.jobs_lock:
                        self.running_pids[job.job_id] = pid

                result = run_command_capture(
                    workspace_root=self.workspace_root,
                    command=job.command,
                    timeout_sec=job.timeout_sec if job.timeout_sec is not None else self.default_timeout,
                    cpu_seconds=job.cpu_seconds if job.cpu_seconds is not None else self.default_cpu,
                    memory_mb=job.memory_mb if job.memory_mb is not None else self.default_mem,
                    project=job.project,
                    action=job.action,
                    memory_limit=self.memory_limit,
                    extra={"job_id": job.job_id},
                    cancel_requested=_cancel_requested,
                    on_process_started=_on_process_started,
                )
                log_path = Path(job.log_path) if job.log_path else (self.logs_dir / f"{job.job_id}.log")
                text = []
                text.append(f"job_id: {job.job_id}")
                text.append(f"status: {result['status']}")
                text.append(f"command: {job.command}")
                text.append(f"project: {job.project}")
                text.append(f"started_at: {job.started_at}")
                text.append(f"finished_at: {now_iso()}")
                text.append("")
                text.append("=== stdout ===")
                text.append(result.get("stdout", ""))
                text.append("=== stderr ===")
                text.append(result.get("stderr", ""))
                log_path.write_text("\n".join(text), encoding="utf-8")
                with self.jobs_lock:
                    code = int(result["exit_code"])
                    job.exit_code = code
                    job.status = str(result.get("status", "failed"))
                    job.finished_at = now_iso()
                    job.log_path = str(log_path)
                    self.running_pids.pop(job.job_id, None)
                    self._save_state()
            except Exception as exc:  # noqa: BLE001
                with self.jobs_lock:
                    job.status = "failed"
                    job.error = str(exc)
                    job.finished_at = now_iso()
                    self.running_pids.pop(job.job_id, None)
                    self._save_state()
            finally:
                self.job_queue.task_done()

    def submit_job(
        self,
        command: str,
        project: str | None = None,
        timeout_sec: int | None = None,
        cpu_seconds: int | None = None,
        memory_mb: int | None = None,
        action: str = "daemon:exec",
        priority: int = 100,
    ) -> Job:
        validate_exec_command(command, self.config)
        validate_command_workspace(command, self.workspace_root)
        job = Job(
            job_id=str(uuid.uuid4()),
            command=command,
            project=project,
            timeout_sec=timeout_sec,
            cpu_seconds=cpu_seconds,
            memory_mb=memory_mb,
            action=action,
            priority=int(priority),
            created_at=now_iso(),
            log_path="",
            retried_from=None,
        )
        job.log_path = str(self.logs_dir / f"{job.job_id}.log")
        with self.jobs_lock:
            self.jobs[job.job_id] = job
            self.cancel_events[job.job_id] = threading.Event()
            self._save_state()
        self._enqueue(job.job_id)
        return job

    def list_jobs(
        self,
        limit: int = 20,
        status: str | None = None,
        sort_by: str = "created_at",
        order: str = "asc",
    ) -> list[dict[str, Any]]:
        with self.jobs_lock:
            rows = [job.to_dict() for job in self.jobs.values()]
        if status:
            rows = [row for row in rows if str(row.get("status")) == status]

        if sort_by == "priority":
            rows.sort(key=lambda row: int(row.get("priority", 100)))
        elif sort_by == "status":
            rows.sort(key=lambda row: str(row.get("status", "")))
        else:
            rows.sort(key=lambda row: str(row.get("created_at", "")))

        if order == "desc":
            rows.reverse()
        return rows[:limit] if limit > 0 else rows

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self.jobs_lock:
            job = self.jobs.get(job_id)
            if not job:
                raise RuntimeError(f"Job not found: {job_id}")
            return job.to_dict()

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self.jobs_lock:
            job = self.jobs.get(job_id)
            if not job:
                raise RuntimeError(f"Job not found: {job_id}")
            if job.status in ("success", "failed", "canceled", "timeout"):
                return job.to_dict()
            event = self.cancel_events.setdefault(job_id, threading.Event())
            event.set()
            if job.status == "queued":
                job.status = "canceled"
                job.finished_at = now_iso()
            else:
                job.status = "canceling"
            self._save_state()
            return job.to_dict()

    def retry_job(self, job_id: str) -> dict[str, Any]:
        with self.jobs_lock:
            old = self.jobs.get(job_id)
            if not old:
                raise RuntimeError(f"Job not found: {job_id}")
            if old.status not in ("failed", "canceled", "timeout"):
                raise RuntimeError(f"Job cannot be retried from status: {old.status}")
        new_job = Job(
            job_id=str(uuid.uuid4()),
            command=old.command,
            project=old.project,
            timeout_sec=old.timeout_sec,
            cpu_seconds=old.cpu_seconds,
            memory_mb=old.memory_mb,
            action=old.action,
            priority=old.priority,
            created_at=now_iso(),
            retried_from=old.job_id,
            log_path="",
        )
        new_job.log_path = str(self.logs_dir / f"{new_job.job_id}.log")
        with self.jobs_lock:
            self.jobs[new_job.job_id] = new_job
            self.cancel_events[new_job.job_id] = threading.Event()
            self._save_state()
        self._enqueue(new_job.job_id)
        return new_job.to_dict()

    def stop(self) -> None:
        self.stop_event.set()
        if self.server:
            self.server.shutdown()

    def _write_endpoint(self, payload: dict[str, Any]) -> None:
        body = dict(payload)
        body["token"] = self.auth_token
        _atomic_write_text(self.endpoint_path, json.dumps(body, indent=2, ensure_ascii=True), mode=0o600)

    def _create_server(self) -> socketserver.BaseServer:
        if self.socket_path.exists():
            self.socket_path.unlink()

        daemon = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                line = self.rfile.readline().decode("utf-8").strip()
                if not line:
                    return
                try:
                    req = json.loads(line)
                    if str(req.get("token", "")) != daemon.auth_token:
                        resp = {"ok": False, "error": "Unauthorized daemon request."}
                        self.wfile.write((json.dumps(resp, ensure_ascii=True) + "\n").encode("utf-8"))
                        return
                    action = req.get("action")
                    if action == "ping":
                        resp = {"ok": True, "message": "pong"}
                    elif action == "submit":
                        job = daemon.submit_job(
                            command=req["command"],
                            project=req.get("project"),
                            timeout_sec=req.get("timeout_sec"),
                            cpu_seconds=req.get("cpu_seconds"),
                            memory_mb=req.get("memory_mb"),
                            action=req.get("job_action", "daemon:exec"),
                            priority=int(req.get("priority", 100)),
                        )
                        resp = {"ok": True, "job": job.to_dict()}
                    elif action == "jobs":
                        resp = {
                            "ok": True,
                            "jobs": daemon.list_jobs(
                                limit=int(req.get("limit", 20)),
                                status=req.get("status"),
                                sort_by=str(req.get("sort_by", "created_at")),
                                order=str(req.get("order", "asc")),
                            ),
                        }
                    elif action == "job":
                        resp = {"ok": True, "job": daemon.get_job(req["job_id"])}
                    elif action == "cancel":
                        resp = {"ok": True, "job": daemon.cancel_job(req["job_id"])}
                    elif action == "retry":
                        resp = {"ok": True, "job": daemon.retry_job(req["job_id"])}
                    elif action == "stop":
                        resp = {"ok": True, "message": "stopping"}
                        daemon.stop()
                    else:
                        resp = {"ok": False, "error": f"Unsupported action: {action}"}
                except Exception as exc:  # noqa: BLE001
                    resp = {"ok": False, "error": str(exc)}
                self.wfile.write((json.dumps(resp, ensure_ascii=True) + "\n").encode("utf-8"))

        class UnixServer(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        class TcpServer(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        try:
            server = UnixServer(str(self.socket_path), Handler)
            try:
                os.chmod(self.socket_path, 0o600)
            except OSError:
                pass
            self._write_endpoint({"mode": "unix", "socket_path": str(self.socket_path)})
            return server
        except PermissionError:
            server = TcpServer(("127.0.0.1", 0), Handler)
            host, port = server.server_address
            self._write_endpoint({"mode": "tcp", "host": host, "port": port})
            return server

    def serve_forever(self) -> None:
        self._start_workers()
        self.server = self._create_server()
        try:
            self.server.serve_forever(poll_interval=0.5)
        finally:
            if self.server:
                self.server.server_close()
            if self.socket_path.exists():
                self.socket_path.unlink()
            if self.endpoint_path.exists():
                self.endpoint_path.unlink()


def run_daemon_forever(workspace_root: Path) -> None:
    daemon = JobQueueDaemon(workspace_root)
    daemon.serve_forever()
