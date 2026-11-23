"""Lab 13 telemetry setup and repeatable exercise commands."""
from collections import Counter
import datetime as dt
import json
import math
import operator
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"labs/lab-11-cicd"))
from lab11 import aws

OUT=ROOT/"outputs"
GROUP="/usms/central/application"
ECS_LOG="/usms/ecs/enrolment"
FN="usms-transcript-notifier"
FN_LOG=f"/aws/lambda/{FN}"
NS="USMS/Application"
DASH="usms-overview"
LAG="usms-transcript-lag-high"
SILENCE="usms-notify-silence"
COMP="usms-transcript-pipeline-down"
DENY="usms-edge-deny-spike"
RULE="usms-transcripts-sampling"
BUCKET="usms-student-data"
ACCOUNT="000000000000"
REGION="us-east-1"
POLICY=f"arn:aws:iam::{ACCOUNT}:policy/USMSObservabilityWrite"
FACULTIES={"science","engineering","arts"}

def write(name,value):
    (ROOT/name).write_text(json.dumps(value,indent=2)+"\n")

def save(name,value):
    write(f"outputs/lab-13-{name}.json",value)

def load(name):
    return json.loads((OUT/f"lab-13-{name}.json").read_text())

def iso(seconds):
    return dt.datetime.fromtimestamp(seconds,dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def dims(**values):
    return [{"Name":k,"Value":v} for k,v in values.items()]

def metric(name,value,unit="Count",dimensions=None):
    row={"MetricName":name,"Value":value,"Unit":unit}
    if dimensions:
        row["Dimensions"]=dimensions
    return row

def publish(rows):
    aws("cloudwatch","put-metric-data","--namespace",NS,"--metric-data",json.dumps(rows))

def stats(name,dimensions=None,period=60,window=3600,unit=None,namespace=NS):
    end=time.time()
    args=["cloudwatch","get-metric-statistics","--namespace",namespace,"--metric-name",name,
          "--start-time",iso(end-window),"--end-time",iso(end+60),"--period",period,
          "--statistics","SampleCount","Average","Maximum","Minimum","Sum"]
    if dimensions:
        args.extend(["--dimensions",json.dumps(dimensions)])
    if unit:
        args.extend(["--unit",unit])
    return aws(*args,optional=True)

def groups():
    return [x for x in aws("logs","describe-log-groups")["logGroups"]
            if x["logGroupName"].startswith(("/usms/","/aws/lambda/usms-"))]

def events(group=GROUP,pattern=None):
    args=["logs","filter-log-events","--log-group-name",group]
    if pattern:
        args.extend(["--filter-pattern",pattern])
    return aws(*args,optional=True).get("events",[])

def log(group,stream,lines):
    streams=aws("logs","describe-log-streams","--log-group-name",group,"--log-stream-name-prefix",stream)["logStreams"]
    if not any(s["logStreamName"]==stream for s in streams):
        aws("logs","create-log-stream","--log-group-name",group,"--log-stream-name",stream)
    now=int(time.time()*1000)-len(lines)
    result=aws("logs","put-log-events","--log-group-name",group,"--log-stream-name",stream,"--log-events",
               json.dumps([{"message":line,"timestamp":now+i} for i,line in enumerate(lines)]))
    if result.get("rejectedLogEventsInfo"):
        raise RuntimeError(result)
    return result

def inventory():
    return {"groups":groups(),"metrics":aws("cloudwatch","list-metrics",optional=True).get("Metrics",[]),
            "alarms":aws("cloudwatch","describe-alarms",optional=True).get("MetricAlarms",[]),
            "dashboards":aws("cloudwatch","list-dashboards",optional=True).get("DashboardEntries",[])}

def probe():
    now=int(time.time())
    calls={
        "logs":("logs","describe-log-groups","--limit","1"),
        "filters":("logs","describe-metric-filters","--limit","1"),
        "insights":("logs","describe-queries","--max-results","1"),
        "metrics":("cloudwatch","list-metrics","--namespace",NS),
        "alarms":("cloudwatch","describe-alarms","--max-records","1"),
        "dashboards":("cloudwatch","list-dashboards"),
        "xray":("xray","get-sampling-rules"),
        "graph":("xray","get-service-graph","--start-time",str(now-300),"--end-time",str(now)),
        "lambda":("lambda","get-function-configuration","--function-name",FN)}
    results={}
    for name,args in calls.items():
        answer=aws(*args,optional=True)
        results[name]={"supported":"error" not in answer,"error":answer.get("error")}
    save("support",results)
    text="\n".join(f"{'SUPPORTED' if r['supported'] else 'UNSUPPORTED'} {name}"
                    +(f": {r['error']}" if r["error"] else "") for name,r in results.items())+"\n"
    (OUT/"lab-13-support-probe.txt").write_text(text)
    print(text,end="",flush=True)
    assert all(results[k]["supported"] for k in ("logs","metrics","alarms","lambda"))

def message(value):
    return "USMS_EVENT "+json.dumps(value,separators=(",",":"))

def filter_test(pattern,messages):
    return aws("logs","test-metric-filter","--filter-pattern",pattern,"--log-event-messages",*messages,optional=True)

def filter_put(name,group,pattern,metric_name,value,default=None):
    transform={"metricNamespace":NS,"metricName":metric_name,"metricValue":value}
    if default is not None:
        transform["defaultValue"]=default
    return aws("logs","put-metric-filter","--log-group-name",group,"--filter-name",name,"--filter-pattern",pattern,
               "--metric-transformations",json.dumps([transform]),optional=True)

def setup():
    probe()
    before=inventory()
    save("telemetry-inventory",before)
    lines=["USMS monitoring before Lab 13","Log groups and retention:"]
    lines.extend(f"  {g['logGroupName']} {g.get('retentionInDays','never expire')}" for g in before["groups"])
    lines.append("Alarm inventory:")
    lines.extend(f"  {x['AlarmName']} {x.get('MetricName')} {x['StateValue']}" for x in before["alarms"])
    (OUT/"lab-13-telemetry-inventory.txt").write_text("\n".join(lines)+"\n")
    existing={g["logGroupName"] for g in groups()}
    for name in (GROUP,FN_LOG,ECS_LOG):
        if name not in existing:
            aws("logs","create-log-group","--log-group-name",name)
    for group in groups():
        name=group["logGroupName"]
        aws("logs","put-retention-policy","--log-group-name",name,"--retention-in-days","14" if name.startswith("/aws/lambda") else "30")
    save("log-tagging",aws("logs","tag-log-group","--log-group-name",GROUP,"--tags","Project=USMS,Lab=13",optional=True))
    seed=[message({"event":"transcript.requested","faculty":"science"}),
          message({"event":"transcript.processed","faculty":"science","seconds":0.42}),
          message({"event":"transcript.processed","faculty":"engineering","seconds":1.91}),
          "ERROR "+message({"event":"transcript.failed","faculty":"science","reason":"render timeout"}),
          "health check: ok"]
    log(GROUP,"lab-13-seed",seed)
    samples=['USMS_NOTIFY {"bucket":"usms-student-data","readable":true}',
             "usms-transcript-notifier: 1 record(s), channel=stdout","REPORT RequestId: example Duration: 18.42 ms",
             "skipping non-transcript object: notes/ignore-me.json"]
    tests={"notifier":filter_test("USMS_NOTIFY",samples),"error":filter_test("ERROR",seed[:4]),
           "falsePositive":filter_test("ERROR",[message({"event":"transcript.processed","reason":"no ERROR here"})])}
    save("filter-test",{"cases":{"notifier":samples,"central":seed},**tests})
    sample=json.dumps({"schema":"usms.latency","seconds":1.23})
    pattern='{ ($.schema = "usms.latency") && ($.seconds >= 0) }'
    save("ex1-filter-test",filter_test(pattern,[sample,json.dumps({"seconds":2}),"unrelated"]))
    specifications=[("usms-notify-count",FN_LOG,"USMS_NOTIFY","NotifyCount","1",0),
                    ("usms-central-errors",GROUP,"ERROR","CentralErrorCount","1",0),
                    ("usms-transcript-seconds",GROUP,pattern,"TranscriptSecondsFromLogs","$.seconds",None)]
    write("templates/lab-13-metric-filters.json",[
        {"logGroupName":group,"filterName":name,"filterPattern":expression,
         "metricTransformations":[dict(metricNamespace=NS,metricName=metric_name,metricValue=value,
                                       **({"defaultValue":default} if default is not None else {}))]}
        for name,group,expression,metric_name,value,default in specifications])
    save("filter-registration",{spec[0]:filter_put(*spec) for spec in specifications})
    log(GROUP,"lab-13-seed",["ERROR "+message({"event":"transcript.failed","faculty":"engineering","reason":"filter canary"})])
    points=[metric("TranscriptsProcessed",1,dimensions=dims(Faculty="science",Stage="notify")),
            metric("TranscriptsProcessed",1),metric("TranscriptsProcessed",3,dimensions=dims(Faculty="engineering",Stage="notify")),
            metric("TranscriptLagSeconds",0.42,"Seconds",dims(Stage="notify")),metric("TranscriptLagSeconds",1.91,"Seconds",dims(Stage="notify")),
            metric("EdgeDenyCount",1,dimensions=dims(Stage="viewer-request"))]
    for point in points:
        point["Timestamp"]=iso(time.time())
    write("templates/lab-13-metric-data.json",points)
    publish(points)
    save("metric-readback",stats("TranscriptLagSeconds",dims(Stage="notify"),unit="Seconds"))
    doc={"Version":"2012-10-17","Statement":[
          {"Sid":"AppendApplicationLogs","Effect":"Allow","Action":["logs:CreateLogStream","logs:PutLogEvents","logs:DescribeLogStreams"],
           "Resource":[f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:{g}:*" for g in ("/usms/*","/aws/lambda/usms-*")]},
          {"Sid":"ApplicationMetricsOnly","Effect":"Allow","Action":"cloudwatch:PutMetricData","Resource":"*",
           "Condition":{"StringEquals":{"cloudwatch:namespace":NS}}},
          {"Sid":"RecordTraces","Effect":"Allow","Action":["xray:PutTraceSegments","xray:PutTelemetryRecords","xray:GetSamplingRules","xray:GetSamplingTargets"],"Resource":"*"}]}
    write("policies/usms-observability-write-policy.json",doc)
    if "error" in aws("iam","get-policy","--policy-arn",POLICY,optional=True):
        aws("iam","create-policy","--policy-name","USMSObservabilityWrite","--policy-document",
            "file://policies/usms-observability-write-policy.json")
    for role in ("usms-lambda-exec-role","usms-ec2-app-role"):
        aws("iam","attach-role-policy","--role-name",role,"--policy-arn",POLICY)
    print("Retention, seed metrics and telemetry policy configured. Filter responses saved.",flush=True)


def alias():
    return aws("lambda","get-alias","--function-name",FN,"--name","live")


def notification():
    return aws("s3api","get-bucket-notification-configuration","--bucket",BUCKET)


def invoke():
    args=("lambda","invoke","--function-name",alias()["AliasArn"],"--cli-binary-format","raw-in-base64-out",
          "--payload","file://templates/lab-10-s3-event.json","--log-type","Tail","outputs/lab-13-invoke-payload.json")
    result=aws(*args)
    return {"metadata":result,"payload":json.loads((OUT/"lab-13-invoke-payload.json").read_text())}


def deploy():
    import zipfile

    before=alias()
    wiring=notification()
    source=ROOT/"labs/lab-13-cloudwatch-xray/transcript-notifier-v2/notifier.py"
    bundle=OUT/"lab-13-notifier-v2.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED) as package:
        package.write(source,"notifier.py")
    aws("lambda","update-function-code","--function-name",FN,"--zip-file",f"fileb://{bundle}")
    instrumented=aws("lambda","publish-version","--function-name",FN,"--description","Lab 13 instrumented notifier")
    tracing=aws("lambda","update-function-configuration","--function-name",FN,
                "--tracing-config","Mode=Active",optional=True)
    traced=aws("lambda","publish-version","--function-name",FN,"--description","Lab 13 active tracing")
    final=aws("lambda","update-alias","--function-name",FN,"--name","live","--function-version",traced["Version"])
    pretest=final["FunctionVersion"]
    try:
        updated=invoke()
        aws("lambda","update-alias","--function-name",FN,"--name","live","--function-version","1")
        rollback={"alias":alias(),"invoke":invoke()}
    finally:
        aws("lambda","update-alias","--function-name",FN,"--name","live","--function-version",pretest)
    after=notification()
    if wiring!=after:
        raise RuntimeError("S3 notification changed")
    if updated["payload"].get("processed")!=1 or "FunctionError" in updated["metadata"]:
        raise RuntimeError(updated)
    result={"previousAlias":before,"instrumented":instrumented,"tracingUpdate":tracing,
            "traced":traced,"live":alias(),"updatedInvoke":updated,"rollback":rollback,
            "notificationUnchanged":True,"notification":after}
    save("deployment",result)
    print("Published",instrumented["Version"],"and",traced["Version"],"with restored live alias",pretest,flush=True)


def demo():
    key=f"transcripts/science/lab-13-{int(time.time())}-{secrets.token_hex(2)}.json"
    before=stats("TranscriptsProcessed")
    body=OUT/"lab-13-demo-transcript.json"
    body.write_text(json.dumps({"synthetic":True,"faculty":"science","purpose":"Lab 13 monitoring"})+"\n")
    upload=aws("s3api","put-object","--bucket",BUCKET,"--key",key,"--body",str(body),"--content-type","application/json")
    found=[]
    for _ in range(12):
        found=[row["message"] for row in events(FN_LOG) if key in row["message"]
               and ("USMS_NOTIFY" in row["message"] or "USMS_SUMMARY" in row["message"])]
        if any("USMS_NOTIFY" in line for line in found) and any("USMS_SUMMARY" in line for line in found):
            break
        time.sleep(2)
    result={"bucket":BUCKET,"key":key,"putObject":upload,"matchedLogs":found,
            "before":before,"after":stats("TranscriptsProcessed"),"science":stats("TranscriptsProcessed",dims(Faculty="science")),
            "lag":stats("TranscriptLagSeconds",dims(Stage="notify"),unit="Seconds")}
    save("demo",result)
    print("Uploaded",key,"and matched",len(found),"Lambda log entries",flush=True)


FILTERS=("usms-notify-count","usms-central-errors","usms-transcript-seconds")


def trace():
    t=time.time()
    trace_id=f"1-{int(t):08x}-{secrets.token_hex(12)}"
    root_id=secrets.token_hex(8)
    call_id=secrets.token_hex(8)
    parent={"name":FN,"id":root_id,"trace_id":trace_id,"start_time":t-1,
            "end_time":t,"annotations":{"faculty":"science","stage":"notify"},
            "metadata":{"default":{"synthetic":True}}}
    children=[
        {"name":"s3-head-object","id":secrets.token_hex(8),"namespace":"aws","start_time":t-.95,"end_time":t-.8,
         "aws":{"operation":"HeadObject","region":REGION}},
        {"name":"usms-transcript-renderer","id":call_id,"namespace":"remote","start_time":t-.7,"end_time":t-.3},
        {"name":"cloudwatch-put-metric-data","id":secrets.token_hex(8),"namespace":"aws","start_time":t-.25,"end_time":t-.1,
         "aws":{"operation":"PutMetricData","region":REGION}},
    ]
    downstream={"name":"usms-transcript-renderer","id":secrets.token_hex(8),"trace_id":trace_id,
                "parent_id":root_id,"start_time":t-.69,"end_time":t-.32}
    write("templates/lab-13-segment-parent.json",parent)
    write("templates/lab-13-segment-subsegments.json",{**parent,"subsegments":children})
    write("templates/lab-13-segment-downstream.json",downstream)
    spec={"RuleName":RULE,"Priority":1000,"FixedRate":.1,"ReservoirSize":2,"ServiceName":FN,
          "ServiceType":"*","Host":"*","HTTPMethod":"*","URLPath":"*","ResourceARN":"*","Version":1}
    write("templates/lab-13-sampling-rule.json",spec)
    sent=aws("xray","put-trace-segments","--trace-segment-documents",
             json.dumps({**parent,"subsegments":children}),json.dumps(downstream),optional=True)
    window=["--start-time",str(int(t)-120),"--end-time",str(int(t)+60)]
    result={"traceId":trace_id,"submit":sent,
            "lookup":aws("xray","batch-get-traces","--trace-ids",trace_id,optional=True),
            "annotation":aws("xray","get-trace-summaries",*window,"--filter-expression",'annotation.faculty = "science"',optional=True),
            "graph":aws("xray","get-service-graph",*window,optional=True),
            "samplingCreate":aws("xray","create-sampling-rule","--cli-input-json",json.dumps({"SamplingRule":spec}),optional=True),
            "samplingRead":aws("xray","get-sampling-rules",optional=True)}
    save("trace",result)
    save("trace-summaries",result["annotation"])
    save("service-graph",result["graph"])
    ledger_path=OUT/"lab-13-trace-ids.txt"
    ledger_path.touch(exist_ok=True)
    if "error" not in sent and not sent.get("UnprocessedTraceSegments"):
        with ledger_path.open("a") as ledger:
            ledger.write(f"{trace_id} {iso(t)}\n")
    print("Trace submission:",sent,flush=True)


def read_since(label):
    return sum(row.get("Sum",0) for row in label.get("Datapoints",[]))


def matches(line):
    try:
        obj=json.loads(line)
    except ValueError:
        return False
    return (isinstance(obj,dict) and obj.get("schema")=="usms.latency"
            and type(obj.get("seconds")) in (float,int) and obj["seconds"]>=0)


def emit(faculty,seconds):
    if faculty not in FACULTIES or not math.isfinite(seconds) or seconds<0:
        raise ValueError("Use science, engineering or arts and a nonnegative finite latency")
    data={"event":"transcript.processed","faculty":faculty,"seconds":seconds,"origin":"lab13-emitter"}
    latency=json.dumps({"schema":"usms.latency","faculty":faculty,"seconds":seconds})
    log(GROUP,"lab-13-emitter",[message(data),latency])
    points=[metric("TranscriptsProcessed",1),metric("TranscriptsProcessed",1,dimensions=dims(Faculty=faculty)),
            metric("TranscriptLagSeconds",seconds,"Seconds",dims(Stage="notify"))]
    if not load("support")["filters"]["supported"]:
        points.extend([metric("NotifyCount",1),metric("CentralErrorCount",0),
                       metric("TranscriptSecondsFromLogs",seconds,"Seconds")])
    publish(points)
    if load("support")["xray"]["supported"]:
        trace()
    print(f"Emitted synthetic {faculty} telemetry at {seconds:.2f}s")


def baseline():
    for faculty,elapsed in (("science",.34),("arts",.68),("engineering",1.13),("science",1.74),("arts",2.43)):
        emit(faculty,elapsed)
    data=stats("TranscriptLagSeconds",dims(Stage="notify"),unit="Seconds")
    save("latency-baseline",data)
    save("metrics",aws("cloudwatch","list-metrics","--namespace",NS))
    print("Baseline readback:",data)


def alarm_docs():
    common={"Namespace":NS,"ActionsEnabled":True,"AlarmActions":[],"OKActions":[],"InsufficientDataActions":[]}
    return {
        LAG:{**common,"AlarmName":LAG,"AlarmDescription":"Transcript lag exceeds 2 seconds for 2 of 3 minutes",
             "MetricName":"TranscriptLagSeconds","Dimensions":dims(Stage="notify"),"Unit":"Seconds","Statistic":"Maximum",
             "Period":60,"EvaluationPeriods":3,"DatapointsToAlarm":2,"Threshold":2,
             "ComparisonOperator":"GreaterThanThreshold","TreatMissingData":"notBreaching"},
        SILENCE:{**common,"AlarmName":SILENCE,"AlarmDescription":"No notification volume for 15 minutes",
                 "MetricName":"NotifyCount","Statistic":"Sum","Period":300,"EvaluationPeriods":3,
                 "DatapointsToAlarm":3,"Threshold":1,"ComparisonOperator":"LessThanThreshold","TreatMissingData":"breaching"},
        DENY:{**common,"AlarmName":DENY,"AlarmDescription":"Edge sees more than 20 denials in two consecutive 5-minute windows",
              "MetricName":"EdgeDenyCount","Dimensions":dims(Stage="viewer-request"),"Statistic":"Sum","Period":300,
              "EvaluationPeriods":2,"DatapointsToAlarm":2,"Threshold":20,"ComparisonOperator":"GreaterThanThreshold",
              "TreatMissingData":"notBreaching"},
        COMP:{"AlarmName":COMP,"AlarmDescription":"Transcript lag or notification silence",
              "AlarmRule":f'ALARM("{LAG}") OR ALARM("{SILENCE}")',"AlarmActions":[]},
    }


def apply_alarm(name,doc):
    operation="put-composite-alarm" if "AlarmRule" in doc else "put-metric-alarm"
    return aws("cloudwatch",operation,"--cli-input-json",json.dumps(doc),optional=True)


def alarm_read():
    data=aws("cloudwatch","describe-alarms","--alarm-types","MetricAlarm","CompositeAlarm")
    # Floci's JSON serializer omits TreatMissingData and DatapointsToAlarm.
    xml=subprocess.check_output(["curl","--silent","--show-error","--fail","--max-time","10",
        "--aws-sigv4",f"aws:amz:{REGION}:monitoring","--user","test:test","--data",
        "Action=DescribeAlarms&Version=2010-08-01","http://localhost:4566/"],text=True)
    root=ET.fromstring(xml)
    details={node.findtext("{*}AlarmName"):node for node in root.findall(".//{*}MetricAlarms/{*}member")}
    for alarm in data.get("MetricAlarms",[]):
        node=details.get(alarm["AlarmName"])
        if node is not None:
            alarm["TreatMissingData"]=node.findtext("{*}TreatMissingData")
            if node.findtext("{*}Unit"):
                alarm["Unit"]=node.findtext("{*}Unit")
            value=node.findtext("{*}DatapointsToAlarm")
            if value is not None:
                alarm["DatapointsToAlarm"]=int(value)
    return data


def alarms():
    docs=alarm_docs()
    write("templates/lab-13-alarms.json",docs)
    save("alarm-apply",{name:apply_alarm(name,doc) for name,doc in docs.items()})
    result={}
    for value in ("ALARM","OK"):
        result[value]=aws("cloudwatch","set-alarm-state","--alarm-name",LAG,"--state-value",value,
                          "--state-reason",f"Lab 13 forced history exercise: {value}",optional=True)
        result[f"read{value}"]=aws("cloudwatch","describe-alarms","--alarm-names",LAG,optional=True)
    save("alarm-history",aws("cloudwatch","describe-alarm-history","--alarm-name",LAG,optional=True))
    save("alarm-transition",result)
    final=alarm_read()
    if "error" in final:
        final=aws("cloudwatch","describe-alarms")
    save("alarms",final)
    print("Alarm registration and forced ALARM/OK API results saved",flush=True)


def dashboard_body(account,region):
    def widget(kind,x,y,w,h,**props):
        return {"type":kind,"x":x,"y":y,"width":w,"height":h,"properties":props}
    return {"widgets":[
        widget("text",0,0,24,2,markdown="# USMS transcript monitoring\nTranscript delivery, delay and errors."),
        widget("metric",0,2,12,6,title="Transcripts processed by faculty",region=region,period=300,stat="Sum",
               view="timeSeries",metrics=[[NS,"TranscriptsProcessed","Faculty",f] for f in sorted(FACULTIES)]),
        widget("metric",12,2,12,6,title="Notification latency (seconds)",region=region,period=60,view="timeSeries",
               metrics=[[NS,"TranscriptLagSeconds","Stage","notify",{"stat":stat}] for stat in ("Maximum","Average")],
               annotations={"horizontal":[{"value":2,"label":"2s alarm threshold"}]}),
        widget("metric",0,8,8,4,title="Notification and error totals",region=region,period=300,stat="Sum",
               view="singleValue",metrics=[[NS,"NotifyCount"],[NS,"CentralErrorCount"]]),
        widget("alarm",8,8,16,4,title="Pipeline alarms",alarms=[
            f"arn:aws:cloudwatch:{region}:{account}:alarm:{name}" for name in (COMP,LAG,SILENCE)]),
        widget("metric",0,12,24,5,title="Central errors over the last 3 hours",region=region,start="-PT3H",
               period=300,stat="Sum",view="timeSeries",metrics=[[NS,"CentralErrorCount"]]),
    ]}


def dashboard():
    write("templates/lab-13-dashboard.json",dashboard_body("${ACCOUNT_ID}","${AWS_REGION_COURSE}"))
    data=dashboard_body(os.environ.get("ACCOUNT_ID",ACCOUNT),os.environ.get("AWS_REGION_COURSE",REGION))
    save("dashboard-body",data)
    result={"put":aws("cloudwatch","put-dashboard","--dashboard-name",DASH,"--dashboard-body",json.dumps(data),optional=True),
            "get":aws("cloudwatch","get-dashboard","--dashboard-name",DASH,optional=True)}
    save("dashboard",result)
    print(json.dumps(result))


def filter_windows():
    upload=int(load("demo")["key"].split("/")[-1].split("-")[2])
    def read(start,end):
        return aws("cloudwatch","get-metric-statistics","--namespace",NS,"--metric-name","NotifyCount",
                   "--start-time",iso(start),"--end-time",iso(end),"--period","300",
                   "--statistics","Sum","SampleCount")
    before=read(upload-1200,upload-300)
    during=read(upload-120,time.time()+60)
    result={"preUpload":before,"uploadAndEmitter":during,
            "filterRegistration":load("filter-registration")[FILTERS[0]]}
    save("filter-windows",result)
    print(json.dumps(result,indent=2))


def insight_query():
    query='fields @timestamp, @message | filter @message like /USMS_EVENT/ | parse @message /"faculty"\\s*:\\s*"(?<faculty>[^"]+)"/ | stats count() as events by faculty | sort events desc'
    write("templates/lab-13-insights-query.json",{"logGroupName":GROUP,"queryString":query})
    now=int(time.time())
    native=aws("logs","start-query","--log-group-name",GROUP,"--query-string",query,
               "--start-time",str(now-3600),"--end-time",str(now+60),optional=True)
    if native.get("queryId"):
        for _ in range(8):
            response=aws("logs","get-query-results","--query-id",native["queryId"],optional=True)
            if response.get("status") not in ("Scheduled","Running"):
                native=response
                break
            time.sleep(2)
    counts=Counter()
    for row in events(GROUP,"USMS_EVENT"):
        prefix,sep,body=row["message"].partition("USMS_EVENT ")
        if not sep:
            continue
        try:
            data=json.loads(body)
        except ValueError:
            continue
        if isinstance(data.get("faculty"),str):
            counts[data["faculty"]]+=1
    save("insights",{"native":native,"filterLogEventsCounts":dict(counts)})
    print(dict(counts))


def report_thresholds():
    current=alarm_read()
    report=[]
    comparators={"GreaterThanThreshold":operator.gt,"GreaterThanOrEqualToThreshold":operator.ge,
                 "LessThanThreshold":operator.lt,"LessThanOrEqualToThreshold":operator.le}
    for row in current.get("MetricAlarms",[]):
        if not row["AlarmName"].startswith("usms-"):
            continue
        points=stats(row["MetricName"],row.get("Dimensions"),row["Period"],window=86400,
                     unit=row.get("Unit"),namespace=row["Namespace"]).get("Datapoints",[])
        count=sum(p.get("SampleCount",0) for p in points)
        statistic=row.get("Statistic")
        observed=[p[statistic] for p in points if statistic in p]
        compare=comparators.get(row["ComparisonOperator"])
        report.append({k:row.get(k) for k in ("AlarmName","Namespace","MetricName","Statistic","Period","EvaluationPeriods",
                                              "DatapointsToAlarm","Threshold","ComparisonOperator","TreatMissingData")}
                      | {"minimum":min((p["Minimum"] for p in points),default=None),
                         "maximum":max((p["Maximum"] for p in points),default=None),
                         "average":sum(p["Sum"] for p in points)/count if count else None,
                         "observedPeriodMinimum":min(observed,default=None),
                         "observedPeriodMaximum":max(observed,default=None),
                         "observedPeriods":len(observed),"samples":count,
                         "thresholdEverBreached":any(compare(v,row["Threshold"]) for v in observed) if observed and compare else None,
                         "thresholdInsideObservedRange":min(observed)<=row["Threshold"]<=max(observed) if observed else None})
    report.extend({"AlarmName":row["AlarmName"],"AlarmRule":row["AlarmRule"],"kind":"composite"} for row in
                  current.get("CompositeAlarms",[]) if row["AlarmName"].startswith("usms-"))
    print(json.dumps(sorted(report,key=lambda r:r["AlarmName"]),indent=2))


def write_env():
    dep=load("deployment")
    support=load("support")
    ledger=OUT/"lab-13-trace-ids.txt"
    trace_id=ledger.read_text().splitlines()[-1].split()[0] if ledger.is_file() and ledger.stat().st_size else "none"
    values={
        "LOG_GROUP_CENTRAL":GROUP,"LOG_GROUP_ECS":ECS_LOG,"LOG_STREAM_CENTRAL":"lab-13-emitter",
        "LOG_RETENTION_APP":30,"LOG_RETENTION_FN":14,"METRIC_NAMESPACE":NS,
        "METRIC_FILTER_NOTIFY":FILTERS[0],"METRIC_FILTER_ERRORS":FILTERS[1],
        "METRIC_NOTIFY_COUNT":"NotifyCount","METRIC_ERROR_COUNT":"CentralErrorCount","METRIC_PROCESSED":"TranscriptsProcessed",
        "METRIC_LAG":"TranscriptLagSeconds","METRIC_EDGE_DENY":"EdgeDenyCount","POLICY_OBSERVABILITY":"USMSObservabilityWrite",
        "POLICY_OBSERVABILITY_ARN":POLICY,"NOTIFIER_VERSION_INSTRUMENTED":dep["instrumented"]["Version"],
        "NOTIFIER_VERSION_TRACED":dep["traced"]["Version"],"NOTIFIER_ALIAS_VERSION":alias()["FunctionVersion"],
        "NOTIFIER_TRACING_MODE":dep["traced"].get("TracingConfig",{}).get("Mode","unsupported"),
        "ALARM_LAG_HIGH":LAG,"ALARM_NOTIFY_SILENCE":SILENCE,"ALARM_COMPOSITE":COMP,"DASHBOARD":DASH,
        "XRAY_SAMPLING_RULE":RULE,"XRAY_SUPPORTED":"yes" if support["xray"]["supported"] else "no",
        "XRAY_LAST_TRACE_ID":trace_id,"INSIGHTS_SUPPORTED":"yes" if support["insights"]["supported"] else "no",
        "TELEMETRY_EMITTER":"scripts/utilities/usms-emit-telemetry.sh",
    }
    assert len(values)==28
    (ROOT/"configs/lab-13.env").write_text("# Lab 13 resource names and local capability flags\n"
        +"".join(f"export USMS_{name}={value}\n" for name,value in values.items()))


def readiness():
    docs=alarm_docs()
    draft=[{"alarm":name,"meaning":docs[name]["AlarmDescription"],"urgency":urgency,
            "actionArn":f"arn:aws:sns:${{AWS_REGION_COURSE}}:${{ACCOUNT_ID}}:usms-{urgency}"}
           for name,urgency in ((LAG,"ticket"),(SILENCE,"page"),(COMP,"page"))]
    valid=all(re.fullmatch(r"arn:aws:sns:\${AWS_REGION_COURSE}:\${ACCOUNT_ID}:usms-(ticket|page)",a["actionArn"]) for a in draft)
    save("alarm-actions-draft",draft)
    current={a["AlarmName"]:a for a in alarm_read().get("MetricAlarms",[])}
    lines=[f"{k}: {current[k]['TreatMissingData']}, actions={current[k]['AlarmActions']}" for k in (LAG,SILENCE)]
    deployed=set(current) | {a["AlarmName"] for a in alarm_read().get("CompositeAlarms",[])}
    missing=sorted(action["alarm"] for action in draft if action["alarm"] not in deployed)
    lines.extend([f"{COMP}: {docs[COMP]['AlarmRule']}",
                  f"Draft targets missing in Floci: {', '.join(missing) if missing else 'none'}",
                  f"Namespace {NS}: NotifyCount, CentralErrorCount, TranscriptsProcessed, TranscriptLagSeconds, EdgeDenyCount",
                  f"Alias live -> {alias()['FunctionVersion']}; tracing {load('deployment')['traced']['TracingConfig']['Mode']}",
                  f"X-Ray supported: {load('support')['xray']['supported']}; Insights supported: {load('support')['insights']['supported']}",
                  f"SNS placeholders valid: {valid}; draft unapplied.",
                  f"Observed maximum latency: {max(x['Maximum'] for x in load('latency-baseline')['Datapoints']):.3f}s"])
    (OUT/"lab-13-alerting-readiness.txt").write_text("\n".join(lines)+"\n")
    print("\n".join(lines))


def snapshot():
    alarms=alarm_read()
    rows=[{key:row.get(key) for key in ("AlarmName","MetricName","Period","Threshold","Dimensions","TreatMissingData","AlarmActions")}
          for row in alarms.get("MetricAlarms",[]) if row["AlarmName"] in alarm_docs()]
    stream=aws("logs","describe-log-streams","--log-group-name",GROUP,"--log-stream-name-prefix","lab-13")
    result={"groups":sorted((g["logGroupName"],g.get("retentionInDays")) for g in groups()),
            "streams":sorted(s["logStreamName"] for s in stream["logStreams"]),
            "metrics":sorted(aws("cloudwatch","list-metrics","--namespace",NS).get("Metrics",[]),
                             key=lambda x:json.dumps(x,sort_keys=True)),
            "alarmDefinitions":sorted(rows,key=lambda a:a["AlarmName"]),
            "aliasVersion":alias()["FunctionVersion"],"notification":notification(),
            "rolePolicies":{role:sorted(a["PolicyName"] for a in aws("iam","list-attached-role-policies","--role-name",role)["AttachedPolicies"])
                            for role in ("usms-lambda-exec-role","usms-ec2-app-role")}}
    print(json.dumps(result,indent=2,sort_keys=True))


def verify():
    app={g["logGroupName"]:g.get("retentionInDays") for g in groups()}
    metrics=aws("cloudwatch","list-metrics","--namespace",NS)["Metrics"]
    found={m["MetricName"] for m in metrics}
    current=alarm_read()
    alarms={r["AlarmName"]:r for r in current["MetricAlarms"]}
    support=load("support")
    dep=load("deployment")
    live=alias()
    policies={role:aws("iam","list-attached-role-policies","--role-name",role)["AttachedPolicies"]
              for role in ("usms-lambda-exec-role","usms-ec2-app-role")}
    policy_doc=json.loads((ROOT/"policies/usms-observability-write-policy.json").read_text())
    body=json.loads((ROOT/"templates/lab-13-dashboard.json").read_text())
    occupied=set()
    layout_ok=True
    for w in body["widgets"]:
        cells={(x,y) for x in range(w["x"],w["x"]+w["width"]) for y in range(w["y"],w["y"]+w["height"])}
        layout_ok &= not bool(cells & occupied) and all(0<=x<24 for x,_ in cells)
        occupied.update(cells)
    sample=json.loads((ROOT/"templates/lab-13-sampling-rule.json").read_text())
    seg,sub,down=[json.loads((ROOT/f"templates/lab-13-segment-{kind}.json").read_text())
                  for kind in ("parent","subsegments","downstream")]
    env=(ROOT/"configs/lab-13.env").read_text().splitlines()
    exported=[x.split("=",1)[1] for x in env if x.startswith("export ")]
    demo=load("demo")
    readiness_doc=load("alarm-actions-draft")
    filters=json.loads((ROOT/"templates/lab-13-metric-filters.json").read_text())
    logs=events(GROUP)
    transition=load("alarm-transition")
    storage_dir=subprocess.run(["docker","inspect","floci","--format","{{.State.Running}} {{json .Mounts}}"],
                               capture_output=True,text=True,check=True).stdout
    checks=[
        ("Floci running with persistent mount",storage_dir.startswith("true ") and "floci-data" in storage_dir),
        ("Central retention 30 days",app.get(GROUP)==30),
        ("ECS retention 30 days",app.get(ECS_LOG)==30),
        ("Notifier retention 14 days",app.get(FN_LOG)==14),
        ("All USMS log group retention configured",all(v==(14 if k.startswith("/aws/lambda/") else 30) for k,v in app.items())),
        ("Central seed stream has events",any(x["logStreamName"]=="lab-13-seed" for x in logs)),
        ("Central emitter stream has events",any(x["logStreamName"]=="lab-13-emitter" for x in logs)),
        ("Policy exists","Policy" in aws("iam","get-policy","--policy-arn",POLICY,optional=True)),
        ("Policy attached to Lambda",any(p["PolicyArn"]==POLICY for p in policies["usms-lambda-exec-role"])),
        ("Policy attached to EC2",any(p["PolicyArn"]==POLICY for p in policies["usms-ec2-app-role"])),
        ("Metric policy constrained to USMS namespace",policy_doc["Statement"][1]["Condition"]["StringEquals"]["cloudwatch:namespace"]==NS),
        ("Logging policy names stream ARNs",all(r.endswith(":*") for r in policy_doc["Statement"][0]["Resource"])),
        ("Undimensioned transcripts series",any(m["MetricName"]=="TranscriptsProcessed" and not m["Dimensions"] for m in metrics)),
        ("Dimensioned transcripts series",any(m["MetricName"]=="TranscriptsProcessed" and m["Dimensions"] for m in metrics)),
        *[(f"{m} present",m in found) for m in ("NotifyCount","CentralErrorCount","TranscriptLagSeconds","EdgeDenyCount","TranscriptSecondsFromLogs")],
        ("Notifier alias points to traced version",live["FunctionVersion"]==dep["traced"]["Version"] and int(live["FunctionVersion"])>1),
        ("Published configuration Active",dep["traced"]["TracingConfig"]["Mode"]=="Active"),
        ("Rollback executed version 1",dep["rollback"]["invoke"]["metadata"].get("ExecutedVersion")=="1"),
        ("Updated version executed",dep["updatedInvoke"]["metadata"].get("ExecutedVersion")==live["FunctionVersion"]),
        ("S3 notification unchanged",notification()==dep["notification"]),
        ("S3 delivered exact key and summary",len(demo["matchedLogs"])>=2 and all(demo["key"] in line for line in demo["matchedLogs"])),
        ("S3 upload incremented total",read_since(demo["after"])>read_since(demo["before"])),
        ("Lag alarm uses seconds",alarms[LAG]["Unit"]=="Seconds"),
        ("Lag alarm period and consecutive window",alarms[LAG]["Period"]==60 and alarms[LAG]["EvaluationPeriods"]==3 and alarms[LAG]["DatapointsToAlarm"]==2),
        ("Lag alarm treats gaps as notBreaching",alarms[LAG]["TreatMissingData"]=="notBreaching"),
        ("Silence alarm counts a 15-minute window",alarms[SILENCE]["Period"]==300 and alarms[SILENCE]["DatapointsToAlarm"]==3),
        ("Silence alarm treats gaps as breaching",alarms[SILENCE]["TreatMissingData"]=="breaching"),
        ("Edge alarm uses 2 of 2 five-minute sums above 20",alarms[DENY]["Period"]==300 and alarms[DENY]["DatapointsToAlarm"]==2 and alarms[DENY]["Threshold"]==20 and alarms[DENY]["Statistic"]=="Sum"),
        ("Edge alarm matches exact Stage",alarms[DENY]["Dimensions"]==dims(Stage="viewer-request")),
        ("Lag transition observed ALARM",transition["readALARM"]["MetricAlarms"][0]["StateValue"]=="ALARM"),
        ("Lag alarm restored OK",alarms[LAG]["StateValue"]=="OK"),
        ("Action draft unapplied to metric alarms",all(not alarms[k]["AlarmActions"] for k in (LAG,SILENCE,DENY))),
        ("Action draft includes three target alarms",{a["alarm"] for a in readiness_doc}=={LAG,SILENCE,COMP}),
        ("Composite rule template references both core alarms",alarm_docs()[COMP]["AlarmRule"]==f'ALARM("{LAG}") OR ALARM("{SILENCE}")'),
        ("Dashboard template has six widgets",len(body["widgets"])==6),
        ("Dashboard fits grid without overlap",layout_ok),
        ("Dashboard retains runtime account and region placeholders","${ACCOUNT_ID}" in json.dumps(body) and "${AWS_REGION_COURSE}" in json.dumps(body)),
        ("Sampling template has bounded rate and reservoir",sample["Priority"]==1000 and sample["FixedRate"]==.1 and sample["ReservoirSize"]==2),
        ("Trace documents share ID and valid downstream parent",seg["trace_id"]==sub["trace_id"]==down["trace_id"] and down["parent_id"]==seg["id"]),
        ("Three subsegment intervals are inside parent",len(sub["subsegments"])==3 and all(sub["start_time"]<=s["start_time"]<s["end_time"]<=sub["end_time"] for s in sub["subsegments"])),
        ("Filter definitions select correct log groups",{f["filterName"]:f["logGroupName"] for f in filters}=={FILTERS[0]:FN_LOG,FILTERS[1]:GROUP,FILTERS[2]:GROUP}),
        ("JSON extraction positive and negative cases",matches('{"schema":"usms.latency","seconds":1.2}') and not matches('{"seconds":1.2}') and not matches('{"schema":"usms.latency","seconds":true}') and not matches('USMS_EVENT {"schema":"usms.latency","seconds":1.2}')),
        ("Logs Insights fallback groups by faculty",set(load("insights")["filterLogEventsCounts"])>=FACULTIES),
        ("Five or more latency observations recorded",sum(r["SampleCount"] for r in load("latency-baseline")["Datapoints"])>=5),
        ("Lab environment has 28 populated exports",len(exported)==28 and all(x and x!="None" for x in exported)),
        ("End-of-course cleanup syntax passes",subprocess.run(["bash","-n","scripts/cleanup/lab-13-cleanup.sh"]).returncode==0)
    ]
    skipped={**{k:support[k]["error"] for k in ("filters","insights","xray") if not support[k]["supported"]},
             **{k:error for k,error in (
                ("dashboard",load("dashboard")["put"].get("error")),
                ("composite alarm",load("alarm-apply")[COMP].get("error")),
                ("alarm history",load("alarm-history").get("error"))) if error}}
    for label,passed in checks:
        print(f"{'PASS' if passed else 'FAIL'} {label}")
    for label,error in skipped.items():
        print(f"SKIP {label}: {error}")
    failures=sum(not passed for _,passed in checks)
    print(f"PASS={len(checks)-failures} FAIL={failures} SKIP={len(skipped)}")
    return failures


def assessment():
    correct=alarm_docs()[SILENCE]
    file=OUT/"lab-13-assessment-d.txt"
    command=[sys.executable,str(Path(__file__).resolve()),"verify"]
    def run(title,expected):
        result=subprocess.run(command,text=True,capture_output=True)
        with file.open("a") as handle:
            handle.write(f"=== {title} ===\n{result.stdout}{result.stderr}")
        if result.returncode!=expected:
            raise RuntimeError(f"{title} verifier exited {result.returncode}; expected {expected}")
        failures=[line for line in result.stdout.splitlines() if line.startswith("FAIL ")]
        if expected and failures!=["FAIL Silence alarm treats gaps as breaching"]:
            raise RuntimeError(failures)
    file.write_text("")
    run("Baseline",0)
    try:
        changed=apply_alarm(SILENCE,{**correct,"TreatMissingData":"missing"})
        if "error" in changed:
            raise RuntimeError(changed)
        run("Injected missing-data regression",1)
    finally:
        restored=apply_alarm(SILENCE,correct)
        if "error" in restored:
            raise RuntimeError(restored)
    run("Restored",0)
    with file.open("a") as handle:
        handle.write("The silence alarm TreatMissingData check caught the switch from breaching to missing.\n")
        handle.write("It keeps a stalled notifier with no emitted metrics from remaining in INSUFFICIENT_DATA.\n")


COMMANDS={
    "setup":setup,"probe":probe,"deploy":deploy,"demo":demo,"trace":trace,"baseline":baseline,"alarms":alarms,
    "dashboard":dashboard,"filter-windows":filter_windows,"insights":insight_query,"thresholds":report_thresholds,"env":write_env,
    "readiness":readiness,"snapshot":snapshot,"verify":verify,"assessment":assessment,
}


def main():
    os.chdir(ROOT)
    action,*args=sys.argv[1:]
    if action=="emit":
        faculty,seconds=args
        emit(faculty,float(seconds))
    elif action=="dashboard-json":
        print(json.dumps(dashboard_body(os.environ["ACCOUNT_ID"],os.environ["AWS_REGION_COURSE"]),indent=2))
    else:
        return COMMANDS[action]()
    return 0


if __name__=="__main__":
    sys.exit(main() or 0)
