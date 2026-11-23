"""Read-only Lab 12 configuration and runtime checks."""
import json
from pathlib import Path
import re
import shlex
import sys
import zipfile

from lab12 import (ACCOUNT, APP, BUILD, CLUSTER, CONTAINER, EXEC_ROLE, OUT, PIPELINE, REPO, ROOT,
                   TASK_ROLE, aws, image_state, info, run, running_tasks, service, task)

def read(path):
    return json.loads(Path(path).read_text())

def evidence(name):
    return read(OUT/f"lab-12-{name}.json")

def active_policy(name):
    return aws("iam","get-policy","--policy-arn",f"arn:aws:iam::{ACCOUNT}:policy/{name}")["Policy"]["DefaultVersionId"]

def env_file():
    repo=info(REPO); current=service()["taskDefinition"]; td=task(current)
    stages=aws("codepipeline","get-pipeline","--name",PIPELINE)["pipeline"]["stages"]
    image=image_state(REPO,"r7")
    probe=dict(line.split("=",1) for line in (OUT/"lab-12-deploy-probe.txt").read_text().splitlines())
    vals={
        "USMS_ECR_REPO":REPO,"USMS_ECR_REPO_URI":repo["repositoryUri"],"USMS_ECR_REGISTRY":repo["repositoryUri"].split("/")[0],
        "USMS_ECR_TAG_MUTABILITY":repo["imageTagMutability"],"USMS_ECR_SCAN_ON_PUSH":str(repo["imageScanningConfiguration"]["scanOnPush"]).lower(),
        "USMS_ECR_PORT_RANGE":"5100-5104","USMS_IMAGE_TAG":"r7","USMS_IMAGE_DIGEST":image.get("imageDigest","not-pushed"),
        "USMS_IMAGEDEFS_FILE":"imagedefinitions.json","USMS_DOCKERFILE":"labs/lab-11-cicd/app/Dockerfile",
        "USMS_TASK_FAMILY":REPO,"USMS_TASK_REVISION_CICD":td["revision"],"USMS_TASK_DEF_ARN_CICD":current,
        "USMS_SERVICE_TASK_DEF":current,"USMS_ROLLBACK_REVISION":td["revision"],"USMS_DEPLOY_STAGE":"Deploy",
        "USMS_DEPLOY_ACTION":"DeployToECS","USMS_DEPLOY_PROVIDER":"ECS","USMS_PIPELINE_STAGES":len(stages),
        "USMS_POLICY_CODEBUILD_VERSION":active_policy("USMSCodeBuildBase"),
        "USMS_POLICY_CODEPIPELINE_VERSION":active_policy("USMSCodePipelineBase"),
        "USMS_CODEDEPLOY_SUPPORTED":probe["USMS_CODEDEPLOY_SUPPORTED"],"USMS_CODEDEPLOY_APP":"usms-enrolment-app",
        "USMS_CODEDEPLOY_DG":"usms-enrolment-dg","USMS_APPSPEC_FILE":"templates/lab-12-appspec.yaml",
        "USMS_CICD_DEPLOY_PATH":probe["USMS_CICD_DEPLOY_PATH"],
    }
    assert len(vals)==26 and all(vals.values())
    (ROOT/"configs/lab-12.env").write_text("# Lab 12 local emulator handoff. Registry sidecar owns port 5100.\n"+
        "".join(f"export {k}={shlex.quote(str(v))}\n" for k,v in vals.items()))
    print("configs/lab-12.env: 26 populated exports")

