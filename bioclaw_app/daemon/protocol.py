import json
import socket
from pathlib import Path
from typing import Any


def load_endpoint(endpoint_file: Path) -> dict[str, Any]:
    if not endpoint_file.exists():
        raise RuntimeError(f"Daemon endpoint not found: {endpoint_file}")
    return json.loads(endpoint_file.read_text(encoding="utf-8"))


def _send_unix(socket_path: Path, payload: dict[str, Any], timeout_sec: int) -> dict[str, Any]:
    if not socket_path.exists():
        raise RuntimeError(f"Daemon socket not found: {socket_path}")
    data = (json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout_sec)
        sock.connect(str(socket_path))
        sock.sendall(data)
        chunks: list[bytes] = []
        while True:
            piece = sock.recv(4096)
            if not piece:
                break
            chunks.append(piece)
            if b"\n" in piece:
                break
    if not chunks:
        raise RuntimeError("Daemon returned no response.")
    text = b"".join(chunks).decode("utf-8").strip()
    return json.loads(text)


def _send_tcp(host: str, port: int, payload: dict[str, Any], timeout_sec: int) -> dict[str, Any]:
    data = (json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8")
    with socket.create_connection((host, port), timeout=timeout_sec) as sock:
        sock.sendall(data)
        chunks: list[bytes] = []
        while True:
            piece = sock.recv(4096)
            if not piece:
                break
            chunks.append(piece)
            if b"\n" in piece:
                break
    if not chunks:
        raise RuntimeError("Daemon returned no response.")
    text = b"".join(chunks).decode("utf-8").strip()
    return json.loads(text)


def send_request(endpoint_file: Path, payload: dict[str, Any], timeout_sec: int = 10) -> dict[str, Any]:
    endpoint = load_endpoint(endpoint_file)
    request_payload = dict(payload)
    request_payload["token"] = endpoint.get("token", "")
    mode = endpoint.get("mode")
    if mode == "unix":
        return _send_unix(Path(endpoint["socket_path"]), request_payload, timeout_sec)
    if mode == "tcp":
        return _send_tcp(str(endpoint["host"]), int(endpoint["port"]), request_payload, timeout_sec)
    raise RuntimeError(f"Unsupported daemon endpoint mode: {mode}")
