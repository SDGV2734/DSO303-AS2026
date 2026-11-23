"""Provision and verify Lab 12 against the local Floci endpoint."""
import base64
import copy
import datetime
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "labs/lab-11-cicd"))
from lab11 import aws, wait_for
from configure import ACCOUNT, REGION, BUCKET, PIPELINE, BUILD, SOURCE

APP = ROOT / "labs/lab-11-cicd/app"
RESULTS_APP = ROOT / "labs/lab-11-cicd/app-results"
OUT = ROOT / "outputs"
CLUSTER = "usms-ecs-cluster"
SERVICE = "usms-enrolment-svc"
REPO = "usms-enrolment"
CONTAINER = "enrolment-api"
TASK_ROLE = f"arn:aws:iam::{ACCOUNT}:role/usms-ecs-task-role"
EXEC_ROLE = f"arn:aws:iam::{ACCOUNT}:role/usms-ecs-exec-role"
SERVICE_ARN = f"arn:aws:ecs:{REGION}:{ACCOUNT}:service/{CLUSTER}/{SERVICE}"

def write(path, doc):
    (ROOT/path).write_text(json.dumps(doc,indent=2)+"\n")

def save(name,doc):
    write(Path("outputs")/f"lab-12-{name}.json",doc)

def info(name):
    return aws("ecr","describe-repositories","--repository-names",name)["repositories"][0]

def details(name,tag):
    return aws("ecr","describe-images","--repository-name",name,"--image-ids",f"imageTag={tag}",optional=True)

def image_state(name,tag):
    images=details(name,tag).get("imageDetails",[])
    return images[0] if images else {}

def service():
    return aws("ecs","describe-services","--cluster",CLUSTER,"--services",SERVICE)["services"][0]

def task(arn):
    return aws("ecs","describe-task-definition","--task-definition",arn)["taskDefinition"]

def create_repo(name,mutable):
    result=aws("ecr","describe-repositories","--repository-names",name,optional=True)
    if result.get("repositories"):
        return result["repositories"][0]
    return aws("ecr","create-repository","--repository-name",name,"--image-tag-mutability",mutable,
               "--image-scanning-configuration","scanOnPush=true","--encryption-configuration","encryptionType=AES256",
               "--tags","Key=Project,Value=USMS","Key=Tier,Value=app","Key=Lab,Value=12")["repository"]

def run(args, *, env=None, data=None, directory=ROOT, log=None, required=True):
    kwargs={"cwd":directory,"env":env,"input":data,"stdout":subprocess.PIPE,"stderr":subprocess.STDOUT,"timeout":150}
    result=subprocess.run([str(x) for x in args],**kwargs)
    output=result.stdout.decode(errors="replace")
    if log:
        (OUT/f"lab-12-{log}.txt").write_text(output)
    if required and result.returncode:
        raise RuntimeError(f"{shlex.join([str(x) for x in args])}\n{output}")
    return result.returncode,output

def docker_login(uri, directory):
    auth=aws("ecr","get-authorization-token")["authorizationData"][0]["authorizationToken"]
    username,password=base64.b64decode(auth).split(b":",1)
    assert username==b"AWS"
    run(["docker","--config",directory,"login","--username","AWS","--password-stdin",uri.split("/")[0]],
        data=password+b"\n",log="docker-login")

def ledger(name,tag):
    image=image_state(name,tag)
    if not image.get("imageDigest"):
        raise RuntimeError(f"ECR image missing: {name}:{tag}")
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    with (OUT/"lab-12-image-digest.txt").open("a") as stream:
        stream.write(f"{tag} {image['imageDigest']} {now} {name}\n")
    save(f"image-{name}-{tag}",image)
    return image

