#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "Cleaning temporary runtime files under: ${ROOT_DIR}"

remove_dir_if_exists() {
  local rel="$1"
  local abs="${ROOT_DIR}/${rel}"
  if [[ -d "${abs}" ]]; then
    rm -rf "${abs}"
    echo "removed ${rel}/"
  fi
}

remove_file_if_exists() {
  local rel="$1"
  local abs="${ROOT_DIR}/${rel}"
  if [[ -f "${abs}" ]]; then
    rm -f "${abs}"
    echo "removed ${rel}"
  fi
}

remove_dir_if_exists ".tmp"
remove_dir_if_exists ".cache"
remove_dir_if_exists ".logs"
remove_dir_if_exists ".artifacts"
remove_dir_if_exists "workspace/.tmp"
remove_dir_if_exists "workspace/.cache"
remove_dir_if_exists "workspace/.logs"
remove_dir_if_exists "workspace/.artifacts"
remove_dir_if_exists "scripts/tmp"

remove_file_if_exists ".DS_Store"
remove_file_if_exists "workspace/.DS_Store"

echo "Done."
