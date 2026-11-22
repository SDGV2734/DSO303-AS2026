"""Write the Lab 11 declarations using the course account and region."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACCOUNT = "000000000000"
REGION = "us-east-1"
BUCKET = "usms-pipeline-artifacts"
PIPELINE = "usms-enrolment-pipeline"
BUILD = "usms-enrolment-build"
RESULTS = "usms-results-build"
RULE = "usms-enrolment-source-created"
BUILD_IMAGE = "aws/codebuild/standard:7.0"
SOURCE = "source/usms-enrolment-src.zip"
BUCKET_ARN = f"arn:aws:s3:::{BUCKET}"
PIPELINE_ARN = f"arn:aws:codepipeline:{REGION}:{ACCOUNT}:{PIPELINE}"
PROJECT_ARNS = [f"arn:aws:codebuild:{REGION}:{ACCOUNT}:project/{name}" for name in (BUILD, RESULTS)]

def role_arn(name):
    return f"arn:aws:iam::{ACCOUNT}:role/{name}"

def write(path, document):
    (ROOT / path).write_text(json.dumps(document, indent=2) + "\n")

def policy(path, *statements):
    write(f"policies/{path}.json", {"Version":"2012-10-17", "Statement":list(statements)})

def allow(actions, resource, **extra):
    return {"Effect":"Allow", "Action":actions, "Resource":resource, **extra}

def trust(name, principal, source=None):
    conditions = {"StringEquals":{"aws:SourceAccount":ACCOUNT}}
    if source:
        conditions["ArnEquals"] = {"aws:SourceArn":source}
    policy("trust-"+name, {"Effect":"Allow", "Principal":{"Service":principal},
                           "Action":"sts:AssumeRole", "Condition":conditions})

def project(name, service):
    return {
        "name":name, "description":f"Build the USMS {service} service",
        "source":{"type":"S3", "location":f"{BUCKET}/source/usms-{service}-src.zip", "buildspec":"buildspec.yml"},
        "artifacts":{"type":"S3","location":BUCKET,"path":"build","name":f"{name}.zip",
                     "packaging":"ZIP","namespaceType":"NONE"},
        "environment":{"type":"LINUX_CONTAINER","image":BUILD_IMAGE,"computeType":"BUILD_GENERAL1_SMALL",
                       "privilegedMode":False},
        "serviceRole":role_arn("usms-codebuild-role"),
        "timeoutInMinutes":15,"queuedTimeoutInMinutes":30,
        "logsConfig":{"cloudWatchLogs":{"status":"ENABLED","groupName":f"/aws/codebuild/{name}"}},
        "tags":[{"key":k,"value":v} for k,v in (("Project","USMS"),("Tier","pipeline"),("Lab","11"))],
    }

def declarations():
    trust("codebuild","codebuild.amazonaws.com",PROJECT_ARNS)
    trust("codepipeline","codepipeline.amazonaws.com",PIPELINE_ARN)
    trust("lab-11-eventbridge","events.amazonaws.com",f"arn:aws:events:{REGION}:{ACCOUNT}:rule/{RULE}")
    groups = [f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:/aws/codebuild/{name}{suffix}"
              for name in (BUILD,RESULTS) for suffix in ("",":*")]
    policy("usms-codebuild-policy",
           allow(["logs:CreateLogGroup","logs:CreateLogStream","logs:PutLogEvents"], groups),
           allow(["s3:GetBucketAcl","s3:GetBucketLocation"], BUCKET_ARN),
           allow(["s3:GetObject","s3:GetObjectVersion","s3:PutObject"], BUCKET_ARN+"/*"),
           {"Effect":"Deny","Action":"s3:*","Resource":["arn:aws:s3:::usms-student-data","arn:aws:s3:::usms-student-data/*"]})
    policy("usms-codepipeline-policy",
           allow(["s3:GetBucketVersioning","s3:GetBucketLocation"], BUCKET_ARN),
           allow(["s3:GetObject","s3:GetObjectVersion","s3:PutObject"], BUCKET_ARN+"/*"),
           allow(["codebuild:StartBuild","codebuild:BatchGetBuilds","codebuild:StopBuild"],PROJECT_ARNS[0]),
           allow("iam:PassRole",role_arn("usms-codebuild-role"),
                 Condition={"StringEquals":{"iam:PassedToService":"codebuild.amazonaws.com"}}))
    policy("lab-11-eventbridge-policy",allow("codepipeline:StartPipelineExecution",PIPELINE_ARN))
    write("templates/lab-11-codebuild-project.json",project(BUILD,"enrolment"))
    write("templates/lab-11-results-project.json",project(RESULTS,"results"))
    stages=[]
    for category, name, provider, settings, inputs, outputs in (
        ("Source","FetchSource","S3",{"S3Bucket":BUCKET,"S3ObjectKey":SOURCE,"PollForSourceChanges":"false"},[],["SourceOutput"]),
        ("Build","BuildArtifact","CodeBuild",{"ProjectName":BUILD},["SourceOutput"],["BuildOutput"]),
    ):
        stages.append({"name":category,"actions":[{"name":name,"actionTypeId":{"category":category,"owner":"AWS","provider":provider,"version":"1"},
                       "runOrder":1,"configuration":settings,"inputArtifacts":[{"name":x} for x in inputs],
                       "outputArtifacts":[{"name":x} for x in outputs]}]})
    write("templates/lab-11-pipeline.json",{"pipeline":{"name":PIPELINE,"roleArn":role_arn("usms-codepipeline-role"),
                                      "artifactStore":{"type":"S3","location":BUCKET},"stages":stages}})
    pattern = {"source":["aws.s3"],"detail-type":["Object Created"],"detail":{"bucket":{"name":[BUCKET]},"object":{"key":[SOURCE]}}}
    write("templates/lab-11-eventbridge-rule.json",{"Name":RULE,"State":"ENABLED","EventPattern":json.dumps(pattern)})
    write("templates/lab-11-eventbridge-target.json",{"Rule":RULE,"Targets":[{"Id":"EnrolmentPipeline","Arn":PIPELINE_ARN,
       "RoleArn":role_arn("usms-pipeline-event-role"),"InputTransformer":{
         "InputPathsMap":{"version":"$.detail.object.version-id"},
         "InputTemplate":'{"sourceRevisions":[{"actionName":"FetchSource","revisionType":"S3_OBJECT_VERSION_ID","revisionValue":<version>}]}'}}]})

if __name__ == "__main__":
    declarations()
