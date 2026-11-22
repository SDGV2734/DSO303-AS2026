#!/usr/bin/env bash
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${1:-$repo/labs/lab-11-cicd/app}"
# Use PyYAML when installed and Ruby's standard YAML library on macOS.
if python3 -c 'import yaml' 2>/dev/null; then
  manifest=$(python3 -c 'import json,yaml; print(json.dumps(yaml.safe_load(open("buildspec.yml"))))')
else
  manifest=$(ruby -ryaml -rjson -e 'puts JSON.generate(YAML.safe_load(File.read("buildspec.yml")))')
fi
python3 - "$manifest" <<'PY'
import json, os, subprocess, sys
spec = json.loads(sys.argv[1])
if spec['version'] != 0.2:
    sys.exit('Expected buildspec version 0.2')
environment = os.environ.copy()
for key, value in spec.get('env', {}).get('variables', {}).items():
    environment.setdefault(key, str(value))
for name in ('install', 'pre_build', 'build', 'post_build'):
    print(f'== {name} ==', flush=True)
    phase = spec['phases'][name]
    result = subprocess.run(['bash','-e','-o','pipefail','-c','\n'.join(phase.get('commands', []))], env=environment)
    final = subprocess.run(['bash','-e','-o','pipefail','-c','\n'.join(phase.get('finally', []))], env=environment)
    if result.returncode or final.returncode:
        print(f'{name} failed (commands={result.returncode}, finally={final.returncode})', file=sys.stderr)
        raise SystemExit(result.returncode or final.returncode)
PY
