#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "${SCRIPT_DIR}/pyproject.toml" ]]; then
  PROJECT_ROOT="${SCRIPT_DIR}"
else
  PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
fi
LOCAL_BIN="${HOME}/.local/bin"
RUNTIME_DIR="${HOME}/.bioclaw-runtime"
PATH_LINE='export PATH="$HOME/.local/bin:$PATH"'
PATH_MARKER="# bioclaw installer PATH"

log() {
  printf '%s\n' "$*"
}

_append_path_line_if_missing() {
  local rc_file="$1"
  mkdir -p "$(dirname "${rc_file}")"
  touch "${rc_file}"
  if grep -Fqs "${PATH_MARKER}" "${rc_file}" || grep -Fqs "${PATH_LINE}" "${rc_file}"; then
    return 0
  fi
  {
    printf '\n%s\n' "${PATH_MARKER}"
    printf '%s\n' "${PATH_LINE}"
  } >> "${rc_file}"
}

ensure_local_bin_hint() {
  local shell_name
  shell_name="$(basename "${SHELL:-}")"
  if [[ "${shell_name}" == "zsh" ]]; then
    _append_path_line_if_missing "${HOME}/.zshrc"
  elif [[ "${shell_name}" == "bash" ]]; then
    _append_path_line_if_missing "${HOME}/.bashrc"
    _append_path_line_if_missing "${HOME}/.bash_profile"
  else
    _append_path_line_if_missing "${HOME}/.profile"
  fi

  case ":${PATH:-}:" in
    *":${LOCAL_BIN}:"*) ;;
    *)
      export PATH="${LOCAL_BIN}:${PATH}"
      log ""
      log "已将 ${LOCAL_BIN} 写入 shell 配置文件。"
      log "请执行以下命令立即生效（或重开终端）："
      if [[ "${shell_name}" == "zsh" ]]; then
        log "  source ~/.zshrc"
      elif [[ "${shell_name}" == "bash" ]]; then
        log "  source ~/.bashrc  # 或 source ~/.bash_profile"
      else
        log "  source ~/.profile"
      fi
      ;;
  esac
}

bootstrap_default_workspace() {
  local ws_path="${PROJECT_ROOT}/workspace"
  local bioclaw_cmd="${LOCAL_BIN}/bioclaw"
  if [[ ! -x "${bioclaw_cmd}" ]]; then
    bioclaw_cmd="bioclaw"
  fi

  log ""
  log "初始化默认 workspace: ${ws_path}"
  if "${bioclaw_cmd}" config workspace set "${ws_path}" --init-if-missing >/dev/null 2>&1; then
    log "默认 workspace 已设置完成。"
  else
    log "提示：自动设置默认 workspace 失败。"
    log "你可以稍后手动执行："
    log "  bioclaw config workspace set \"${ws_path}\" --init-if-missing"
  fi
}

install_with_pipx() {
  if ! command -v pipx >/dev/null 2>&1; then
    log "未检测到 pipx，尝试安装到当前用户目录..."
    python3 -m pip install --user -U pipx >/dev/null 2>&1 || return 1
    python3 -m pipx ensurepath >/dev/null 2>&1 || true
    export PATH="${LOCAL_BIN}:${PATH}"
  fi

  if ! command -v pipx >/dev/null 2>&1; then
    return 1
  fi

  if pipx list 2>/dev/null | grep -q "package bioclaw"; then
    log "检测到已存在 pipx 安装，执行重装更新..."
    pipx uninstall bioclaw >/dev/null 2>&1 || true
  fi
  if ! pipx install "${PROJECT_ROOT}"; then
    log "pipx 安装失败。"
    return 1
  fi
  log ""
  log "安装完成（pipx）。以后直接运行："
  log "  bioclaw"
  log "首次运行会自动进入一键 setup（若尚未配置）。"
  ensure_local_bin_hint
  bootstrap_default_workspace
}

install_with_runtime_wrapper() {
  log "回退方案：创建独立运行时 ${RUNTIME_DIR}"
  python3 -m venv "${RUNTIME_DIR}"
  "${RUNTIME_DIR}/bin/python" -m pip install -U pip >/dev/null
  "${RUNTIME_DIR}/bin/pip" install -e "${PROJECT_ROOT}" >/dev/null

  mkdir -p "${LOCAL_BIN}"
  cat > "${LOCAL_BIN}/bioclaw" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
exec "${HOME}/.bioclaw-runtime/bin/bioclaw" "$@"
EOF
  chmod +x "${LOCAL_BIN}/bioclaw"

  log ""
  log "安装完成（runtime wrapper）。以后直接运行："
  log "  bioclaw"
  log "首次运行会自动进入一键 setup（若尚未配置）。"
  ensure_local_bin_hint
  bootstrap_default_workspace
}

main() {
  log "BioClaw 一键安装开始..."
  log "项目目录: ${PROJECT_ROOT}"
  if install_with_pipx; then
    exit 0
  fi
  log "pipx 安装失败，改用回退方案。"
  install_with_runtime_wrapper
}

main "$@"
