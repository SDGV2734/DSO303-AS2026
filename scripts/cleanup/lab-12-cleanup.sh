#!/usr/bin/env bash
# End of course only. This removes the Lab 12 ECR images and revisions.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo"
source configs/course.env
source configs/lab-11.env
source configs/lab-12.env
[[ "$AWS_ENDPOINT_URL" == http://localhost:4566 ]]
[[ "$(aws sts get-caller-identity --query Account --output text)" == 000000000000 ]]
printf 'This restores the two-stage pipeline and removes the Lab 12 deployment, images and blue/green scaffold.\n'
read -r -p 'Type DELETE LAB 12 DEPLOYMENT: ' answer
[[ "$answer" == 'DELETE LAB 12 DEPLOYMENT' ]] || exit 1
state=$(aws codepipeline get-pipeline --name "$USMS_PIPELINE_NAME" --query pipeline --output json)
[[ "$(jq -c '[.stages[].name]' <<< "$state")" == '["Source","Build","Deploy"]' ]] ||
  { echo 'Pipeline has changed since Lab 12. Stop and review dependencies.' >&2; exit 1; }
restore=$(jq -c '{pipeline:(.stages |= map(select(.name!="Deploy")))}' <<< "$state")
aws codepipeline update-pipeline --cli-input-json "$restore"
aws ecs update-service --cluster usms-ecs-cluster --service usms-enrolment-svc --task-definition usms-enrolment:2
# Wait for actual workload replacement before touching any image a task may still use.
./scripts/utilities/usms-ecs-watch.sh usms-ecs-cluster usms-enrolment-svc 20
aws iam set-default-policy-version --policy-arn "$USMS_POLICY_CODEBUILD_ARN" --version-id v1
aws iam set-default-policy-version --policy-arn "$USMS_POLICY_CODEPIPELINE_ARN" --version-id v1
aws iam delete-policy-version --policy-arn "$USMS_POLICY_CODEBUILD_ARN" --version-id v2
aws iam delete-policy-version --policy-arn "$USMS_POLICY_CODEPIPELINE_ARN" --version-id v2
aws codebuild update-project --name "$USMS_BUILD_PROJECT" --environment \
  "type=LINUX_CONTAINER,image=$USMS_BUILD_IMAGE,computeType=$USMS_BUILD_COMPUTE_TYPE,privilegedMode=false,environmentVariables=[]"
alb=$(aws elbv2 describe-load-balancers --names usms-enrolment-alb --query 'LoadBalancers[0].LoadBalancerArn' --output text)
listener=$(aws elbv2 describe-listeners --load-balancer-arn "$alb" --query 'Listeners[?Port==`8080`].ListenerArn | [0]' --output text)
[[ "$listener" == None ]] || aws elbv2 delete-listener --listener-arn "$listener"
group=$(aws elbv2 describe-target-groups --names usms-enrolment-tg-green --query 'TargetGroups[0].TargetGroupArn' --output text)
aws elbv2 delete-target-group --target-group-arn "$group"
for td in usms-enrolment:3 "$USMS_TASK_DEF_ARN_CICD" usms-results:1; do
  aws ecs deregister-task-definition --task-definition "$td"
done
aws ecr delete-repository --repository-name usms-results --force
aws ecr delete-repository --repository-name "$USMS_ECR_REPO" --force
