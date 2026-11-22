#!/usr/bin/env bash
set -euo pipefail
status=$(cat .smoke-status 2>/dev/null || printf 'not-run')
printf 'release=%s test_status=%s timestamp=%s\n' \
  "$(cat VERSION)" "$status" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > dist/build-summary.txt
