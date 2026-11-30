#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
echo "[deploy] Installing application dependencies"
npm install --include=dev --include=optional --no-audit --no-fund
echo "[deploy] Building application"
npm run build
echo "[deploy] Starting application"
exec node server.mjs
