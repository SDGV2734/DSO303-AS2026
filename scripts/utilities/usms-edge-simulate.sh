#!/usr/bin/env bash
# Invoke the real Lambda handlers around a simulated origin response.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
EVENT="${1:-$REPO_ROOT/templates/lab-10-viewer-request-event.json}"
if [[ "$EVENT" != /* ]]; then EVENT="$PWD/$EVENT"; fi
export PYTHONDONTWRITEBYTECODE=1
exec python3 "$REPO_ROOT/labs/lab-10-lambda-edge/lab10.py" simulate "$EVENT"
