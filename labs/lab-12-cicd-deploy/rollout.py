"""Refresh the local ECS tasks and read the actual container release."""
import json
from lab12 import CLUSTER, CONTAINER, SERVICE, aws, run, running_tasks, save, service, wait_for

def scale(count):
    return aws("ecs","update-service","--cluster",CLUSTER,"--service",SERVICE,"--desired-count",count)["service"]

def refresh():
    current=service()
    arn=current["taskDefinition"]
    original=current["desiredCount"]
    # The one-extra-task window preserves the course service floor of two.
    floor=2
    assert original in (floor,floor+1)
    retired=[]
    try:
        if original==floor:
            scale(floor+1)
        wait_for(running_tasks,lambda ts:len(ts)>=floor+1 and any(x["taskDefinitionArn"]==arn for x in ts),limit=24)
        while True:
            tasks=running_tasks()
            old=[item for item in tasks if item["taskDefinitionArn"]!=arn]
            if not old:
                break
            assert len(tasks)>=floor+1
            victim=old[0]["taskArn"]
            aws("ecs","stop-task","--cluster",CLUSTER,"--task",victim,"--reason","Lab 12 controlled rollout; replaced stale task after scale-out")
            retired.append(victim)
            scale(floor+1)
            wait_for(running_tasks,lambda ts:len(ts)>=floor+1 and all(x["taskArn"]!=victim for x in ts),limit=20)
    finally:
        scale(floor)
    actual=wait_for(running_tasks,lambda ts:len(ts)==floor and all(x["taskDefinitionArn"]==arn for x in ts),limit=25)
    inspected=[]
    for row in actual:
        tid=row["taskArn"].rsplit("/",1)[1]
        _,names=run(["docker","ps","--filter",f"name={tid}","--format","{{.Names}}"])
        name=next(n for n in names.splitlines() if n.endswith(CONTAINER))
        _,metadata=run(["docker","exec",name,"cat","/usr/share/nginx/html/build-metadata.json"])
        _,health=run(["docker","exec",name,"wget","-qO-","http://127.0.0.1/healthz.html"])
        _,image=run(["docker","inspect",name,"--format","{{.Image}}"])
        _,digests=run(["docker","image","inspect",image.strip(),"--format","{{json .RepoDigests}}"])
        record={"taskArn":row["taskArn"],"taskDefinitionArn":arn,"container":name,
                "metadata":json.loads(metadata),"health":health.strip(),"dockerImageId":image.strip(),"repoDigests":json.loads(digests)}
        assert record["metadata"]["release"]=="r7" and record["health"]=="ok"
        inspected.append(record)
    save("runtime-refresh",{"retiredOldTaskArns":retired,"runningContainers":inspected})
    print(json.dumps(inspected,indent=2),flush=True)

if __name__=="__main__":
    assert aws("sts","get-caller-identity")["Account"]=="000000000000"
    refresh()
