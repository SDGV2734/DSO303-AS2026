#!/usr/bin/env bash
# Read-only inventory for the project checkpoint. Output goes to stdout.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source configs/course.env
export AWS_PAGER=''
section() { printf '\n== %s ==\n' "$1"; }
query() {
  aws --profile floci --endpoint-url "$FLOCI_ENDPOINT" --region "$AWS_REGION_COURSE" \
    --cli-connect-timeout 4 --cli-read-timeout 12 "$@" --output text || printf 'API unavailable\n'
}
printf 'USMS project inventory %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
query sts get-caller-identity --query '[Account,Arn]'
printf 'Endpoint %s\n' "$FLOCI_ENDPOINT"
section Identity
query iam list-roles --query "Roles[?starts_with(RoleName, 'usms-')].RoleName"
query iam list-policies --scope Local --query "Policies[?starts_with(PolicyName, 'USMS')].PolicyName"
section Network
query ec2 describe-vpcs --filters Name=tag:Project,Values=USMS --query 'Vpcs[].[VpcId,CidrBlock]'
query ec2 describe-subnets --filters Name=tag:Project,Values=USMS --query 'length(Subnets)'
section Compute
query ec2 describe-instances --filters Name=tag:Project,Values=USMS --query 'Reservations[].Instances[].[InstanceId,State.Name]'
query ecs list-clusters --query clusterArns
query eks list-clusters --query clusters
section 'Storage and functions'
query s3api list-buckets --query "Buckets[?starts_with(Name, 'usms-')].Name"
query lambda list-functions --query "Functions[?starts_with(FunctionName, 'usms-')].[FunctionName,Runtime,TracingConfig.Mode]"
query lambda get-alias --function-name usms-transcript-notifier --name live --query '[AliasArn,FunctionVersion]'
section Pipeline
query codepipeline list-pipelines --query 'pipelines[].name'
query codebuild list-projects --query projects
query ecr describe-repositories --query 'repositories[].repositoryName'
section Observability
query logs describe-log-groups --query 'logGroups[].[logGroupName,retentionInDays]'
query cloudwatch list-metrics --namespace USMS/Application --query 'Metrics[].MetricName' | tr '\t' '\n' | sort -u
query cloudwatch describe-alarms --query 'MetricAlarms[].[AlarmName,MetricName,StateValue]'
query cloudwatch list-dashboards --query 'DashboardEntries[].DashboardName'
section Repository
for pattern in 'labs/lab-*' 'configs/lab-*.env' 'scripts/utilities/verify-lab-*.sh' 'scripts/cleanup/lab-*-cleanup.sh'; do
  printf '%s %s\n' "$pattern" "$(compgen -G "$pattern" | wc -l | tr -d ' ')"
done
section 'Verification'
for n in 05 06 10 11 12 13; do
  verifier="scripts/utilities/verify-lab-$n.sh"
  if [[ -x "$verifier" ]]; then
    result="$("$verifier" 2>&1)" && status=0 || status=$?
    printf '%s exit %s %s\n' "$verifier" "$status" "$(printf '%s\n' "$result" | grep 'PASS=' | tail -1 || true)"
  fi
done
