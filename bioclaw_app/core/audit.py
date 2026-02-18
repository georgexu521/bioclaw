import hashlib
import json
from pathlib import Path
from typing import Any

from .constants import AUDIT_FILE, CONFIG_DIR
from .workspace import ensure_dir


def append_audit(workspace_root: Path, entry: dict[str, Any]) -> None:
    audit_path = workspace_root / CONFIG_DIR / AUDIT_FILE
    ensure_dir(audit_path.parent)
    prev_hash = ""
    if audit_path.exists():
        with audit_path.open("rb") as fh:
            lines = fh.readlines()
            if lines:
                try:
                    prev = json.loads(lines[-1].decode("utf-8"))
                    prev_hash = prev.get("entry_hash", "")
                except json.JSONDecodeError:
                    prev_hash = ""
    body = dict(entry)
    body["prev_hash"] = prev_hash
    serialized = json.dumps(body, sort_keys=True, ensure_ascii=True)
    body["entry_hash"] = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    with audit_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=True) + "\n")
