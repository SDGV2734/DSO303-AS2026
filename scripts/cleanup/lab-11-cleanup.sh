#!/usr/bin/env bash
# End of course only. Lab 12 depends on these resources.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo"
source configs/course.env
source configs/lab-11.env
[[ "$AWS_ENDPOINT_URL" == http://localhost:4566 ]]
[[ "$(aws sts get-caller-identity --query Account --output text)" == 000000000000 ]]
printf 'This deletes Lab 11 pipeline, projects, roles and every artifact object version.\n'
read -r -p 'Type DELETE USMS PIPELINE: ' answer
[[ "$answer" == 'DELETE USMS PIPELINE' ]] || exit 1
aws events disable-rule --name usms-enrolment-source-created
aws events remove-targets --rule usms-enrolment-source-created --ids EnrolmentPipeline
aws events delete-rule --name usms-enrolment-source-created
aws codepipeline delete-pipeline --name "$USMS_PIPELINE_NAME"
aws codebuild delete-project --name "$USMS_BUILD_PROJECT"
aws codebuild delete-project --name usms-results-build
for pair in   "$USMS_BUILD_ROLE $USMS_POLICY_CODEBUILD_ARN"   "$USMS_PIPELINE_ROLE $USMS_POLICY_CODEPIPELINE_ARN"   'usms-pipeline-event-role arn:aws:iam::000000000000:policy/USMSStartEnrolmentPipeline'; do
  read -r role policy <<< "$pair"
  aws iam detach-role-policy --role-name "$role" --policy-arn "$policy"
  aws iam delete-role --role-name "$role"
  aws iam delete-policy --policy-arn "$policy"
done
python3 - "$USMS_PIPELINE_BUCKET" <<'PY'
import json
import subprocess
import sys
bucket = sys.argv[1]
assert bucket == "usms-pipeline-artifacts"
cmd = ["aws", "--profile", "floci", "--endpoint-url", "http://localhost:4566", "s3api"]
entries = json.loads(subprocess.check_output(cmd + ["list-object-versions", "--bucket", bucket, "--output", "json"]))
objects = [{"Key":item["Key"],"VersionId":item["VersionId"]}
           for kind in ("Versions","DeleteMarkers") for item in entries.get(kind,[])]
for index in range(0,len(objects),1000):
    result = json.loads(subprocess.check_output(cmd + ["delete-objects","--bucket",bucket,
             "--delete",json.dumps({"Objects":objects[index:index+1000]}),"--output","json"]))
    if result.get("Errors"):
        raise SystemExit(result["Errors"])
PY
aws s3api delete-bucket --bucket "$USMS_PIPELINE_BUCKET"
