"""Capture command output for the lab's release audit and assessment."""
import json
from pathlib import Path
import shlex

from lab12 import ACCOUNT, OUT, REGION, aws, run

def cli(*args):
    cmd=["aws","--profile","floci","--region",REGION,"--endpoint-url","http://localhost:4566","--no-cli-pager",*args]
    _, result=run(cmd)
    return f"```console\n$ {shlex.join(cmd)}\n{result.rstrip()}\n```\n\n"

def shell(*args):
    _, result=run(args)
    return f"```console\n$ {shlex.join(args)}\n{result.rstrip()}\n```\n\n"

def generate():
    deploy=json.loads((OUT/"lab-12-deployment.json").read_text())
    tags=json.loads((OUT/"lab-12-tag-exercises.json").read_text())
    exec_id=deploy["PipelineExecution"]
    version=deploy["SourceVersion"]
    good=deploy["TaskAfter"]
    text="# Lab 12 release audit — r7\n\n"
    text+="## 1. Versioned S3 source\n\n"+cli("s3api","head-object","--bucket","usms-pipeline-artifacts",
        "--key","source/usms-enrolment-src.zip","--version-id",version,"--query","{Version:VersionId,ETag:ETag,Size:ContentLength}")
    text+="## 2. Pipeline execution and recorded revision\n\n"+cli("codepipeline","get-pipeline-execution","--pipeline-name",
        "usms-enrolment-pipeline","--pipeline-execution-id",exec_id,"--query",
        "pipelineExecution.{Execution:pipelineExecutionId,Status:status,SourceVersion:artifactRevisions[0].revisionId,Detail:statusSummary}")
    text+="## 3. CodeBuild job attached to the execution\n\n"+cli("codepipeline","list-action-executions",
        "--pipeline-name","usms-enrolment-pipeline","--filter",f"pipelineExecutionId={exec_id}","--query",
        "actionExecutionDetails[?stageName=='Build'].{Build:output.executionResult.externalExecutionId,Status:status}")
    text+=shell("unzip","-p","outputs/lab-12-r7-build.zip","imagedefinitions.json")
    text+="## 4. Image digest\n\n"+cli("ecr","describe-images","--repository-name","usms-enrolment","--image-ids","imageTag=r7",
        "--query","imageDetails[0].{Tag:imageTags[0],Digest:imageDigest,CompressedBytes:imageSizeInBytes}")
    text+="## 5. Registered task definition\n\n"+cli("ecs","describe-task-definition","--task-definition",good,
        "--query","taskDefinition.{Arn:taskDefinitionArn,Image:containerDefinitions[0].image}")
    text+="## 6. Current service and actual containers\n\n"+cli("ecs","describe-services","--cluster","usms-ecs-cluster",
        "--services","usms-enrolment-svc","--query","services[0].{Task:taskDefinition,Desired:desiredCount,Running:runningCount}")
    ids=aws("ecs","list-tasks","--cluster","usms-ecs-cluster","--service-name","usms-enrolment-svc")["taskArns"]
    text+=cli("ecs","describe-tasks","--cluster","usms-ecs-cluster","--tasks",*ids,"--query",
              "tasks[].{TaskRevision:taskDefinitionArn,Status:lastStatus,Image:containers[0].image}")
    text+=shell("jq","-c",".runningContainers[] | {taskDefinitionArn,release:.metadata.release,buildId:.metadata.buildId,health,repoDigests}",
                "outputs/lab-12-runtime-refresh.json")
    text+="## Mutable tag trial\n\n"+shell("jq","{original,retagged,restored,serviceTaskDuringRetag}","outputs/lab-12-tag-exercises.json")
    text+="""The task definition stayed unchanged while the r7 tag resolved to a different manifest. That retagged image was never deployed. The trial then restored the original digest. The registry ledger documents both changes. A task definition that stores a tag does not by itself identify the bytes a later task would pull.

The execution above started the successful build and recorded the source revision. The ECS Deploy provider failed, so the lab's artifact-driven fallback registered the revision. CodeBuild wrote the image definition referencing a previously pushed host image. The runtime metadata therefore says `buildId: local`, and the image bytes are not proven to be a CodeBuild product. The observed task metadata and Docker digests identify the image served during the test. They do not establish which reviewed repository commit was inside the manually uploaded source archive.
"""
    (OUT/"lab-12-release-evidence.md").write_text(text)
    assessment="# Practical 7 assessment\n\n## Task A — Results service\n\n"
    assessment+=cli("ecr","describe-repositories","--repository-names","usms-results","--query",
        "repositories[0].{Name:repositoryName,Mutability:imageTagMutability,Scan:imageScanningConfiguration.scanOnPush,Encryption:encryptionConfiguration.encryptionType}")
    assessment+=cli("ecr","describe-images","--repository-name","usms-results","--image-ids","imageTag=r1","--query",
        "imageDetails[0].{Tag:imageTags[0],Digest:imageDigest}")
    assessment+=cli("ecs","describe-task-definition","--task-definition","usms-results","--query",
        "taskDefinition.{Revision:taskDefinitionArn,Image:containerDefinitions[0].image,Container:containerDefinitions[0].name,TaskRole:taskRoleArn,ExecutionRole:executionRoleArn}")
    assessment+="The results source uses port 80 and writes an image definition for results-api. No results ECS service or pipeline was required.\n\n"
    assessment+="## Task B — Trace the current release\n\n"+text.split("\n\n",1)[1]
    stage={"name":"ApproveProduction","actions":[{"name":"ApproveRelease","actionTypeId":{"category":"Approval",
           "owner":"AWS","provider":"Manual","version":"1"},"runOrder":1,
           "configuration":{"CustomData":"Review the release digest, tests, change record and rollback plan before approving."},
           "inputArtifacts":[],"outputArtifacts":[]}]}
    assessment+="\n## Task C — Named approval before Deploy\n\n"
    assessment+="""Insert ApproveProduction after Build and before Deploy. Grant `codepipeline:PutApprovalResult` for this action only to the named production approver's IAM Identity Center role. The approver sees the execution, configured review instructions, review link if configured, and controls to approve or reject with a comment. Provide the source revision, image digest, test results, change ticket, expected impact and rollback revision. SNS can announce that approval is waiting, but access to that notification does not grant approval permission.

BuildOutput remains in the S3 artifact store. The approval action does not consume or rewrite it. On approval the Deploy action uses the waiting execution's artifact. Rejection or expiry fails the execution. The AWS default timeout is seven days. [AWS manual approvals](https://docs.aws.amazon.com/codepipeline/latest/userguide/approvals.html)

The Lab 12 handout treats the manual approval action as conceptual in this emulator, and this exercise only validates the design fragment.

```json
"""+json.dumps(stage,indent=2)+"\n```\n\n"
    assessment+="## Task D — Verification and version control\n\n"
    assessment+=shell("tail","-5","outputs/lab-12-verify.txt")
    assessment+="Path A for Docker, ECR and ECS. This Floci build rejected the native ECS Deploy provider. Index inspection and commit are manual. The lab outputs are covered by the existing ignore rule.\n"
    (OUT/"lab-12-assessment.md").write_text(assessment)

if __name__=="__main__":
    assert aws("sts","get-caller-identity")["Account"]==ACCOUNT
    generate()
