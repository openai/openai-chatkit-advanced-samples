#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/backend"
VENV_DIR="${BACKEND_DIR}/.venv"
PORT="${PORT:-8001}"

env -u OPENAI_API_KEY UV_PROJECT_ENVIRONMENT="${VENV_DIR}" uv sync --locked --no-dev --directory "${BACKEND_DIR}"
exec "${VENV_DIR}/bin/python" -m uvicorn app.main:app --app-dir "${BACKEND_DIR}" --reload --port "${PORT}"
