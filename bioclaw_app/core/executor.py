import getpass
import json
import os
import resource
import signal
import subprocess
import sys
import threading
import time
from io import TextIOWrapper
from pathlib import Path
from typing import Any, Callable

from .audit import append_audit
from .memory import append_daily_memory, search_memory
from .time_utils import now_iso


def set_limits(cpu_seconds: int | None, memory_mb: int | None) -> None:
    if cpu_seconds and cpu_seconds > 0:
        try:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        except (OSError, ValueError):
            pass
    if memory_mb and memory_mb > 0:
        bytes_limit = memory_mb * 1024 * 1024
        try:
            resource.setrlimit(resource.RLIMIT_AS, (bytes_limit, bytes_limit))
        except (OSError, ValueError):
            pass


def run_command(
    workspace_root: Path,
    command: str,
    timeout_sec: int | None,
    cpu_seconds: int | None,
    memory_mb: int | None,
    project: str | None,
    action: str,
    memory_limit: int = 5,
    extra: dict[str, Any] | None = None,
) -> int:
    result = run_command_capture(
        workspace_root=workspace_root,
        command=command,
        timeout_sec=timeout_sec,
        cpu_seconds=cpu_seconds,
        memory_mb=memory_mb,
        project=project,
        action=action,
        memory_limit=memory_limit,
        extra=extra,
    )
    if result.get("stdout"):
        print(result["stdout"], end="")
    if result.get("stderr"):
        print(result["stderr"], end="", file=sys.stderr)
    return int(result["exit_code"])


def run_command_capture(
    workspace_root: Path,
    command: str,
    timeout_sec: int | None,
    cpu_seconds: int | None,
    memory_mb: int | None,
    project: str | None,
    action: str,
    memory_limit: int = 5,
    extra: dict[str, Any] | None = None,
    cancel_requested: Callable[[], bool] | None = None,
    on_process_started: Callable[[int], None] | None = None,
    on_stdout_chunk: Callable[[str], None] | None = None,
    on_stderr_chunk: Callable[[str], None] | None = None,
    env_overrides: dict[str, str] | None = None,
    skip_audit: bool = False,
    skip_daily_memory: bool = False,
) -> dict[str, Any]:
    start = time.time()
    memory_hits = search_memory(workspace_root, query=command, project=project, limit=memory_limit)
    env = os.environ.copy()
    env["BIOCLAW_WORKSPACE_ROOT"] = str(workspace_root)
    env["BIOCLAW_MEMORY_CONTEXT"] = json.dumps(memory_hits, ensure_ascii=True)
    if env_overrides:
        env.update(env_overrides)
    stdout = ""
    stderr = ""
    if memory_hits:
        lines = ["Memory context:"]
        for item in memory_hits:
            lines.append(f"- [{item['scope']}] {item['path']} (score={item['score']})")
        stdout = "\n".join(lines) + "\n"

    def _preexec() -> None:
        if hasattr(os, "setsid"):
            os.setsid()
        set_limits(cpu_seconds, memory_mb)

    canceled = False
    timed_out = False
    out_chunks: list[str] = []
    err_chunks: list[str] = []

    def _drain_stream(
        stream: TextIOWrapper,
        target: list[str],
        chunk_cb: Callable[[str], None] | None,
    ) -> None:
        try:
            while True:
                chunk = stream.readline()
                if chunk == "":
                    break
                target.append(chunk)
                if chunk_cb is not None:
                    chunk_cb(chunk)
        finally:
            stream.close()
    try:
        # Use a non-login shell to avoid inheriting user shell init side effects
        # (e.g. conda function aliases from ~/.zshrc or ~/.bash_profile).
        proc = subprocess.Popen(
            ["bash", "-c", command],
            cwd=str(workspace_root),
            env=env,
            preexec_fn=_preexec,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if proc.stdout is None or proc.stderr is None:
            raise RuntimeError("Failed to capture process output streams.")
        out_thread = threading.Thread(
            target=_drain_stream,
            args=(proc.stdout, out_chunks, on_stdout_chunk),
            daemon=True,
        )
        err_thread = threading.Thread(
            target=_drain_stream,
            args=(proc.stderr, err_chunks, on_stderr_chunk),
            daemon=True,
        )
        out_thread.start()
        err_thread.start()
        if on_process_started:
            on_process_started(proc.pid)
        timeout = timeout_sec if timeout_sec and timeout_sec > 0 else None
        deadline = time.time() + timeout if timeout else None
        while True:
            if cancel_requested and cancel_requested() and proc.poll() is None:
                canceled = True
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (OSError, ProcessLookupError):
                    pass
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (OSError, ProcessLookupError):
                        pass
                break
            if deadline and time.time() > deadline and proc.poll() is None:
                timed_out = True
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (OSError, ProcessLookupError):
                    pass
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (OSError, ProcessLookupError):
                        pass
                break
            if proc.poll() is not None:
                break
            time.sleep(0.2)
        proc.wait()
        out_thread.join(timeout=2)
        err_thread.join(timeout=2)

        stdout += "".join(out_chunks)
        stderr += "".join(err_chunks)
        if canceled:
            exit_code = 130
            status = "canceled"
        elif timed_out:
            exit_code = 124
            status = "timeout"
            stderr += "Command timed out.\n"
        else:
            exit_code = proc.returncode
            status = "success" if exit_code == 0 else "failed"
    except Exception:
        raise

    duration = round(time.time() - start, 3)
    record = {
        "ts": now_iso(),
        "user": getpass.getuser(),
        "action": action,
        "status": status,
        "exit_code": exit_code,
        "command": command,
        "workspace_root": str(workspace_root),
        "duration_sec": duration,
        "memory_sources": [h["path"] for h in memory_hits],
    }
    if extra:
        record.update(extra)
    if not skip_audit:
        append_audit(workspace_root, record)
    if not skip_daily_memory:
        append_daily_memory(
            workspace_root,
            f"{action} | {status}",
            f"Command: `{command}`\nExit code: {exit_code}\nDuration: {duration}s",
        )
    return {
        "exit_code": exit_code,
        "status": status,
        "duration_sec": duration,
        "memory_hits": memory_hits,
        "stdout": stdout,
        "stderr": stderr,
    }
