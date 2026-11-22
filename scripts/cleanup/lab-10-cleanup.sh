#!/usr/bin/env bash
# END OF COURSE ONLY. Destructive: preserve these resources for later labs.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"
source configs/course.env
source configs/lab-10.env
[[ "$AWS_ENDPOINT_URL" == http://localhost:4566 ]] || { echo 'Local endpoint required'; exit 1; }
[[ "$(aws sts get-caller-identity --query Account --output text)" == 000000000000 ]] || exit 1
cat <<'WARNING'
This permanently removes all four Lab 10 functions, their versions and alias,
the course CloudFront distribution, and every object in usms-student-data.
Later labs depend on these resources. The dedicated edge role is also removed.
The original Lab 01 Lambda role and its policies are retained.
WARNING
read -r -p 'Type DELETE USMS EDGE FUNCTIONS: ' answer
[[ "$answer" == 'DELETE USMS EDGE FUNCTIONS' ]] || exit 1
# Stop just this notification, preserving any later unrelated destinations.
aws s3api get-bucket-notification-configuration --bucket usms-student-data > outputs/lab-10-cleanup-notifications.json
python3 - <<'PY'
import json
p='outputs/lab-10-cleanup-notifications.json'
d=json.load(open(p)); d['LambdaFunctionConfigurations']=[x for x in d.get('LambdaFunctionConfigurations',[]) if x.get('Id')!='usms-transcript-upload']
if any(d.get(k) for k in ['LambdaFunctionConfigurations','TopicConfigurations','QueueConfigurations','EventBridgeConfiguration']):
    raise SystemExit('Other lab notifications remain. Stop and review dependencies before deleting the bucket.')
json.dump(d,open(p,'w'))
PY
aws s3api put-bucket-notification-configuration --bucket usms-student-data --notification-configuration file://outputs/lab-10-cleanup-notifications.json
if [[ "$USMS_CLOUDFRONT_DIST_ID" != not-created ]]; then
  aws cloudfront get-distribution-config --id "$USMS_CLOUDFRONT_DIST_ID" > outputs/lab-10-cleanup-distribution.json
  etag=$(python3 - <<'PY'
import json
p='outputs/lab-10-cleanup-distribution.json'; d=json.load(open(p)); print(d['ETag']); c=d['DistributionConfig']; c['Enabled']=False; c['DefaultCacheBehavior']['LambdaFunctionAssociations']={'Quantity':0}; json.dump(c,open('outputs/lab-10-cleanup-disabled.json','w'))
PY
)
  aws cloudfront update-distribution --id "$USMS_CLOUDFRONT_DIST_ID" --if-match "$etag" --distribution-config file://outputs/lab-10-cleanup-disabled.json
  aws cloudfront wait distribution-deployed --id "$USMS_CLOUDFRONT_DIST_ID"
  etag=$(aws cloudfront get-distribution-config --id "$USMS_CLOUDFRONT_DIST_ID" --query ETag --output text)
  aws cloudfront delete-distribution --id "$USMS_CLOUDFRONT_DIST_ID" --if-match "$etag"
fi
aws lambda remove-permission --function-name usms-transcript-notifier --qualifier live --statement-id usms-s3-transcript-upload
aws lambda delete-alias --function-name usms-transcript-notifier --name live
for fn in usms-edge-viewer-request usms-edge-origin-response usms-edge-viewer-response usms-transcript-notifier; do
  aws lambda delete-function --function-name "$fn"
done
# Refuse to silently leave historical versions if a later S3 lab enabled versioning.
versioning=$(aws s3api get-bucket-versioning --bucket usms-student-data --query Status --output text)
[[ "$versioning" == None || -z "$versioning" ]] || { echo 'Bucket has versioning history: review the later S3 cleanup procedure.'; exit 1; }
aws s3 rm s3://usms-student-data --recursive
aws s3api delete-bucket --bucket usms-student-data
aws iam detach-role-policy --role-name usms-edge-exec-role --policy-arn arn:aws:iam::000000000000:policy/USMSEdgeBasic
aws iam delete-role --role-name usms-edge-exec-role
aws iam delete-policy --policy-arn arn:aws:iam::000000000000:policy/USMSEdgeBasic
echo 'Cleanup finished. Original Lab 01 Lambda role retained.'
