#!/usr/bin/env bash
# Validate the inherited policy without applying it; upload the allow trace.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
exec python3 "$REPO_ROOT/labs/lab-10-lambda-edge/lab10_checks.py" readiness
