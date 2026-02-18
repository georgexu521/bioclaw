import shutil
from pathlib import Path
from typing import Any


REQUIRED_TOOLS = ["fastqc", "bwa", "bcftools", "samtools"]


def _detect_linux_distro() -> str:
    os_release = Path("/etc/os-release")
    if not os_release.exists():
        return "unknown"
    data: dict[str, str] = {}
    for line in os_release.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k] = v.strip().strip('"')
    id_like = (data.get("ID_LIKE") or "").lower()
    distro_id = (data.get("ID") or "").lower()
    merged = f"{distro_id} {id_like}"
    if any(x in merged for x in ["ubuntu", "debian"]):
        return "debian"
    if any(x in merged for x in ["rhel", "centos", "fedora", "rocky", "almalinux"]):
        return "redhat"
    if "arch" in merged:
        return "arch"
    return "unknown"


def _detect_pkg_manager() -> str:
    for name in ["mamba", "conda", "apt-get", "dnf", "yum", "pacman"]:
        if shutil.which(name):
            return name
    return "unknown"


def _command_for_manager(manager: str, tools: list[str]) -> str:
    joined = " ".join(tools)
    if manager == "mamba":
        return f"mamba install -c bioconda -c conda-forge {joined}"
    if manager == "conda":
        return f"conda install -c bioconda -c conda-forge {joined}"
    if manager == "apt-get":
        # fastqc usually exists in apt; bwa/samtools/bcftools generally available.
        return f"sudo apt-get update && sudo apt-get install -y {joined}"
    if manager == "dnf":
        # bcftools/fastqc may require additional repos on some distros.
        return f"sudo dnf install -y {joined}"
    if manager == "yum":
        return f"sudo yum install -y {joined}"
    if manager == "pacman":
        return f"sudo pacman -S --needed {joined}"
    return "Package manager not detected. Install via conda/mamba or container image."


def build_install_guide(config: dict[str, Any]) -> dict[str, Any]:
    tools = list(REQUIRED_TOOLS)
    pipelines = config.get("pipelines", {})
    for name, cmd in pipelines.items():
        first = str(cmd).strip().split(" ")[0] if str(cmd).strip() else ""
        if first and "{" not in first and first not in tools:
            tools.append(first)

    missing = [tool for tool in tools if shutil.which(tool) is None]
    manager = _detect_pkg_manager()
    distro = _detect_linux_distro()
    command = _command_for_manager(manager, missing) if missing else ""
    return {
        "missing_tools": missing,
        "pkg_manager": manager,
        "linux_distro": distro,
        "suggested_command": command,
    }
