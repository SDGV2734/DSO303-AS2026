"""Exercise 4 trigger, Lab 12 handoff values, and read-only verification."""
from datetime import datetime, timezone
import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from lab11 import (ACCOUNT, REGION, ROOT, OUT, APP, BUCKET, BUILD, RESULTS, PIPELINE,
                   RULE, SOURCE, PREFIX, LOCAL_IMAGE, aws, role, role_arn, save, upload)

def eventbridge():
    role("usms-pipeline-event-role","USMSStartEnrolmentPipeline",
         "trust-lab-11-eventbridge","lab-11-eventbridge-policy")
    rule=aws("events","put-rule","--cli-input-json","file://templates/lab-11-eventbridge-rule.json")
    result=aws("events","put-targets","--cli-input-json","file://templates/lab-11-eventbridge-target.json")
    assert result["FailedEntryCount"]==0
    targets=aws("events","list-targets-by-rule","--rule",RULE)
    config=aws("s3api","get-bucket-notification-configuration","--bucket",BUCKET)
    config["EventBridgeConfiguration"]={}
    put=aws("s3api","put-bucket-notification-configuration","--bucket",BUCKET,
            "--notification-configuration",json.dumps(config),optional=True)
    readback=aws("s3api","get-bucket-notification-configuration","--bucket",BUCKET)
    def executions():
        return {entry["pipelineExecutionId"]:entry for entry in aws("codepipeline","list-pipeline-executions",
                "--pipeline-name",PIPELINE).get("pipelineExecutionSummaries",[])}
    def wait_new(previous,seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            current=executions()
            found=[entry for key,entry in current.items() if key not in previous]
            if found:
                return found
            time.sleep(2)
        return []
    before=executions()
    vid=upload(APP,SOURCE,"r5-eventbridge")
    native=wait_new(before,14)
    sample={"version":"0","id":"lab11-explicit-event","source":"aws.s3","account":ACCOUNT,
            "detail-type":"Object Created","time":datetime.now(timezone.utc).isoformat(),
            "region":REGION,"resources":[f"arn:aws:s3:::{BUCKET}"],
            "detail":{"bucket":{"name":BUCKET},"object":{"key":SOURCE,"version-id":vid},"reason":"PutObject"}}
    template=json.loads(Path("templates/lab-11-eventbridge-rule.json").read_text())
    matched=aws("events","test-event-pattern","--event-pattern",template["EventPattern"],
                "--event",json.dumps(sample),optional=True)
    sample["detail"]["object"]["key"]="source/unrelated.zip"
    excluded=aws("events","test-event-pattern","--event-pattern",template["EventPattern"],
                 "--event",json.dumps(sample),optional=True)
    sample["detail"]["object"]["key"]=SOURCE
    put_events={}
    synthetic=[]
    if not native:
        previous=executions()
        put_events=aws("events","put-events","--entries",json.dumps([{
            "Source":sample["source"],"DetailType":sample["detail-type"],"Detail":json.dumps(sample["detail"]),
            "Resources":sample["resources"]
        }]),optional=True)
        synthetic=wait_new(previous,12)
    evidence={"rule":rule,"targets":targets,"notificationWrite":put,"notificationReadback":readback,
              "sourceVersion":vid,"matched":matched,"excluded":excluded,"nativeExecutions":native,
              "syntheticEventResponse":put_events,"syntheticExecutions":synthetic}
    save("eventbridge.json",evidence)
    print(json.dumps(evidence,indent=2))

def env_file():
    build=aws("codebuild","batch-get-projects","--names",BUILD)["projects"][0]
    pipeline=aws("codepipeline","get-pipeline","--name",PIPELINE)["pipeline"]
    version=aws("s3api","head-object","--bucket",BUCKET,"--key",SOURCE)["VersionId"]
    versions=aws("s3api","get-bucket-versioning","--bucket",BUCKET)["Status"]
    support=re.search(r"USMS_CICD_SUPPORT_PATH=([ABC])",(OUT/"lab-11-support-probe.txt").read_text())[1]
    values={
        "USMS_PIPELINE_BUCKET":BUCKET,"USMS_PIPELINE_BUCKET_VERSIONING":versions,
        "USMS_SOURCE_KEY":SOURCE,"USMS_SOURCE_VERSION_ID":version,"USMS_BUILD_ARTIFACT_PREFIX":PREFIX,
        "USMS_BUILD_PROJECT":BUILD,"USMS_BUILD_PROJECT_ARN":build["arn"],"USMS_BUILD_SOURCE_TYPE":build["source"]["type"],
        "USMS_BUILD_IMAGE":build["environment"]["image"],"USMS_BUILD_COMPUTE_TYPE":build["environment"]["computeType"],
        "USMS_BUILD_TIMEOUT_MINUTES":build["timeoutInMinutes"],"USMS_BUILD_LOG_GROUP":f"/aws/codebuild/{BUILD}",
        "USMS_BUILD_ROLE":"usms-codebuild-role","USMS_BUILD_ROLE_ARN":role_arn("usms-codebuild-role"),
        "USMS_POLICY_CODEBUILD":"USMSCodeBuildBase","USMS_POLICY_CODEBUILD_ARN":f"arn:aws:iam::{ACCOUNT}:policy/USMSCodeBuildBase",
        "USMS_PIPELINE_NAME":PIPELINE,"USMS_PIPELINE_STAGE_COUNT":len(pipeline["stages"]),
        "USMS_PIPELINE_ROLE":"usms-codepipeline-role","USMS_PIPELINE_ROLE_ARN":role_arn("usms-codepipeline-role"),
        "USMS_POLICY_CODEPIPELINE":"USMSCodePipelineBase","USMS_POLICY_CODEPIPELINE_ARN":f"arn:aws:iam::{ACCOUNT}:policy/USMSCodePipelineBase",
        "USMS_APP_SRC_DIR":"labs/lab-11-cicd/app","USMS_BUILDSPEC":"labs/lab-11-cicd/app/buildspec.yml",
        "USMS_RELEASE_TAG":(APP/"VERSION").read_text().strip(),"USMS_CICD_SUPPORT_PATH":support
    }
    assert len(values)==26 and all(value not in ("",None,"None") for value in values.values())
    (ROOT/"configs/lab-11.env").write_text("# Lab 11 resource identifiers and local build settings\n"+
        "".join(f"export {key}={shlex.quote(str(value))}\n" for key,value in values.items()))
    print("configs/lab-11.env: 26 populated exports")
    readiness=OUT/"lab-11-lab08b-readiness.txt"
    if readiness.exists():
        previous=readiness.read_text().split("Current source key version:",1)[0]
        readiness.write_text(previous+f"Current source key version: {version}\n")

def verify():
    results=[]
    def check(label, value):
        results.append(bool(value))
        print(("PASS" if value else "FAIL")+" "+label)
    def load(path):
        return json.loads(Path(path).read_text())
    def shell(path):
        return subprocess.run(["bash","-n",path],capture_output=True).returncode==0
    def valid_json(path):
        try:
            return isinstance(load(path),dict)
        except (OSError,ValueError):
            return False
    docker=subprocess.run(["docker","inspect","floci"],capture_output=True,text=True)
    container=json.loads(docker.stdout)[0] if docker.returncode==0 else {}
    check("Floci container running",container.get("State",{}).get("Running"))
    check("Floci storage is durable",any(x in container.get("Config",{}).get("Env",[]) for x in
                                   ("FLOCI_STORAGE_MODE=hybrid","FLOCI_STORAGE_MODE=persistent","FLOCI_STORAGE_MODE=wal")))
    identity=aws("sts","get-caller-identity",optional=True)
    check("AWS CLI reaches Floci","Arn" in identity)
    check("Course account",identity.get("Account")==ACCOUNT)
    for n in (4,10):
        check(f"Lab {n:02} handoff exists",Path(f"configs/lab-{n:02}.env").is_file())
    cluster=aws("ecs","describe-clusters","--clusters","usms-ecs-cluster")["clusters"][0]
    service=aws("ecs","describe-services","--cluster","usms-ecs-cluster","--services","usms-enrolment-svc")["services"][0]
    check("ECS cluster active",cluster["status"]=="ACTIVE")
    check("ECS service active",service["status"]=="ACTIVE")
    check("Container name enrolment-api",any(lb["containerName"]=="enrolment-api" for lb in service["loadBalancers"]))
    check("Artifact bucket exists","error" not in aws("s3api","head-bucket","--bucket",BUCKET,optional=True))
    check("Bucket versioning enabled",aws("s3api","get-bucket-versioning","--bucket",BUCKET).get("Status")=="Enabled")
    public=aws("s3api","get-public-access-block","--bucket",BUCKET,optional=True)
    check("All four public access controls enabled",sum(v is True for v in public.get("PublicAccessBlockConfiguration",{}).values())==4)
    head=aws("s3api","head-object","--bucket",BUCKET,"--key",SOURCE,optional=True)
    check("Source object has a version ID",head.get("VersionId"))
    check("Source has several versions",len(aws("s3api","list-object-versions","--bucket",BUCKET,"--prefix",SOURCE).get("Versions",[]))>=2)
    for kind,policy in (("codebuild","USMSCodeBuildBase"),("codepipeline","USMSCodePipelineBase")):
        name=f"usms-{kind}-role"
        doc=aws("iam","get-role","--role-name",name).get("Role",{})
        check(f"{name} exists",doc.get("RoleName")==name)
        check(f"{kind} service principal stored",any(x.get("Principal",{}).get("Service")==f"{kind}.amazonaws.com"
              for x in doc.get("AssumeRolePolicyDocument",{}).get("Statement",[])))
        arn=f"arn:aws:iam::{ACCOUNT}:policy/{policy}"
        check(f"{policy} exists",aws("iam","get-policy","--policy-arn",arn).get("Policy",{}).get("Arn")==arn)
        check(f"{policy} attached",any(x["PolicyArn"]==arn for x in aws("iam","list-attached-role-policies","--role-name",name)["AttachedPolicies"]))
    passrole=next(x for x in load("policies/usms-codepipeline-policy.json")["Statement"] if x["Action"]=="iam:PassRole")
    check("PassRole scopes role and service",passrole["Resource"]==role_arn("usms-codebuild-role") and
          passrole["Condition"]["StringEquals"]["iam:PassedToService"]=="codebuild.amazonaws.com")
    project=aws("codebuild","batch-get-projects","--names",BUILD)["projects"][0]
    check("Enrolment build project exists",project["name"]==BUILD)
    check("Project receives pipeline source and artifacts",project["source"]["type"]==project["artifacts"]["type"]=="CODEPIPELINE")
    check("Project uses the build role",project["serviceRole"]==role_arn("usms-codebuild-role"))
    check("Local CodeBuild image is configured",project["environment"]["image"]==LOCAL_IMAGE)
    pipeline=aws("codepipeline","get-pipeline","--name",PIPELINE)["pipeline"]
    check("Enrolment pipeline exists",pipeline["name"]==PIPELINE)
    expected_stages = ["Source", "Build"]
    if Path("configs/lab-12.env").is_file():
        expected_stages.append("Deploy")
    check("Pipeline stages match the current lab handoff",
          [x["name"] for x in pipeline["stages"]]==expected_stages)
    source,build=[x["actions"][0] for x in pipeline["stages"][:2]]
    check("S3 source uses exact key without polling",source["actionTypeId"]["provider"]=="S3" and
          source["configuration"]=={"S3Bucket":BUCKET,"S3ObjectKey":SOURCE,"PollForSourceChanges":"false"})
    check("Build action consumes SourceOutput",build["configuration"]["ProjectName"]==BUILD and
          build["inputArtifacts"][0]["name"]=="SourceOutput")
    spec=APP/"buildspec.yml"; text=spec.read_text()
    check("Buildspec exists",spec.is_file())
    check("Buildspec version 0.2",text.startswith("version: 0.2\n"))
    check("Four buildspec phases",set(re.findall(r"^  (\w+):$",text,re.M))>={"install","pre_build","build","post_build"})
    check("Artifact base directory is dist","base-directory: dist" in text)
    check("Smoke test syntax",shell(str(APP/"tests/smoke.sh")))
    for name in ("usms-pack-source","usms-buildspec-run"):
        path=f"scripts/utilities/{name}.sh"
        check(f"{name} executable and syntax valid",bool(Path(path).stat().st_mode&0o111) and shell(path))
    exports=Path("configs/lab-11.env").read_text().splitlines()
    check("Lab 11 environment file exists",bool(exports))
    variables=[line for line in exports if line.startswith("export ")]
    check("26 nonempty environment exports",len(variables)==26 and all(line.split("=",1)[1] not in ("","None","''") for line in variables))
    for name in ("codebuild-project","pipeline"):
        check(f"{name} template valid JSON",valid_json(f"templates/lab-11-{name}.json"))
    check("No unexpanded template variables",all("$" not in Path(f"templates/lab-11-{name}.json").read_text() for name in ("codebuild-project","pipeline")))
    check("Four core IAM documents valid",all(valid_json(f"policies/{name}.json") for name in
          ("trust-codebuild","trust-codepipeline","usms-codebuild-policy","usms-codepipeline-policy")))
    ignored=Path(".gitignore").read_text().splitlines()
    check("Outputs ignored by repository rules","outputs/*" in ignored)
    check("Lab 11 dist ignored by repository rules","labs/lab-11-cicd/*/dist/" in ignored)
    artifact=load(OUT/"lab-11-artifact-r5-fixed.json")
    check("Deployment contract at artifact root", "imagedefinitions.json" in artifact["files"] and
          len(artifact["imageDefinitions"])==1 and artifact["imageDefinitions"][0]["name"]=="enrolment-api")
    check("Recovered execution actually succeeded",load(OUT/"lab-11-execution-r5-fixed.json")["pipelineExecution"]["status"]=="Succeeded")
    print(f"\nPASS={sum(results)} FAIL={len(results)-sum(results)}")
    print("Manual index verification is separate.")
    return not all(results)

if __name__=="__main__":
    assert aws("sts","get-caller-identity")["Account"]==ACCOUNT
    sys.exit({"eventbridge":eventbridge,"env":env_file,"verify":verify}[sys.argv[1]]())