def host_image(repo,tag,path=APP,base_image=None,*,rebuild_dist=True):
    uri=info(repo)["repositoryUri"]
    ref=f"{uri}:{tag}"
    if rebuild_dist:
        run([ROOT/"scripts/utilities/usms-buildspec-run.sh",path],
            env=dict(os.environ,IMAGE_URI=ref),log=f"local-{repo}-{tag}")
    args=["docker","build","--pull=false","--provenance=false","-t",f"{repo}:{tag}"]
    if base_image:
        args.extend(["--build-arg",f"NGINX_BASE={base_image}"])
    run([*args,path],log=f"docker-build-{repo}-{tag}")
    run(["docker","tag",f"{repo}:{tag}",ref])
    with tempfile.TemporaryDirectory(prefix="lab12-registry-") as directory:
        docker_login(uri,directory)
        _, pushed = run(["docker","--config",directory,"push",ref],log=f"push-{repo}-{tag}")
        pushed_digest=re.search(r"digest: (sha256:[a-f0-9]{64})",pushed)[1]
        if image_state(repo,tag).get("imageDigest")!=pushed_digest:
            # This Floci build indexes the sidecar's account/region path.
            host=uri.split("/",1)[0]
            indexed=f"{host}/{ACCOUNT}/{REGION}/{repo}:{tag}"
            run(["docker","tag",ref,indexed])
            run(["docker","--config",directory,"push",indexed],log=f"indexed-push-{repo}-{tag}")
    image=wait_for(lambda:image_state(repo,tag),lambda x:bool(x.get("imageDigest")),limit=20)
    assert image["imageDigest"] in pushed
    ledger(repo,tag)
    print(ref,image["imageDigest"],flush=True)
    return ref,image

def probe():
    docker_ok=run(["docker","info","--format","{{.ServerVersion}}"],required=False)[0]==0
    name=f"usms-probe-lab12-{os.getpid()}"
    ecr=aws("ecr","create-repository","--repository-name",name,optional=True)
    ecr_ok="repository" in ecr
    if ecr_ok:
        aws("ecr","delete-repository","--repository-name",name)
    ecs=aws("ecs","list-clusters",optional=True)
    cd=aws("deploy","list-applications",optional=True)
    path="A" if ecr_ok and docker_ok and "error" not in ecs else "B" if docker_ok and "error" not in ecs else "C"
    save("support",{"Docker":docker_ok,"ECR":ecr,"ECS":ecs,"CodeDeploy":cd})
    text=f"USMS_CICD_DEPLOY_PATH={path}\nUSMS_CODEDEPLOY_SUPPORTED={'yes' if 'applications' in cd else 'no'}\n"
    (OUT/"lab-12-deploy-probe.txt").write_text(text)
    print(text,end="")

# Keep only fields that RegisterTaskDefinition accepts.
TASK_FIELDS={"family","taskRoleArn","executionRoleArn","networkMode","containerDefinitions","volumes",
             "placementConstraints","requiresCompatibilities","cpu","memory","pidMode","ipcMode",
             "proxyConfiguration","inferenceAccelerators","ephemeralStorage","runtimePlatform",
             "enableFaultInjection","tags"}

def replacement(base,image,*,family=REPO,name=CONTAINER):
    payload={key:copy.deepcopy(value) for key,value in base.items() if key in TASK_FIELDS}
    assert len(payload["containerDefinitions"])==1
    payload["family"]=family
    data=payload["containerDefinitions"][0]
    data["name"]=name
    data["image"]=image
    if family!=REPO:
        if "logConfiguration" in data:
            data["logConfiguration"]["options"]["awslogs-group"]="/usms/ecs/results"
    return payload

def register(doc):
    return aws("ecs","register-task-definition","--cli-input-json",json.dumps(doc))["taskDefinition"]

def set_task(arn, force=False):
    return aws("ecs","update-service","--cluster",CLUSTER,"--service",SERVICE,"--task-definition",arn,
               *(["--force-new-deployment"] if force else []))["service"]

def watch(label, seconds=40):
    history=[]
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        current=service()
        history.append({k:current.get(k) for k in ("taskDefinition","desiredCount","runningCount","pendingCount","deployments","events")})
        save(f"watch-{label}",history)
        if len(current["deployments"])==1 and current["runningCount"]==current["desiredCount"] and current.get("pendingCount",0)==0:
            break
        time.sleep(3)
    print(label, {k:history[-1][k] for k in ("taskDefinition","runningCount","desiredCount")},flush=True)
    return history[-1]

def running_tasks():
    arns=aws("ecs","list-tasks","--cluster",CLUSTER,"--service-name",SERVICE,"--desired-status","RUNNING")["taskArns"]
    if not arns:
        return []
    return aws("ecs","describe-tasks","--cluster",CLUSTER,"--tasks",*arns)["tasks"]

