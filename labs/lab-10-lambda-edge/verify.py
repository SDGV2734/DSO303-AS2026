#!/usr/bin/env python3
"""Lab 10 configuration checks. No version-control commands are executed."""
from lab10 import *

passed=failed=0
def check(label,condition):
    global passed,failed
    try: ok=bool(condition() if callable(condition) else condition)
    except Exception: ok=False
    if ok: passed+=1
    else: failed+=1
    print(('PASS ' if ok else 'FAIL ')+label,flush=True)

def getjson(path,default=None):
    try: return json.loads(Path(path).read_text())
    except (OSError,ValueError): return default or {}

def run():
    container=subprocess.run(['docker','inspect','floci'],text=True,capture_output=True)
    try: dc=json.loads(container.stdout)[0]
    except (ValueError,IndexError): dc={}
    env=dict(s.split('=',1) for s in dc.get('Config',{}).get('Env',[]) if '=' in s)
    check('Floci container running',dc.get('State',{}).get('Running'))
    check('Floci storage is durable',env.get('FLOCI_STORAGE_MODE') in ('hybrid','persistent','wal'))
    check('AWS identity is the course account',lambda:identity()['Account']==ACCOUNT)
    bucket=aws('s3api','head-bucket','--bucket',BUCKET,optional=True)
    check('Origin bucket exists','_error' not in bucket)
    tags=aws('s3api','get-bucket-tagging','--bucket',BUCKET,optional=True)
    check('Bucket tagged Project=USMS',{'Key':'Project','Value':'USMS'} in tags.get('TagSet',[]))
    check('Transcript prefix contains objects',len(aws('s3api','list-objects-v2','--bucket',BUCKET,'--prefix','transcripts/',optional=True).get('Contents',[]))>0)
    policy=f'arn:aws:iam::{ACCOUNT}:policy/USMSStudentDataReadWrite'
    pv=aws('iam','get-policy','--policy-arn',policy,optional=True).get('Policy',{}).get('DefaultVersionId','v1')
    doc=aws('iam','get-policy-version','--policy-arn',policy,'--version-id',pv,optional=True)
    check('Read-write policy names the existing bucket','arn:aws:s3:::'+BUCKET in json.dumps(doc) and '_error' not in bucket)
    role=aws('iam','get-role','--role-name','usms-lambda-exec-role',optional=True)
    check('Original execution role exists','Role' in role)
    trust=json.dumps(role.get('Role',{}).get('AssumeRolePolicyDocument',{}))
    check('Role trusts Lambda','"lambda.amazonaws.com"' in trust)
    check('Role trusts Lambda Edge','"edgelambda.amazonaws.com"' in trust)
    attached=aws('iam','list-attached-role-policies','--role-name','usms-lambda-exec-role',optional=True)
    check('USMSLambdaBasic remains attached',any(p['PolicyName']=='USMSLambdaBasic' for p in attached.get('AttachedPolicies',[])))
    cs={fn:aws('lambda','get-function-configuration','--function-name',fn,optional=True) for fn in (VIEWER,ORIGIN,NOTIFIER)}
    vs={fn:aws('lambda','list-versions-by-function','--function-name',fn,optional=True).get('Versions',[]) for fn in cs}
    v=cs[VIEWER]; o=cs[ORIGIN]; n=cs[NOTIFIER]
    check('Viewer function exists','FunctionName' in v)
    check('Viewer runtime is Node or Python',v.get('Runtime','').startswith(('nodejs','python')))
    check('Viewer handler index.handler',v.get('Handler')=='index.handler')
    check('Viewer memory meets lab 128 MB cap',v.get('MemorySize',99999)<=128)
    check('Viewer timeout meets lab 5-second cap',v.get('Timeout',99999)<=5)
    check('Viewer has no environment variables', 'FunctionName' in v and not (v.get('Environment') or {}).get('Variables'))
    check('Viewer has a numbered version',any(x.get('Version','').isdigit() for x in vs[VIEWER]))
    check('Origin function exists','FunctionName' in o)
    check('Origin runtime is Node or Python',o.get('Runtime','').startswith(('nodejs','python')))
    check('Origin uses chosen 128 MB configuration',o.get('MemorySize')==128)
    check('Origin has no environment variables','FunctionName' in o and not (o.get('Environment') or {}).get('Variables'))
    check('Origin has a numbered version',any(x.get('Version','').isdigit() for x in vs[ORIGIN]))
    check('Notifier exists','FunctionName' in n)
    check('Notifier handler notifier.handler',n.get('Handler')=='notifier.handler')
    check('Notifier has the required environment',all(k in (n.get('Environment') or {}).get('Variables',{}) for k in ('USMS_BUCKET','USMS_NOTIFY_CHANNEL')))
    alias=aws('lambda','get-alias','--function-name',NOTIFIER,'--name','live',optional=True)
    check('Notifier live alias exists',alias.get('Name')=='live')
    check('Alias points to a numbered version',alias.get('FunctionVersion','').isdigit())
    rp=aws('lambda','get-policy','--function-name',NOTIFIER,'--qualifier','live',optional=True)
    statements=json.loads(rp.get('Policy','{}')).get('Statement',[])
    s3=[s for s in statements if s.get('Principal',{}).get('Service')=='s3.amazonaws.com' and s.get('Action')=='lambda:InvokeFunction' and s.get('Effect')=='Allow']
    check('Alias resource policy permits S3 invocation',bool(s3))
    scoped = [s for s in s3 if any(
        key.lower() == 'aws:sourcearn' and value == 'arn:aws:s3:::'+BUCKET
        for condition in s.get('Condition', {}).values() for key, value in condition.items()
    )]
    check('Alias permission scopes invocation to the source bucket', bool(scoped))
    if scoped and not any(
        key.lower() == 'aws:sourceaccount' and value == ACCOUNT
        for s in scoped for condition in s.get('Condition', {}).values()
        for key, value in condition.items()
    ):
        print('LIMITATION: stored policy omits SourceAccount. The deployment requested it.')
    nc=aws('s3api','get-bucket-notification-configuration','--bucket',BUCKET,optional=True)
    notifications=[x for x in nc.get('LambdaFunctionConfigurations',[]) if x.get('Id')=='usms-transcript-upload']
    check('Transcript notification exists',bool(notifications))
    check('Notification targets live alias',bool(notifications) and notifications[0].get('LambdaFunctionArn')==alias.get('AliasArn'))
    rules=notifications[0].get('Filter',{}).get('Key',{}).get('FilterRules',[]) if notifications else []
    check('Notification has transcript prefix AND JSON suffix',{'Name':'prefix','Value':'transcripts/'} in rules and {'Name':'suffix','Value':'.json'} in rules)
    path=Path('templates/lab-10-distribution-config.json'); d=getjson(path); behavior=d.get('DefaultCacheBehavior',{}); a=behavior.get('LambdaFunctionAssociations',{}); items=a.get('Items',[])
    check('Distribution config exists',path.is_file())
    check('Distribution config is valid JSON',bool(d))
    assessment=aws('lambda','list-versions-by-function','--function-name',RESPONSE,optional=True)
    expected=3 if any(v.get('Version','').isdigit() for v in assessment.get('Versions',[])) else 2
    check(f'Exactly {expected} associations match the current lab stage',len(items)==a.get('Quantity')==expected)
    check('Viewer-request association present',any(x.get('EventType')=='viewer-request' for x in items))
    check('Origin-response association present',any(x.get('EventType')=='origin-response' for x in items))
    check('All associations use numeric us-east-1 version ARNs',bool(items) and all(re.fullmatch(r'arn:aws:lambda:us-east-1:000000000000:function:usms-edge-[\w-]+:[1-9][0-9]*',x.get('LambdaFunctionARN','')) for x in items))
    check('Cache forwards no cookies',behavior.get('ForwardedValues',{}).get('Cookies',{}).get('Forward')=='none')
    for directory,filename in [('edge-viewer-request','index.mjs'),('edge-origin-response','index.mjs'),('transcript-notifier','notifier.py')]:
        check(directory+' source exists',Path('labs/lab-10-lambda-edge',directory,filename).is_file())
    check('Viewer template literal preserved','${studentId.toLowerCase()}' in Path('labs/lab-10-lambda-edge/edge-viewer-request/index.mjs').read_text())
    script=Path('scripts/utilities/usms-edge-simulate.sh')
    check('Simulation script executable and valid Bash',os.access(script,os.X_OK) and subprocess.run(['bash','-n',str(script)]).returncode==0)
    trace=getjson('outputs/lab-10-edge-trace.json')
    check('Allow trace proves three-stage composition',trace.get('chain')==['viewer-request','origin','origin-response'] and trace.get('headers',{}).get('x-usms-edge-chain')=='viewer-request-allow;student=stu-00417;origin-response')
    epath=Path('configs/lab-10.env'); exports=[l for l in epath.read_text().splitlines() if l.startswith('export ')] if epath.exists() else []
    check('Lab 10 environment file exists',epath.is_file())
    check('Environment contains exactly 25 exports',len(exports)==25)
    check('All exports contain concrete values',bool(exports) and all(l.split('=',1)[-1] and '$(' not in l and '${' not in l for l in exports))
    ignore=Path('.gitignore').read_text().splitlines()
    # These inspect ignore rules only. Index/history inspection is reserved for the user.
    check('Ignore rules exclude outputs while retaining .gitkeep','outputs/*' in ignore and '!outputs/.gitkeep' in ignore)
    check('Deployment archives are located only under ignored outputs',all((OUT/(fn+'.zip')).exists() for fn in (VIEWER,ORIGIN,NOTIFIER)) and not list(Path('labs/lab-10-lambda-edge').rglob('*.zip')))
    print(f'\nPASS={passed} FAIL={failed}')
    print('MANUAL: check tracked files and create the commit; no git/gh commands were run.')
    return 0 if failed==0 else 1
if __name__=='__main__': sys.exit(run())
