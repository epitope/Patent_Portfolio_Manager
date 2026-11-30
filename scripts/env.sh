#!/usr/bin/env zsh
# Environment setup redirecting toolchains, caches, and temp dirs to PPM_TOOLCHAINS_DIR
# (defaulting to <repo>/.toolchains) so the internal SSD stays uncluttered.

if [ -n "${ZSH_VERSION:-}" ]; then
  _PPM_ENV_SCRIPT="${(%):-%x}"
elif [ -n "${BASH_VERSION:-}" ]; then
  _PPM_ENV_SCRIPT="${BASH_SOURCE[0]}"
else
  _PPM_ENV_SCRIPT="$0"
fi
_PPM_ENV_DIR="$(cd "$(dirname "${_PPM_ENV_SCRIPT}")" && pwd)"

export PPM_PROJECT_ROOT="${PPM_PROJECT_ROOT:-$(cd "${_PPM_ENV_DIR}/.." && pwd)}"
export PPM_TOOLCHAINS_DIR="${PPM_TOOLCHAINS_DIR:-${PPM_PROJECT_ROOT}/.toolchains}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-${PPM_TOOLCHAINS_DIR}/uv-cache}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-${PPM_TOOLCHAINS_DIR}/uv-python}"
export UV_TOOL_DIR="${UV_TOOL_DIR:-${PPM_TOOLCHAINS_DIR}/uv-tools}"
export npm_config_cache="${npm_config_cache:-${PPM_TOOLCHAINS_DIR}/npm-cache}"
export RUSTUP_HOME="${RUSTUP_HOME:-${PPM_TOOLCHAINS_DIR}/rustup}"
export CARGO_HOME="${CARGO_HOME:-${PPM_TOOLCHAINS_DIR}/cargo}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-${PPM_TOOLCHAINS_DIR}/cargo-target}"
export TMPDIR="${PPM_TMPDIR:-${PPM_TOOLCHAINS_DIR}/tmp}"
export TEMP="${TMPDIR}"
export TMP="${TMPDIR}"
export PATH="${CARGO_HOME}/bin:${PATH}"

mkdir -p "${UV_CACHE_DIR}" "${UV_PYTHON_INSTALL_DIR}" "${UV_TOOL_DIR}" "${npm_config_cache}" "${RUSTUP_HOME}" "${CARGO_HOME}" "${CARGO_TARGET_DIR}" "${TMPDIR}"
