#!/usr/bin/env bash
# Read-only JSON report, with trigger-specific caps from the lab rubric.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
exec python3 "$REPO_ROOT/labs/lab-10-lambda-edge/lab10_checks.py" report