def r6():
    probe()
    create_repo(REPO,"MUTABLE")
    ref,image=host_image(REPO,"r6")
    uri=info(REPO)["repositoryUri"]
    with tempfile.TemporaryDirectory(prefix="lab12-registry-") as directory:
        docker_login(uri,directory)
        run(["docker","image","rm",ref,f"{REPO}:r6"],log="r6-local-image-removal")
        run(["docker","--config",directory,"pull",f"{uri}@{image['imageDigest']}"],log="r6-digest-pull")
    base=task(service()["taskDefinition"])
    write(Path("templates")/"lab-12-taskdef-base.json",{"taskDefinition":base})
    doc=replacement(base,ref)
    write(Path("templates")/"lab-12-taskdef-v3.json",doc)
    new=register(doc)
    save("task-r6",new)
    assert new["cpu"]==base["cpu"] and new["memory"]==base["memory"]
    assert new["executionRoleArn"]==base["executionRoleArn"]==EXEC_ROLE and new["taskRoleArn"]==base["taskRoleArn"]==TASK_ROLE
    assert new["containerDefinitions"][0].get("healthCheck")==base["containerDefinitions"][0].get("healthCheck")
    set_task(new["taskDefinitionArn"])
    watch("r6")
    save("running-r6",running_tasks())

def activate_r6():
    new=json.loads((OUT/"lab-12-task-r6.json").read_text())
    image=image_state(REPO,"r6")
    uri=info(REPO)["repositoryUri"]
    digest_ref=f"{uri}@{image['imageDigest']}"
    indexed=f"{uri.split('/')[0]}/{ACCOUNT}/{REGION}/{REPO}:r6"
    with tempfile.TemporaryDirectory(prefix="lab12-registry-") as directory:
        docker_login(uri,directory)
        run(["docker","image","rm",indexed,digest_ref],required=False,log="r6-final-local-removal")
        run(["docker","--config",directory,"pull",digest_ref],log="r6-digest-pull")
    set_task(new["taskDefinitionArn"])
    watch("r6")
    save("running-r6",running_tasks())

def default_policy(name,filename):
    arn=f"arn:aws:iam::{ACCOUNT}:policy/{name}"
    doc=aws("iam","get-policy","--policy-arn",arn)["Policy"]
    version=doc["DefaultVersionId"]
    target=json.loads((ROOT/filename).read_text())
    existing=aws("iam","get-policy-version","--policy-arn",arn,"--version-id",version)["PolicyVersion"]["Document"]
    if existing!=target:
        aws("iam","create-policy-version","--policy-arn",arn,"--policy-document",f"file://{filename}","--set-as-default")
    result=aws("iam","list-policy-versions","--policy-arn",arn)
    save(f"policy-{name}",result)

