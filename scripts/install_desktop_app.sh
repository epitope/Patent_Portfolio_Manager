#!/usr/bin/env zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

source "${SCRIPT_DIR}/env.sh"

SRC_APP="${CARGO_TARGET_DIR}/release/bundle/macos/Patent Portfolio Manager.app"
DEST_DIR="${HOME}/Applications"
DEST_APP="${DEST_DIR}/Patent Portfolio Manager.app"

if [ ! -d "${SRC_APP}" ]; then
  echo "App bundle not built yet at ${SRC_APP}. Run scripts/build_desktop_app.sh first." >&2
  exit 1
fi

mkdir -p "${DEST_DIR}"
rm -rf "${DEST_APP}"
cp -R "${SRC_APP}" "${DEST_APP}"

echo "Installed lightweight Patent Portfolio Manager.app to ${DEST_APP}:"
du -sh "${DEST_APP}"
