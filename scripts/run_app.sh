#!/usr/bin/env zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

source "${SCRIPT_DIR}/env.sh"

cd "${PROJECT_ROOT}/backend"
echo "Starting Patent Portfolio Manager on http://127.0.0.1:8765 ..."
echo "Press Ctrl+C to stop the local server."

if [ "${PPM_NO_BROWSER:-0}" != "1" ]; then
  (sleep 1.5 && open "http://127.0.0.1:8765") &
fi

exec "${PROJECT_ROOT}/backend/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8765
