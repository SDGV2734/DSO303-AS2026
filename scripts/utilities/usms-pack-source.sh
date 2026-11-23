#!/usr/bin/env bash
set -euo pipefail
[[ $# -eq 2 ]] || { echo 'Usage: usms-pack-source.sh SOURCE_DIR ARCHIVE' >&2; exit 2; }
python3 - "$1" "$2" <<'PY'
from pathlib import Path
import sys, zipfile
source, output = map(Path, sys.argv[1:])
paths = [source / name for name in ('VERSION', 'buildspec.yml', 'Dockerfile', '.dockerignore')]
for directory in ('src', 'config', 'tests'):
    paths.extend(sorted((source / directory).rglob('*')))
if not all((source / name).is_file() for name in ('VERSION', 'buildspec.yml', 'src/index.html', 'config/service.json', 'tests/smoke.sh')):
    sys.exit('Incomplete source tree')
output.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
    for path in paths:
        if path.is_file() and not any((part.startswith('.') and part != '.dockerignore') or part == '__pycache__' for part in path.relative_to(source).parts):
            archive.write(path, path.relative_to(source))
print(output)
PY