def declarations():
    cb=json.loads(Path("policies/usms-codebuild-policy.json").read_text())
    cb["Statement"] += [
        {"Sid":"GetRegistryToken","Effect":"Allow","Action":"ecr:GetAuthorizationToken","Resource":"*"},
        {"Sid":"PushEnrolmentImageOnly","Effect":"Allow","Action":[f"ecr:{a}" for a in
          ("BatchCheckLayerAvailability","InitiateLayerUpload","UploadLayerPart","CompleteLayerUpload",
           "PutImage","BatchGetImage","GetDownloadUrlForLayer","DescribeImages")],
         "Resource":f"arn:aws:ecr:{REGION}:{ACCOUNT}:repository/{REPO}"}]
    cb_path=Path("policies/usms-codebuild-policy-v2.json")
    write(cb_path,cb)
    cp=json.loads(Path("policies/usms-codepipeline-policy.json").read_text())
    ecs_roles={"Sid":"PassEcsRolesOnlyToEcsTasks","Effect":"Allow","Action":"iam:PassRole",
               "Resource":[EXEC_ROLE,TASK_ROLE],"Condition":{"StringEquals":{"iam:PassedToService":"ecs-tasks.amazonaws.com"}}}
    draft=copy.deepcopy(cp)
    draft["Statement"] += [
        {"Effect":"Allow","Action":["ecs:RegisterTaskDefinition","ecs:DescribeTaskDefinition","ecs:DescribeServices","ecs:UpdateService"],
         "Resource":"*"},ecs_roles]
    write(Path("notes/lab-12-my-pipeline-policy.json"),draft)
    cp["Statement"] += [
        {"Sid":"UpdateEnrolmentServiceOnly","Effect":"Allow","Action":["ecs:DescribeServices","ecs:UpdateService"],"Resource":SERVICE_ARN},
        {"Sid":"ReadAndRegisterTaskDefinitions","Effect":"Allow","Action":["ecs:DescribeTaskDefinition","ecs:ListTaskDefinitions",
          "ecs:RegisterTaskDefinition"],"Resource":"*"},ecs_roles]
    cp_path=Path("policies/usms-codepipeline-policy-v2.json")
    write(cp_path,cp)
    default_policy("USMSCodeBuildBase",cb_path)
    default_policy("USMSCodePipelineBase",cp_path)
    project=aws("codebuild","batch-get-projects","--names",BUILD)["projects"][0]
    environment=project["environment"]
    environment["privilegedMode"]=True
    variables={entry["name"]:entry for entry in environment.get("environmentVariables",[])}
    for key,value in (("IMAGE_REPO_URI",info(REPO)["repositoryUri"]),("USMS_PREPUSHED_IMAGE","1")):
        variables[key]={"name":key,"value":value,"type":"PLAINTEXT"}
    environment["environmentVariables"]=list(variables.values())
    build_doc={"name":BUILD,"environment":environment}
    write(Path("templates/lab-12-codebuild-update.json"),build_doc)
    save("codebuild-update",aws("codebuild","update-project","--cli-input-json","file://templates/lab-12-codebuild-update.json"))
    pipeline=aws("codepipeline","get-pipeline","--name",PIPELINE)["pipeline"]
    stages=[stage["name"] for stage in pipeline["stages"]]
    assert stages in (["Source","Build"],["Source","Build","Deploy"]),stages
    if len(stages)==2:
        write(Path("templates/lab-12-pipeline-current.json"),pipeline)
        pipeline["stages"].append({"name":"Deploy","actions":[{"name":"DeployToECS",
            "actionTypeId":{"category":"Deploy","owner":"AWS","provider":"ECS","version":"1"},"runOrder":1,
            "configuration":{"ClusterName":CLUSTER,"ServiceName":SERVICE,"FileName":"imagedefinitions.json","DeploymentTimeout":"10"},
            "inputArtifacts":[{"name":"BuildOutput"}],"outputArtifacts":[]}]})
        write(Path("templates/lab-12-pipeline.json"),{"pipeline":pipeline})
        save("pipeline-update",aws("codepipeline","update-pipeline","--cli-input-json","file://templates/lab-12-pipeline.json"))

def pipeline_run(label,version):
    exec_id=aws("codepipeline","start-pipeline-execution","--name",PIPELINE,
        "--source-revisions",json.dumps([{"actionName":"FetchSource","revisionType":"S3_OBJECT_VERSION_ID","revisionValue":version}]))["pipelineExecutionId"]
    def status():
        return aws("codepipeline","get-pipeline-execution","--pipeline-name",PIPELINE,"--pipeline-execution-id",exec_id)["pipelineExecution"]
    result=wait_for(status,lambda x:x.get("status") not in ("InProgress","Stopping"),limit=120)
    actions=aws("codepipeline","list-action-executions","--pipeline-name",PIPELINE,"--filter",f"pipelineExecutionId={exec_id}")["actionExecutionDetails"]
    save(f"execution-{label}",result)
    save(f"actions-{label}",actions)
    print(label,result["status"],result.get("statusSummary"),exec_id,flush=True)
    return result,actions

def records(arn,label):
    save(f"service-{label}",service())
    save(f"task-{label}",task(arn))
    tasks=running_tasks()
    save(f"running-{label}",tasks)
    return tasks

def verify_runtime(arn,label):
    desired=service()["desiredCount"]
    def matching():
        return [item for item in running_tasks() if item.get("taskDefinitionArn")==arn and item.get("lastStatus")=="RUNNING"]
    try:
        matches=wait_for(matching,lambda items:len(items)==desired,limit=18)
    except TimeoutError:
        matches=matching()
    if len(matches)!=desired:
        set_task(arn,force=True)
        try:
            matches=wait_for(matching,lambda items:len(items)==desired,limit=25)
        except TimeoutError:
            matches=matching()
    save(f"runtime-{label}",{"desired":desired,"matchingTasks":matches,"allRunningTasks":running_tasks()})
    return matches

