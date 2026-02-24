import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable


class SandboxUnavailableError(RuntimeError):
    def __init__(self, message: str, diagnostics: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.diagnostics = diagnostics or {}


def _snapshot_workspace(workspace_root: Path, max_files: int = 4000) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    count = 0
    for path in workspace_root.rglob("*"):
        if count >= max_files:
            break
        if not path.is_file():
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        rel = str(path.relative_to(workspace_root))
        snap[rel] = (st.st_mtime_ns, st.st_size)
        count += 1
    return snap


def summarize_file_changes(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]], max_items: int = 40) -> dict[str, Any]:
    added = sorted([p for p in after.keys() if p not in before])
    deleted = sorted([p for p in before.keys() if p not in after])
    modified = sorted([p for p in after.keys() if p in before and after[p] != before[p]])
    return {
        "added": added[:max_items],
        "deleted": deleted[:max_items],
        "modified": modified[:max_items],
        "truncated": len(added) + len(deleted) + len(modified) > max_items * 3,
    }


def docker_diagnostics() -> dict[str, Any]:
    def _run(cmd: list[str]) -> dict[str, Any]:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "").strip()[:600],
                "stderr": (proc.stderr or "").strip()[:600],
                "cmd": " ".join(cmd),
            }
        except FileNotFoundError:
            return {"ok": False, "returncode": 127, "stdout": "", "stderr": "command not found", "cmd": " ".join(cmd)}
        except Exception as exc:
            return {"ok": False, "returncode": 1, "stdout": "", "stderr": str(exc), "cmd": " ".join(cmd)}

    version = _run(["docker", "version", "--format", "{{.Server.Version}}"])
    info = _run(["docker", "info", "--format", "{{.ServerErrors}}"])
    return {
        "docker_version": version,
        "docker_info": info,
        "hints": [
            "Ensure Docker Desktop is installed and running.",
            "Try: docker version",
            "Try: docker run --rm hello-world",
        ],
    }


def run_command_in_docker(
    workspace_root: Path,
    command: str,
    image: str,
    timeout_sec: int | None,
    memory_mb: int | None,
    network_mode: str,
    on_stdout_chunk: Callable[[str], None] | None = None,
    on_stderr_chunk: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    diagnostics = docker_diagnostics()
    if not diagnostics["docker_version"]["ok"]:
        raise SandboxUnavailableError(
            "Docker is unavailable. Install/start Docker, or explicitly allow host execution.",
            diagnostics=diagnostics,
        )

    before = _snapshot_workspace(workspace_root)
    start = time.time()
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    gid = os.getgid() if hasattr(os, "getgid") else 1000

    with tempfile.NamedTemporaryFile(prefix="bioclaw-cid-", delete=False) as tf:
        cidfile = tf.name

    run_cmd = [
        "docker",
        "run",
        "--rm",
        "--cidfile",
        cidfile,
        "--network",
        network_mode,
        "--workdir",
        "/workspace",
        "--user",
        f"{uid}:{gid}",
        "-v",
        f"{workspace_root}:/workspace",
        "-e",
        "HOME=/tmp",
    ]
    if memory_mb and memory_mb > 0:
        run_cmd += ["--memory", f"{memory_mb}m"]

    run_cmd += [image, "bash", "-lc", command]

    out_chunks: list[str] = []
    err_chunks: list[str] = []

    def _drain(pipe, target: list[str], cb):
        try:
            while True:
                chunk = pipe.readline()
                if chunk == "":
                    break
                target.append(chunk)
                if cb is not None:
                    cb(chunk)
        finally:
            pipe.close()

    try:
        proc = subprocess.Popen(
            run_cmd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if proc.stdout is None or proc.stderr is None:
            raise RuntimeError("Failed to capture docker output streams.")
        out_thread = threading.Thread(target=_drain, args=(proc.stdout, out_chunks, on_stdout_chunk), daemon=True)
        err_thread = threading.Thread(target=_drain, args=(proc.stderr, err_chunks, on_stderr_chunk), daemon=True)
        out_thread.start()
        err_thread.start()
        try:
            proc.wait(timeout=timeout_sec if timeout_sec and timeout_sec > 0 else None)
            status = "success" if proc.returncode == 0 else "failed"
            exit_code = int(proc.returncode)
        except subprocess.TimeoutExpired:
            proc.kill()
            status = "timeout"
            exit_code = 124
            err_chunks.append("Command timed out.\n")
            if on_stderr_chunk is not None:
                on_stderr_chunk("Command timed out.\n")
        out_thread.join(timeout=2)
        err_thread.join(timeout=2)
        stdout = "".join(out_chunks)
        stderr = "".join(err_chunks)
    finally:
        container_id = ""
        try:
            container_id = Path(cidfile).read_text(encoding="utf-8").strip()
        except OSError:
            container_id = ""
        try:
            Path(cidfile).unlink(missing_ok=True)
        except OSError:
            pass

    after = _snapshot_workspace(workspace_root)
    changes = summarize_file_changes(before, after)
    return {
        "exit_code": exit_code,
        "status": status,
        "duration_sec": round(time.time() - start, 3),
        "stdout": stdout,
        "stderr": stderr,
        "container_id": container_id,
        "file_changes": changes,
    }
