"""Lab 11 deployment and evidence collector for local Floci."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import shutil
import tempfile
import time
import zipfile

from configure import ACCOUNT, REGION, ROOT, BUCKET, PIPELINE, BUILD, RESULTS, BUILD_IMAGE, SOURCE, RULE, role_arn

os.chdir(ROOT)
OUT = ROOT / "outputs"
APP = ROOT / "labs/lab-11-cicd/app"
ENDPOINT = "http://localhost:4566"

def save(name, obj):
    (OUT / f"lab-11-{name}").write_text(json.dumps(obj, indent=2) + "\n")

def aws(*args, optional=False):
    command = ["aws","--profile","floci","--region",REGION,"--endpoint-url",ENDPOINT,
               "--no-cli-pager","--cli-connect-timeout","4","--cli-read-timeout","30",*map(str,args),"--output","json"]
    env = {k:v for k,v in os.environ.items() if k not in ("AWS_ACCESS_KEY_ID","AWS_SECRET_ACCESS_KEY","AWS_SESSION_TOKEN")}
    result = subprocess.run(command,capture_output=True,text=True,env=env,timeout=45)
    if result.returncode:
        if optional:
            return {"error":result.stderr.strip()}
        raise RuntimeError(f"{shlex.join(command[10:])}\n{result.stderr}")
    return json.loads(result.stdout) if result.stdout.strip() else {}

def role(name, policy, trust, permissions):
    role_doc = f"file://policies/{trust}.json"
    if "error" in aws("iam","get-role","--role-name",name,optional=True):
        aws("iam","create-role","--role-name",name,"--assume-role-policy-document",role_doc)
    else:
        aws("iam","update-assume-role-policy","--role-name",name,"--policy-document",role_doc)
    arn=f"arn:aws:iam::{ACCOUNT}:policy/{policy}"
    if "error" in aws("iam","get-policy","--policy-arn",arn,optional=True):
        aws("iam","create-policy","--policy-name",policy,"--policy-document",f"file://policies/{permissions}.json")
    aws("iam","attach-role-policy","--role-name",name,"--policy-arn",arn)

def probe():
    name=f"usms-probe-delete-me-{os.getpid()}"
    cb_list=aws("codebuild","list-projects",optional=True)
    cb=aws("codebuild","create-project","--name",name,"--source","type=NO_SOURCE,buildspec=version: 0.2",
           "--artifacts","type=NO_ARTIFACTS","--environment",f"type=LINUX_CONTAINER,image={BUILD_IMAGE},computeType=BUILD_GENERAL1_SMALL",
           "--service-role",role_arn("usms-lambda-exec-role"),optional=True)
    cb_ok = "project" in cb
    cp=aws("codepipeline","list-pipelines",optional=True)
    cp_ok="error" not in cp
    if cb_ok:
        aws("codebuild","delete-project","--name",name)
    path="A" if cb_ok and cp_ok else "B" if cb_ok or cp_ok else "C"
    details={"codebuild_list":cb_list,"codebuild_create":cb,"codepipeline_list":cp,"temporary_project_deleted":cb_ok,
             "ecr":aws("ecr","describe-repositories",optional=True),"codedeploy":aws("deploy","list-applications",optional=True)}
    save("support-details.json",details)
    message=f"USMS_CICD_SUPPORT_PATH={path}\nCodeBuild create/read/delete: {cb_ok}\nCodePipeline list: {cp_ok}\n"
    (OUT/"lab-11-support-probe.txt").write_text(message)
    print(message, end="")

def setup():
    if "error" in aws("s3api","head-bucket","--bucket",BUCKET,optional=True):
        aws("s3api","create-bucket","--bucket",BUCKET)
    aws("s3api","put-bucket-tagging","--bucket",BUCKET,"--tagging","TagSet=[{Key=Project,Value=USMS},{Key=Tier,Value=pipeline},{Key=Lab,Value=11}]")
    aws("s3api","put-bucket-versioning","--bucket",BUCKET,"--versioning-configuration","Status=Enabled")
    public=aws("s3api","put-public-access-block","--bucket",BUCKET,"--public-access-block-configuration",
               "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true",optional=True)
    save("public-access.json",public)
    key="probe/versioning.txt"
    file=OUT/"lab-11-versioning-probe.txt"
    versions=[]
    for label in ("first","second"):
        file.write_text(label+"\n")
        put=aws("s3api","put-object","--bucket",BUCKET,"--key",key,"--body",file)
        versions.append(put["VersionId"])
    observed=aws("s3api","list-object-versions","--bucket",BUCKET,"--prefix",key).get("Versions",[])
    assert len(set(versions))==2 and set(versions)<={v["VersionId"] for v in observed}
    save("versioning-proof.json",[v for v in observed if v["VersionId"] in versions])
    # Delete only versions created by the probe above.
    for version in versions:
        aws("s3api","delete-object","--bucket",BUCKET,"--key",key,"--version-id",version)
    after=aws("s3api","list-object-versions","--bucket",BUCKET,"--prefix",key)
    save("versioning-after-cleanup.json",after)
    assert not set(versions)&{v["VersionId"] for v in after.get("Versions",[])}
    role("usms-codebuild-role","USMSCodeBuildBase","trust-codebuild","usms-codebuild-policy")
    role("usms-codepipeline-role","USMSCodePipelineBase","trust-codepipeline","usms-codepipeline-policy")
    for name, filename in ((BUILD,"codebuild-project"),(RESULTS,"results-project")):
        if not aws("codebuild","batch-get-projects","--names",name)["projects"]:
            aws("codebuild","create-project","--cli-input-json",f"file://templates/lab-11-{filename}.json")
    print("Versioned artifact store, roles and projects verified")

def upload(path, key, label):
    archive=OUT/f"lab-11-source-{label}.zip"
    subprocess.run(["scripts/utilities/usms-pack-source.sh",str(path),str(archive)],check=True)
    result=aws("s3api","put-object","--bucket",BUCKET,"--key",key,"--body",archive)
    save(f"source-{label}.json",{"Key":key,**result})
    print(f"Uploaded {key}: {result.get('VersionId')}",flush=True)
    return result["VersionId"]

def wait_for(fn, finished, limit=240):
    end=time.monotonic()+limit
    while time.monotonic()<end:
        result=fn()
        if finished(result):
            return result
        time.sleep(3)
    raise TimeoutError(result)

def standalone(name, label, overrides=()):
    start=aws("codebuild","start-build","--project-name",name,*overrides,optional=True)
    save(f"start-{label}.json",start)
    if "error" in start:
        print(start["error"]); return start
    bid=start["build"]["id"]
    print("BUILD",bid,flush=True)
    def get():
        data=aws("codebuild","batch-get-builds","--ids",bid)["builds"][0]
        save(f"build-{label}.json",data)
        return data
    result=wait_for(get,lambda x:x.get("buildComplete") or x.get("buildStatus") not in (None,"IN_PROGRESS"))
    print(result["buildStatus"],flush=True)
    if result.get("logs"):
        logs=result["logs"]
        captured=aws("logs","get-log-events","--log-group-name",logs["groupName"],"--log-stream-name",logs["streamName"],optional=True)
        save(f"logs-{label}.json",captured)
    return result

def start():
    probe()
    setup()
    upload(APP,SOURCE,"r3")
    standalone(BUILD,"standalone-r3")
    results=ROOT/"labs/lab-11-cicd/app-results"
    upload(results,"source/usms-results-src.zip","results-r1")
    standalone(RESULTS,"results-r1")

LOCAL_IMAGE = "usms-codebuild-local:python3.12"
PREFIX = f"{PIPELINE}/BuildOutput/"

def keys(prefix):
    result = aws("s3api","list-objects-v2","--bucket",BUCKET,"--prefix",prefix)
    return {entry["Key"] for entry in result.get("Contents",[])}

def read_artifact(key, label, release, service="enrolment"):
    archive=OUT/f"lab-11-artifact-{label}.zip"
    aws("s3api","get-object","--bucket",BUCKET,"--key",key,archive)
    with zipfile.ZipFile(archive) as zipped:
        names=sorted(zipped.namelist())
        metadata=json.loads(zipped.read("build-metadata.json"))
        image=json.loads(zipped.read("imagedefinitions.json"))
        summary=zipped.read("build-summary.txt").decode().strip() if "build-summary.txt" in names else None
        html=zipped.read("index.html").decode()
    assert metadata["release"]==release and metadata["service"]==service
    assert f"release: {release}" in html and "__RELEASE__" not in html and "__BUILT_AT__" not in html
    assert isinstance(image,list) and len(image)==1 and image[0]["name"]==f"{service}-api" and image[0]["imageUri"]
    result={"key":key,"files":names,"metadata":metadata,"imageDefinitions":image,"summary":summary}
    save(f"artifact-{label}.json",result)
    print(json.dumps(result),flush=True)
    return result

def execute(label, source_version):
    before=keys(PREFIX)
    result=aws("codepipeline","start-pipeline-execution","--name",PIPELINE,"--source-revisions",json.dumps([
        {"actionName":"FetchSource","revisionType":"S3_OBJECT_VERSION_ID","revisionValue":source_version}
    ]),optional=True)
    if "error" in result:
        save(f"source-override-{label}.json",result)
        result=aws("codepipeline","start-pipeline-execution","--name",PIPELINE)
    execution=result["pipelineExecutionId"]
    print(f"PIPELINE {label}: {execution}",flush=True)
    def get():
        record=aws("codepipeline","get-pipeline-execution","--pipeline-name",PIPELINE,"--pipeline-execution-id",execution)
        save(f"execution-{label}.json",record)
        return record["pipelineExecution"]
    state=wait_for(get,lambda x:x.get("status") not in ("InProgress","Stopping"))
    actions=aws("codepipeline","list-action-executions","--pipeline-name",PIPELINE,"--filter",f"pipelineExecutionId={execution}",optional=True)
    save(f"actions-{label}.json",actions)
    save("pipeline-state.json",aws("codepipeline","get-pipeline-state","--name",PIPELINE))
    print(f"{label}: {state['status']}",flush=True)
    return state, actions, keys(PREFIX)-before

def pipeline_artifact(result,label,release):
    state, actions, new=result
    if state["status"]!="Succeeded":
        raise RuntimeError(f"{label}: pipeline status {state['status']}")
    for action in actions.get("actionExecutionDetails",[]):
        if action.get("stageName")=="Build":
            for output in action.get("output",{}).get("outputArtifacts",[]):
                key=output.get("s3location",{}).get("key") or output.get("s3Location",{}).get("key")
                if key and key in keys(PREFIX):
                    return read_artifact(key,label,release)
    for action in actions.get("actionExecutionDetails",[]):
        if action.get("stageName")=="Build":
            build_id=action.get("output",{}).get("executionResult",{}).get("externalExecutionId","")
            if build_id.startswith(BUILD+":"):
                key=build_id.replace(":","-")+".zip"
                if key in keys(key):
                    result=read_artifact(key,label,release)
                    assert result["metadata"]["buildId"]==build_id
                    return result
    if len(new)!=1:
        raise RuntimeError(f"Could not identify {label} BuildOutput: {new}")
    return read_artifact(next(iter(new)),label,release)

def local_examples():
    def run(label, mutate):
        with tempfile.TemporaryDirectory(prefix="lab11-local-") as scratch:
            source=Path(scratch)/"source"
            shutil.copytree(APP,source,ignore=shutil.ignore_patterns("dist",".smoke-status"))
            mutate(source)
            result=subprocess.run(["scripts/utilities/usms-buildspec-run.sh",str(source)],capture_output=True,text=True)
            (OUT/f"lab-11-local-{label}.txt").write_text(result.stdout+result.stderr)
            if (source/"dist/build-summary.txt").exists():
                (OUT/f"lab-11-local-{label}-summary.txt").write_text((source/"dist/build-summary.txt").read_text())
            return result
    def configure(key,value):
        def edit(source):
            path=source/"config/service.json"
            data=json.loads(path.read_text()); data[key]=value
            path.write_text(json.dumps(data,indent=4)+"\n")
        return edit
    assert run("four-space",configure("port",80)).returncode==0
    for label,key,value in (("wrong-port","port",8080),("wrong-container","container","enrolment-api-v2")):
        result=run(label,configure(key,value))
        assert result.returncode and "pre_build failed" in result.stderr and str(value) in result.stderr
    fail=run("smoke-fail",lambda p:(p/"src/healthz.html").write_text("broken\n"))
    assert fail.returncode and "test_status=1" in (OUT/"lab-11-local-smoke-fail-summary.txt").read_text()

def services():
    """Provision the local build image settings and run the two standalone projects."""
    releases = (
        (BUILD, "codebuild-project", APP, SOURCE, "enrolment"),
        (RESULTS, "results-project", ROOT/"labs/lab-11-cicd/app-results",
         "source/usms-results-src.zip", "results"),
    )
    for name, template, source, key, service in releases:
        doc = json.loads(Path(f"templates/lab-11-{template}.json").read_text())
        doc.pop("description", None)
        doc.pop("tags", None)
        doc["environment"]["image"] = LOCAL_IMAGE
        # Floci discovers the root buildspec only when no explicit filename is supplied.
        doc["source"].pop("buildspec", None)
        aws("codebuild", "update-project", "--cli-input-json", json.dumps(doc))
        release = (source/"VERSION").read_text().strip()
        label = f"standalone-{service}-{release}"
        upload(source, key, label)
        result = standalone(name, label)
        if result["buildStatus"] != "SUCCEEDED":
            raise RuntimeError(f"{name}: {result['buildStatus']}")
        read_artifact(f"{name}-{result['buildNumber']}.zip", label, release, service)
    if "error" in aws("codepipeline", "get-pipeline", "--name", PIPELINE, optional=True):
        save("pipeline-create.json", aws("codepipeline", "create-pipeline",
             "--cli-input-json", "file://templates/lab-11-pipeline.json"))
    aws("codebuild", "update-project", "--name", BUILD, "--source", "type=CODEPIPELINE",
        "--artifacts", "type=CODEPIPELINE")
    save("standalone-after-conversion.json", aws("codebuild", "start-build", "--project-name", BUILD, optional=True))

def fallback_pipeline():
    """Use the emulator's direct-S3 build path and restore the lab's final project modes."""
    standalone_spec={"type":"S3","location":f"{BUCKET}/{SOURCE}"}
    output_spec={"type":"S3","location":BUCKET,"path":"build","name":f"{BUILD}.zip","packaging":"ZIP","namespaceType":"NONE"}
    aws("codebuild","update-project","--name",BUILD,"--source",json.dumps(standalone_spec),"--artifacts",json.dumps(output_spec))
    try:
        fallback_runs()
    finally:
        aws("codebuild","update-project","--name",BUILD,"--source","type=CODEPIPELINE","--artifacts","type=CODEPIPELINE")

def fallback_runs():
    local_examples()
    with tempfile.TemporaryDirectory(prefix="lab11-finally-") as scratch:
        source=Path(scratch)/"source"
        shutil.copytree(APP,source,ignore=shutil.ignore_patterns("dist",".smoke-status"))
        (source/"src/healthz.html").write_text("intentional failed smoke test\n")
        key="exercise/usms-enrolment-smoke-fail.zip"
        upload(source,key,"smoke-fail-verified")
        aws("codebuild","update-project","--name",BUILD,"--source",f"type=S3,location={BUCKET}/{key}")
        try:
            fail=standalone(BUILD,"finally-fail-verified")
        finally:
            aws("codebuild","update-project","--name",BUILD,"--source",f"type=S3,location={BUCKET}/{SOURCE}")
        assert fail["buildStatus"]=="FAILED"
        artifact=read_artifact(f"{BUILD}-{fail['buildNumber']}.zip","finally-fail-verified",(APP/"VERSION").read_text().strip())
        assert "test_status=1" in artifact["summary"]
    for label in ("r4","r5"):
        (APP/"VERSION").write_text(label+"\n")
        vid=upload(APP,SOURCE,label)
        pipeline_artifact(execute(label,vid),label,label)
    counts={"sourceVersions":len(aws("s3api","list-object-versions","--bucket",BUCKET,"--prefix",SOURCE).get("Versions",[])),
            "buildOutputObjects":len(keys(PREFIX))}
    save("r5-counts.json",counts)
    print(counts,flush=True)
    with tempfile.TemporaryDirectory(prefix="lab11-bad-config-") as scratch:
        source=Path(scratch)/"source"
        shutil.copytree(APP,source,ignore=shutil.ignore_patterns("dist",".smoke-status"))
        path=source/"config/service.json"
        config=json.loads(path.read_text()); config["container"]="enrolment-api-v2"
        path.write_text(json.dumps(config,indent=4)+"\n")
        bad=upload(source,SOURCE,"wrong-container")
        status, _, _=execute("wrong-container",bad)
        assert status["status"]=="Failed"
        last=aws("codebuild","list-builds-for-project","--project-name",BUILD).get("ids",[])
        if last:
            record=aws("codebuild","batch-get-builds","--ids",last[0])["builds"][0]
            save("build-wrong-container.json",record)
            logs=record.get("logs",{})
            if logs:
                save("logs-wrong-container.json",aws("logs","get-log-events","--log-group-name",logs["groupName"],
                     "--log-stream-name",logs["streamName"],optional=True))
        fixed=upload(APP,SOURCE,"r5-fixed")
    result=pipeline_artifact(execute("r5-fixed",fixed),"r5-fixed","r5")
    (OUT/"lab-11-lab08b-readiness.txt").write_text(
        f"Pipeline: {PIPELINE}\nArtifact: s3://{BUCKET}/{result['key']}\nSource version: {fixed}\n"
        f"Release: {result['metadata']['release']}\nimagedefinitions.json: {json.dumps(result['imageDefinitions'])}\n")
    subprocess.run(["scripts/utilities/usms-buildspec-run.sh",str(APP)],check=True)

if __name__=="__main__":
    assert aws("sts","get-caller-identity")["Account"]==ACCOUNT
    {"start":start,"probe":probe,"setup":setup,"services":services,"fallback-pipeline":fallback_pipeline,"local-examples":local_examples}[sys.argv[1]]()
