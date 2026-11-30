#!/usr/bin/env zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

source "${SCRIPT_DIR}/env.sh"

export PPM_DEFAULT_BACKEND_DIR="${PPM_DEFAULT_BACKEND_DIR:-${PROJECT_ROOT}/backend}"

echo "Building frontend production bundle..."
npm --cache "${npm_config_cache}" --prefix "${PROJECT_ROOT}/frontend" run build

echo "Building Tauri 2 macOS application bundle in ${CARGO_TARGET_DIR}..."
cd "${PROJECT_ROOT}"
"${PROJECT_ROOT}/frontend/node_modules/.bin/tauri" build --bundles app

APP_BUNDLE="${CARGO_TARGET_DIR}/release/bundle/macos/Patent Portfolio Manager.app"
if [ ! -d "${APP_BUNDLE}" ]; then
  echo "ERROR: Expected .app bundle not found at ${APP_BUNDLE}" >&2
  exit 1
fi

echo "Built macOS desktop bundle: ${APP_BUNDLE}"
du -sh "${APP_BUNDLE}"
