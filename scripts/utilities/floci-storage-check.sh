#!/usr/bin/env bash
# Read-only persistence and shell integration checks; failures return nonzero.
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$REPO_ROOT/configs/course.env"
PASS=0 FAIL=0
check() {
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then printf 'PASS %s\n' "$label"; PASS=$((PASS+1))
  else printf 'FAIL %s\n' "$label"; FAIL=$((FAIL+1)); fi
}
check 'Docker CLI available' command -v docker
check 'Docker daemon answers' docker info
check 'Floci container exists' docker inspect "$FLOCI_CONTAINER_NAME"
state=$(docker inspect "$FLOCI_CONTAINER_NAME" 2>/dev/null || echo '[]')
field() { printf '%s' "$state" | python3 -c 'import json,sys; c=json.load(sys.stdin); c=c[0] if c else {}; exec(sys.argv[1])' "$1"; }
check 'Floci container running' test "$(field 'print(c.get("State",{}).get("Running",False))')" = True
check 'Owned by course Compose project' test "$(field 'print(c.get("Config",{}).get("Labels",{}).get("com.docker.compose.project",""))')" = "$FLOCI_COMPOSE_PROJECT"
mode=$(field 'e=dict(x.split("=",1) for x in c.get("Config",{}).get("Env",[]) if "=" in x); print(e.get("FLOCI_STORAGE_MODE",""))')
check 'Durable storage mode' bash -c '[[ "$1" =~ ^(hybrid|persistent|wal)$ ]]' _ "$mode"
check 'Host data path absolute' test "${FLOCI_HOST_DATA_DIR:0:1}" = /
check 'Host data directory exists' test -d "$FLOCI_HOST_DATA_DIR"
check 'Host data directory populated' test -n "$(ls -A "$FLOCI_HOST_DATA_DIR" 2>/dev/null)"
mount=$(field 'print(next((m.get("Type","")+":"+m.get("Source","") for m in c.get("Mounts",[]) if m.get("Destination")=="/app/data"),""))')
check 'Persistent directory is the expected bind mount' test "$mount" = "bind:$FLOCI_HOST_DATA_DIR"
host=$(field 'e=dict(x.split("=",1) for x in c.get("Config",{}).get("Env",[]) if "=" in x); print(e.get("FLOCI_STORAGE_HOST_PERSISTENT_PATH",""))')
check 'Sidecar persistent host path matches' test "$host" = "$FLOCI_HOST_DATA_DIR"
prune=$(field 'e=dict(x.split("=",1) for x in c.get("Config",{}).get("Env",[]) if "=" in x); print(e.get("FLOCI_STORAGE_PRUNE_VOLUMES_ON_DELETE",""))')
check 'Automatic volume pruning disabled' test "$prune" = false
check 'Course root points to this checkout' test "$COURSE_ROOT" = "$REPO_ROOT"
check 'AWS profile and endpoint point to Floci' bash -c '[[ "$AWS_PROFILE" == floci && "$AWS_ENDPOINT_URL" == http://localhost:4566 ]]'
check 'AWS identity is the local course account' test "$(aws sts get-caller-identity --query Account --output text 2>/dev/null)" = "$ACCOUNT_ID"
check 'Fresh interactive login shell loads course environment' "${SHELL:-/bin/zsh}" -lic '[[ -f "$COURSE_ROOT/configs/course.env" && "$AWS_PROFILE" == floci && "$AWS_ENDPOINT_URL" == http://localhost:4566 ]]'
printf '\nPASS=%s FAIL=%s\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
