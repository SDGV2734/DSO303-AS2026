#!/usr/bin/env bash
# End of course only. Requires confirmation and targets Floci exclusively.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source configs/course.env
source configs/lab-13.env
echo 'This permanently deletes Lab 13 alarms, dashboard, filters, central logs, sampling rule and telemetry IAM policy.'
echo 'The Lab 10 notifier and alias, earlier log groups and historical metric samples are preserved.'
read -r -p 'Type CLEANUP-LAB-13 to proceed: ' answer
[[ "$answer" == CLEANUP-LAB-13 ]] || exit 1
local_aws() { aws --profile floci --endpoint-url http://localhost:4566 --region "$AWS_REGION_COURSE" "$@"; }
failure=0
remove() { local_aws "$@" || failure=1; }
remove cloudwatch delete-alarms --alarm-names "$USMS_ALARM_COMPOSITE"
remove cloudwatch delete-alarms --alarm-names "$USMS_ALARM_LAG_HIGH" "$USMS_ALARM_NOTIFY_SILENCE" usms-edge-deny-spike
remove cloudwatch delete-dashboards --dashboard-names "$USMS_DASHBOARD"
remove logs delete-metric-filter --log-group-name /aws/lambda/usms-transcript-notifier --filter-name "$USMS_METRIC_FILTER_NOTIFY"
remove logs delete-metric-filter --log-group-name "$USMS_LOG_GROUP_CENTRAL" --filter-name "$USMS_METRIC_FILTER_ERRORS"
remove logs delete-metric-filter --log-group-name "$USMS_LOG_GROUP_CENTRAL" --filter-name usms-transcript-seconds
remove logs delete-log-group --log-group-name "$USMS_LOG_GROUP_CENTRAL"
remove xray delete-sampling-rule --rule-name "$USMS_XRAY_SAMPLING_RULE"
for role in usms-lambda-exec-role usms-ec2-app-role; do
  remove iam detach-role-policy --role-name "$role" --policy-arn "$USMS_POLICY_OBSERVABILITY_ARN"
done
remove iam delete-policy --policy-arn "$USMS_POLICY_OBSERVABILITY_ARN"
exit "$failure"
