#!/usr/bin/env bash
set -uo pipefail
fail=0
test_case() {
  local label=$1
  shift
  if "$@" >/dev/null 2>&1; then echo "PASS $label"
  else echo "FAIL $label"; fail=$((fail+1)); fi
}
test_case "index exists" test -f dist/index.html
test_case "health endpoint exists" test -f dist/healthz.html
test_case "release substituted" bash -c 'grep -Fq "release: $(cat VERSION)" dist/index.html && ! grep -q __RELEASE__ dist/index.html'
test_case "timestamp substituted" bash -c 'grep -Eq "built: [0-9]{4}-[0-9]{2}-[0-9]{2}T" dist/index.html && ! grep -q __BUILT_AT__ dist/index.html'
test_case "health endpoint says ok" grep -qx ok dist/healthz.html
test_case "metadata parses" python3 -m json.tool dist/build-metadata.json
test_case "container name matches task definition" python3 -c 'import json,os; assert json.load(open("config/service.json"))["container"] == os.environ["SERVICE_NAME"] + "-api"'
test_case "deployment contract is a one-entry array" python3 -c 'import json,os; d=json.load(open("dist/imagedefinitions.json")); c=json.load(open("config/service.json")); assert isinstance(d,list) and d==[{"name":c["container"],"imageUri":os.environ.get("IMAGE_URI") or "public.ecr.aws/nginx/nginx:stable-alpine"}]'
printf 'Smoke tests failed: %s\n' "$fail"
[ "$fail" -eq 0 ]
