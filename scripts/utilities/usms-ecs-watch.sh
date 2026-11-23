#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$root/configs/course.env"
cluster=${1:-usms-ecs-cluster}
service=${2:-usms-enrolment-svc}
iterations=${3:-20}
for ((i=1;i<=iterations;i++)); do
  echo "Poll $i/$iterations"
  service_json=$(aws ecs describe-services --cluster "$cluster" --services "$service" --query 'services[0]' --output json)
  jq -r '.deployments[] | [.status,.taskDefinition,.desiredCount,.runningCount,.pendingCount,(.rolloutState // "unknown")] | @tsv' <<< "$service_json"
  read -r -a ids <<< "$(aws ecs list-tasks --cluster "$cluster" --service-name "$service" --query taskArns --output text)"
  actual='[]'
  if [[ ${#ids[@]} -gt 0 && ${ids[0]} != None ]]; then
    actual=$(aws ecs describe-tasks --cluster "$cluster" --tasks "${ids[@]}" --query tasks --output json)
  fi
  expected=$(jq -r .taskDefinition <<< "$service_json")
  jq -r '.[] | [.lastStatus,.taskDefinitionArn,.taskArn] | @tsv' <<< "$actual"
  if jq -e --arg expected "$expected" --argjson desired "$(jq .desiredCount <<< "$service_json")" \
      '[.[]|select(.lastStatus=="RUNNING" and .taskDefinitionArn==$expected)]|length==$desired' <<< "$actual" >/dev/null; then
    echo "Settled: running tasks match the configured task definition."
    exit 0
  fi
  if (( i < iterations )); then sleep 3; fi
done
exit 1
