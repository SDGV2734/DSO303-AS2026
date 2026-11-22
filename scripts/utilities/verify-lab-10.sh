#!/usr/bin/env bash
# Read-only configuration verification; version-control inspection stays manual.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
exec python3 "$REPO_ROOT/labs/lab-10-lambda-edge/verify.py"
