#!/usr/bin/env bash
set -euo pipefail
image=$1
registry=${image%%/*}
[[ "$registry" != "$image" ]]
creds=$(mktemp -d)
trap 'rm -rf "$creds"' EXIT
export DOCKER_CONFIG="$creds"
aws ecr get-login-password --region "${AWS_DEFAULT_REGION:-us-east-1}" |
  docker login --username AWS --password-stdin "$registry"
docker build --provenance=false -t "$image" .
docker push "$image"