def pipeline_release():
    before=service()["taskDefinition"]
    old=task(before)
    assert old["containerDefinitions"][0]["image"].endswith(":r6")
    (APP/"VERSION").write_text("r7\n")
    ref,image=host_image(REPO,"r7")
    archive=OUT/"lab-12-source-r7.zip"
    run([ROOT/"scripts/utilities/usms-pack-source.sh",APP,archive])
    up=aws("s3api","put-object","--bucket",BUCKET,"--key",SOURCE,"--body",archive)
    version=up["VersionId"]
    save("source-r7",{"key":SOURCE,**up})
    result,actions=pipeline_run("native-r7",version)
    after=service()["taskDefinition"]
    artifact_key=None
    build_id=None
    deployed_by="CodePipeline ECS action"
    if after==before or task(after)["containerDefinitions"][0]["image"]!=ref:
        deployed_by="Lab 12 direct-S3 build and artifact-driven ECS fallback"
        aws("codebuild","update-project","--name",BUILD,"--source",json.dumps({"type":"S3","location":f"{BUCKET}/{SOURCE}"}),
            "--artifacts",json.dumps({"type":"S3","location":BUCKET,"path":"lab-12","name":"r7.zip","packaging":"ZIP"}))
        try:
            result,actions=pipeline_run("direct-s3-r7",version)
        finally:
            aws("codebuild","update-project","--name",BUILD,"--source","type=CODEPIPELINE","--artifacts","type=CODEPIPELINE")
        by_stage={a["stageName"]:a for a in actions}
        assert by_stage["Build"]["status"]=="Succeeded",by_stage["Build"]
        build_id=by_stage["Build"]["output"]["executionResult"]["externalExecutionId"]
        assert build_id.startswith(BUILD+":")
        artifact_key=build_id.replace(":","-")+".zip"
        path=OUT/"lab-12-r7-build.zip"
        aws("s3api","get-object","--bucket",BUCKET,"--key",artifact_key,path)
        with zipfile.ZipFile(path) as zipped:
            image_defs=json.loads(zipped.read("imagedefinitions.json"))
            meta=json.loads(zipped.read("build-metadata.json"))
            assert image_defs==[{"name":CONTAINER,"imageUri":ref}]
            assert meta["release"]=="r7" and meta["buildId"]==build_id and meta["imageUri"]==ref
            save("artifact-r7",{"key":artifact_key,"files":sorted(zipped.namelist()),"metadata":meta,"imageDefinitions":image_defs})
        after=service()["taskDefinition"]
        if after==before or task(after)["containerDefinitions"][0]["image"]!=ref:
            new=register(replacement(old,image_defs[0]["imageUri"]))
            after=new["taskDefinitionArn"]
            set_task(after,force=True)
        else:
            deployed_by="ECS Deploy action with direct-S3 CodeBuild workaround"
    else:
        build=next(a for a in actions if a["stageName"]=="Build")
        build_id=build["output"]["executionResult"]["externalExecutionId"]
    watch("r7")
    current=service()["taskDefinition"]
    assert current==after and task(current)["containerDefinitions"][0]["image"]==ref
    summary={"SourceVersion":version,"PipelineExecution":result["pipelineExecutionId"],"PipelineStatus":result["status"],
             "BuildId":build_id,"ArtifactKey":artifact_key,"ImageUri":ref,"ImageDigest":image["imageDigest"],
             "TaskBefore":before,"TaskAfter":after,"DeploymentMethod":deployed_by}
    save("deployment",summary)
    (OUT/"lab-12-deploy-evidence.txt").write_text("".join(f"{k}: {v}\n" for k,v in summary.items()))
    records(after,"r7")
    verify_runtime(after,"r7")

def rollback():
    good=service()["taskDefinition"]
    base=task(good)
    uri=info(REPO)["repositoryUri"]
    assert not image_state(REPO,"r8"),"The rollback drill requires an absent r8 tag"
    bad=register(replacement(base,f"{uri}:r8"))
    bad_arn=bad["taskDefinitionArn"]
    save("task-r8",bad)
    try:
        set_task(bad_arn)
        time.sleep(5)
        bad_service=service()
        save("rollback-bad-service",bad_service)
        save("rollback-bad-running-tasks",running_tasks())
    finally:
        set_task(good)
    watch("rollback")
    assert service()["taskDefinition"]==good
    aws("ecs","deregister-task-definition","--task-definition",bad_arn)
    save("rollback",{"good":good,"bad":bad_arn,"restored":service()["taskDefinition"],
        "badRevisionStatus":task(bad_arn)["status"],"automaticRollbackObserved":bad_service["taskDefinition"]==good})
    verify_runtime(good,"after-rollback")

if __name__=="__main__":
    assert aws("sts","get-caller-identity")["Account"]==ACCOUNT
    {"probe":probe,"r6":r6,"activate-r6":activate_r6,"configure":declarations,
     "release":pipeline_release,"rollback":rollback}[sys.argv[1]]()