def verify():
    results=[]
    def check(label, verdict):
        results.append(bool(verdict))
        print(("PASS" if verdict else "FAIL")+" "+label)
    identity=aws("sts","get-caller-identity")
    check("Local course account",identity["Account"]==ACCOUNT)
    check("Docker reachable",run(["docker","info","--format","{{.ServerVersion}}"],required=False)[0]==0)
    floci=json.loads(run(["docker","inspect","floci"])[1])[0]
    check("Floci is running",floci["State"]["Running"])
    check("Hybrid persistence enabled","FLOCI_STORAGE_MODE=hybrid" in floci["Config"]["Env"])
    check("ECR sidecar publishes port 5100","5100" in run(["docker","ps","--filter","name=ecr-registry","--format","{{.Ports}}"])[1])
    check("Lab 11 handoff exists",Path("configs/lab-11.env").is_file())
    check("Service survived Compose recreate",evidence("service-before-compose")["services"][0]["taskDefinition"]==
          evidence("service-after-compose")["services"][0]["taskDefinition"])
    repo=info(REPO)
    check("Enrolment repository exists",repo["repositoryName"]==REPO)
    check("Registry URI read back from ECR",repo["repositoryUri"].endswith("/"+REPO))
    check("ECR scanOnPush is configured",repo["imageScanningConfiguration"]["scanOnPush"])
    check("ECR uses AES256",repo["encryptionConfiguration"]["encryptionType"]=="AES256")
    check("Original lab tag mutability restored",repo["imageTagMutability"]=="MUTABLE")
    for tag in ("r6","r7","r7-alt"):
        check(f"ECR indexes {tag}",image_state(REPO,tag).get("imageDigest","").startswith("sha256:"))
    check("Registry token login succeeded","Login Succeeded" in (OUT/"lab-12-docker-login.txt").read_text())
    check("r6 pulled back by registry digest","Digest: sha256:" in (OUT/"lab-12-r6-digest-pull.txt").read_text())
    check("Dockerfile packages dist","COPY dist/" in (APP/"Dockerfile").read_text())
    check("Docker context limited to dist","!dist/**" in (APP/".dockerignore").read_text())
    check("Buildspec packages from dist", "base-directory: dist" in (APP/"buildspec.yml").read_text())
    deployment=evidence("deployment")
    td=task(service()["taskDefinition"]); original=evidence("task-r6")
    check("Service points to recovered r7 revision",td["taskDefinitionArn"]==deployment["TaskAfter"])
    check("Task role is unchanged",td["taskRoleArn"]==original["taskRoleArn"]==TASK_ROLE)
    check("Execution role is unchanged",td["executionRoleArn"]==original["executionRoleArn"]==EXEC_ROLE)
    check("CPU and memory are unchanged",all(td[k]==original[k] for k in ("cpu","memory")))
    check("Container name and port are correct",td["containerDefinitions"][0]["name"]==CONTAINER and
          td["containerDefinitions"][0]["portMappings"][0]["containerPort"]==80)
    check("Task revision references r7",td["containerDefinitions"][0]["image"]==deployment["ImageUri"])
    check("Manual rollback restored known-good revision",evidence("rollback")["good"]==td["taskDefinitionArn"])
    check("Failed revision deregistered",evidence("rollback")["badRevisionStatus"]=="INACTIVE")
    tasks=running_tasks()
    check("Two tasks actually use the selected task revision",len(tasks)==2 and
          all(t["taskDefinitionArn"]==td["taskDefinitionArn"] and t["lastStatus"]=="RUNNING" for t in tasks))
    check("Both Docker containers served r7 and a healthy response",
          all(row["metadata"]["release"]=="r7" and row["health"]=="ok" for row in evidence("runtime-refresh")["runningContainers"]))
    check("CodeBuild policy v2 is default",active_policy("USMSCodeBuildBase")=="v2")
    check("CodePipeline policy v2 is default",active_policy("USMSCodePipelineBase")=="v2")
    project=aws("codebuild","batch-get-projects","--names",BUILD)["projects"][0]
    check("CodeBuild privileged setting stored",project["environment"]["privilegedMode"])
    check("CodeBuild source and artifact modes restored",project["source"]["type"]==project["artifacts"]["type"]=="CODEPIPELINE")
    check("CodeBuild repository environment configured",any(var["name"]=="IMAGE_REPO_URI" and var["value"]==repo["repositoryUri"]
          for var in project["environment"]["environmentVariables"]))
    pipeline=aws("codepipeline","get-pipeline","--name",PIPELINE)["pipeline"]
    check("Pipeline retains three expected stages",[st["name"] for st in pipeline["stages"]]==["Source","Build","Deploy"])
    deploy=pipeline["stages"][2]["actions"][0]
    check("Deploy expects ECS and the BuildOutput artifact",deploy["actionTypeId"]["provider"]=="ECS" and
          deploy["inputArtifacts"]==[{"name":"BuildOutput"}] and deploy["configuration"]["FileName"]=="imagedefinitions.json")
    with zipfile.ZipFile(OUT/"lab-12-r7-build.zip") as z:
        check("Artifact-root ECS image contract",json.loads(z.read("imagedefinitions.json"))==
              [{"name":CONTAINER,"imageUri":deployment["ImageUri"]}])
    green=evidence("blue-green-scaffold")
    check("Green target group matches production health route",all(green["greenTarget"].get(k)==green["blueTarget"].get(k)
          for k in ("TargetType","Protocol","Port","HealthCheckPath","Matcher")))
    check("Blue/green test listener exists on port 8080",green["testListener"]["Port"]==8080)
    check("Blue/green group has actual listener ARNs","<" not in Path("templates/lab-12-codedeploy-deployment-group.json").read_text())
    check("Service still uses rolling ECS controller",service().get("deploymentController",{"type":"ECS"})["type"]=="ECS")
    check("Results repository is immutable",info("usms-results")["imageTagMutability"]=="IMMUTABLE")
    check("Results image and task are registered",image_state("usms-results","r1").get("imageDigest") and
          task("usms-results")["containerDefinitions"][0]["name"]=="results-api")
    tag=evidence("tag-exercises")
    check("r7 retag was demonstrated and restored",tag["original"]!=tag["retagged"] and
          tag["original"]==tag["restored"]==image_state(REPO,"r7")["imageDigest"])
    exports=re.findall(r"^export [A-Z0-9_]+=(\S+)$",Path("configs/lab-12.env").read_text(),re.M)
    check("26 populated Lab 12 exports",len(exports)==26 and all(x not in ("None","''") for x in exports))
    print(f"\nPASS={sum(results)} FAIL={len(results)-sum(results)}")
    print("Scope: the recorded native Deploy provider rejection is documented separately.")
    return not all(results)

if __name__=="__main__":
    assert aws("sts","get-caller-identity")["Account"]==ACCOUNT
    sys.exit({"env":env_file,"verify":verify}[sys.argv[1]]())
