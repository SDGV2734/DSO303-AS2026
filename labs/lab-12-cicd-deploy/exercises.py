"""Exercise and assessment resources, separate from the live deployment path."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from lab12 import (ACCOUNT, APP, CLUSTER, CONTAINER, OUT, REPO, RESULTS_APP, SERVICE, ROOT,
                   aws, create_repo, docker_login, host_image, image_state, info, ledger, records,
                   register, replacement, run, save, service, task, write)

def scaffold():
    alb=aws("elbv2","describe-load-balancers","--names","usms-enrolment-alb")["LoadBalancers"][0]
    blue=aws("elbv2","describe-target-groups","--names","usms-enrolment-tg")["TargetGroups"][0]
    green_name="usms-enrolment-tg-green"
    green=aws("elbv2","describe-target-groups","--names",green_name,optional=True).get("TargetGroups",[])
    if not green:
        keys=("Protocol","Port","VpcId","TargetType","HealthCheckProtocol","HealthCheckPort","HealthCheckEnabled",
              "HealthCheckPath","HealthCheckIntervalSeconds","HealthCheckTimeoutSeconds","HealthyThresholdCount",
              "UnhealthyThresholdCount","Matcher")
        group={k:blue[k] for k in keys if k in blue}
        group["Name"]=green_name
        green=aws("elbv2","create-target-group","--cli-input-json",json.dumps(group))["TargetGroups"]
    green=green[0]
    listeners=aws("elbv2","describe-listeners","--load-balancer-arn",alb["LoadBalancerArn"])["Listeners"]
    prod=next(x for x in listeners if x["Port"]==80)
    test=next((x for x in listeners if x["Port"]==8080),None)
    if not test:
        test=aws("elbv2","create-listener","--load-balancer-arn",alb["LoadBalancerArn"],"--protocol","HTTP",
                 "--port","8080","--default-actions",json.dumps([{"Type":"forward","TargetGroupArn":green["TargetGroupArn"]}]))["Listeners"][0]
    save("blue-green-scaffold",{"productionListener":prod,"testListener":test,"blueTarget":blue,"greenTarget":green})
    group={
        "applicationName":"usms-enrolment-app","deploymentGroupName":"usms-enrolment-dg",
        "serviceRoleArn":f"arn:aws:iam::{ACCOUNT}:role/usms-codedeploy-role",
        "deploymentConfigName":"CodeDeployDefault.ECSLinear10PercentEvery1Minutes",
        "deploymentStyle":{"deploymentType":"BLUE_GREEN","deploymentOption":"WITH_TRAFFIC_CONTROL"},
        "blueGreenDeploymentConfiguration":{"terminateBlueInstancesOnDeploymentSuccess":{"action":"TERMINATE","terminationWaitTimeInMinutes":5},
                                             "deploymentReadyOption":{"actionOnTimeout":"CONTINUE_DEPLOYMENT"}},
        "autoRollbackConfiguration":{"enabled":True,"events":["DEPLOYMENT_FAILURE","DEPLOYMENT_STOP_ON_ALARM"]},
        "ecsServices":[{"clusterName":CLUSTER,"serviceName":SERVICE}],
        "loadBalancerInfo":{"targetGroupPairInfoList":[{"targetGroups":[{"name":blue["TargetGroupName"]},{"name":green_name}],
             "prodTrafficRoute":{"listenerArns":[prod["ListenerArn"]]},"testTrafficRoute":{"listenerArns":[test["ListenerArn"]]}}]}}
    write(Path("templates/lab-12-codedeploy-deployment-group.json"),group)
    print("Blue/green configuration and live ALB scaffold recorded",flush=True)

def result_service():
    repo="usms-results"
    create_repo(repo,"IMMUTABLE")
    ref,img=host_image(repo,"r1",RESULTS_APP)
    current=task(service()["taskDefinition"])
    new=register(replacement(current,ref,family=repo,name="results-api"))
    save("assessment-results-task",new)
    save("assessment-results-repository",info(repo))
    save("assessment-results-image",img)

def retag_exercise():
    uri=info(REPO)["repositoryUri"]
    host=uri.split("/")[0]
    normal, alt=f"{uri}:r7", f"{uri}:r7-alt"
    before=image_state(REPO,"r7")
    tag,alternate=host_image(REPO,"r7-alt",base_image="public.ecr.aws/nginx/nginx:stable-alpine")
    assert tag==alt and alternate["imageDigest"]!=before["imageDigest"]
    save("base-comparison",{"r7":before,"r7-alt":alternate,
        "r7History":run(["docker","history","--format","{{.Size}}",normal])[1].splitlines(),
        "r7AltHistory":run(["docker","history","--format","{{.Size}}",alt])[1].splitlines()})
    indexed=f"{host}/{ACCOUNT}/us-east-1/{REPO}:r7"
    original=f"{uri}@{before['imageDigest']}"
    scope={"repository":REPO,"tag":"r7","original":before["imageDigest"],"alternate":alternate["imageDigest"]}
    before_task=service()["taskDefinition"]
    with tempfile.TemporaryDirectory(prefix="lab12-registry-") as directory:
        docker_login(uri,directory)
        run(["docker","--config",directory,"pull",original])
        # ECR API immutability can differ from the underlying local registry.
        aws("ecr","put-image-tag-mutability","--repository-name",REPO,"--image-tag-mutability","IMMUTABLE")
        try:
            manifest=aws("ecr","batch-get-image","--repository-name",REPO,"--image-ids","imageTag=r7-alt")["images"][0]["imageManifest"]
            response=aws("ecr","put-image","--repository-name",REPO,"--image-tag","r7","--image-manifest",manifest,optional=True)
            run(["docker","tag",alt,indexed])
            push_code,push_output=run(["docker","--config",directory,"push",indexed],required=False,log="immutable-docker-push")
            scope["immutableAPIResponse"]=response
            scope["immutableDockerExit"]=push_code
            scope["immutableDockerDigest"]=re.findall(r"digest: (sha256:[a-f0-9]{64})",push_output)
        finally:
            aws("ecr","put-image-tag-mutability","--repository-name",REPO,"--image-tag-mutability","MUTABLE")
            run(["docker","tag",original,indexed])
            run(["docker","--config",directory,"push",indexed])
        try:
            for dest in (normal,indexed):
                run(["docker","tag",alt,dest])
                run(["docker","--config",directory,"push",dest],log="mutable-retag" if dest==indexed else None)
            record=ledger(REPO,"r7")
            scope["retagged"]=record["imageDigest"]
            assert record["imageDigest"]==alternate["imageDigest"]
            scope["serviceTaskDuringRetag"]=service()["taskDefinition"]
            assert scope["serviceTaskDuringRetag"]==before_task
        finally:
            for dest in (normal,indexed):
                run(["docker","tag",original,dest])
                run(["docker","--config",directory,"push",dest])
            scope["restored"]=ledger(REPO,"r7")["imageDigest"]
            save("tag-exercises",scope)
        assert scope["restored"]==before["imageDigest"]

def main():
    assert aws("sts","get-caller-identity")["Account"]==ACCOUNT
    {"scaffold":scaffold,"results":result_service,"retag":retag_exercise}[sys.argv[1]]()

if __name__=="__main__":
    main()
