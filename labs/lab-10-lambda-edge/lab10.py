#!/usr/bin/env python3
"""Reproducible Lab 10 operations, pinned to the local course emulator."""
import argparse
import base64
import copy
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
OUT = ROOT / 'outputs'
BUCKET = 'usms-student-data'
ACCOUNT = '000000000000'
ROLE = f'arn:aws:iam::{ACCOUNT}:role/usms-lambda-exec-role'
EDGE_ROLE = f'arn:aws:iam::{ACCOUNT}:role/usms-edge-exec-role'
VIEWER = 'usms-edge-viewer-request'
ORIGIN = 'usms-edge-origin-response'
NOTIFIER = 'usms-transcript-notifier'
RESPONSE = 'usms-edge-viewer-response'
ENV = dict(os.environ, AWS_PROFILE='floci', AWS_DEFAULT_REGION='us-east-1', AWS_ENDPOINT_URL='http://localhost:4566', AWS_PAGER='', PYTHONDONTWRITEBYTECODE='1')
# An assumed-role session inherited from another terminal must not override the profile.
for key in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN'):
    ENV.pop(key, None)

def save(name, data):
    p = Path(name)
    if not p.is_absolute() and not str(p).startswith(('outputs/', 'templates/', 'configs/')):
        p = OUT / p
    p.write_text(data if isinstance(data, str) else json.dumps(data, indent=2, sort_keys=True)+'\n')
    return data

def aws(*args, optional=False):
    cmd = ['aws', '--profile', 'floci', '--region', 'us-east-1', '--endpoint-url', 'http://localhost:4566', '--no-cli-pager', '--cli-connect-timeout', '5', '--cli-read-timeout', '180', *map(str,args), '--output', 'json']
    result = subprocess.run(cmd, env=ENV, text=True, capture_output=True, timeout=240)
    if result.returncode:
        if optional:
            return {'_error': result.stderr.strip(), '_code': result.returncode}
        raise RuntimeError(' '.join(cmd[:3]+list(map(str,args)))+'\n'+result.stderr)
    return json.loads(result.stdout) if result.stdout.strip() else {}

def qualified_name(fn, qualifier):
    if qualifier:
        return f'arn:aws:lambda:us-east-1:{ACCOUNT}:function:{fn}:{qualifier}'
    return fn

def cfg(fn, qualifier=None):
    return aws('lambda','get-function-configuration','--function-name',qualified_name(fn, qualifier))

def versions(fn):
    return sorted([v['Version'] for v in aws('lambda','list-versions-by-function','--function-name',fn)['Versions'] if v['Version'].isdigit()],key=int)

def package(fn, directory, filename):
    path = OUT / (fn+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT/'labs/lab-10-lambda-edge'/directory/filename, filename)
    print('ARCHIVE',path.name,zipfile.ZipFile(path).namelist(),flush=True)
    return path

def ready(fn):
    for _ in range(90):
        c=cfg(fn)
        if c.get('State','Active')=='Active' and c.get('LastUpdateStatus','Successful')!='InProgress': return c
        if c.get('State')=='Failed': raise RuntimeError(json.dumps(c))
        time.sleep(2)
    raise RuntimeError(fn+' did not become active')

def create(fn,directory,filename,runtime,handler,role=ROLE):
    path=package(fn,directory,filename)
    exists=aws('lambda','get-function-configuration','--function-name',fn,optional=True)
    if '_error' not in exists:
        print('EXISTS',fn,flush=True); return exists
    regional=fn==NOTIFIER
    args=['lambda','create-function','--function-name',fn,'--runtime',runtime,'--handler',handler,'--role',role,'--zip-file','fileb://'+str(path),'--memory-size','256' if regional else '128','--timeout','30' if regional else '5','--architectures','x86_64','--tags','Project=USMS,Tier='+('app' if regional else 'edge')+',Lab=10','--description','Lab 10 '+directory]
    if regional:
        args+=['--environment',json.dumps({'Variables':{'USMS_BUCKET':BUCKET,'USMS_NOTIFY_CHANNEL':'stdout','AWS_ENDPOINT_URL':'http://floci:4566'}})]
    result=aws(*args); ready(fn); print('CREATED',fn,flush=True); return result

def publish(fn,label):
    ready(fn)
    result=aws('lambda','publish-version','--function-name',fn,'--description',label)
    print('PUBLISHED',fn,result['Version'],flush=True); return result['Version']

def invoke(fn,event,output,qualifier=None):
    if isinstance(event,dict):
        path=OUT/'lab-10-current-event.json'; path.write_text(json.dumps(event))
    else: path=Path(event).resolve()
    args=['lambda','invoke','--function-name',qualified_name(fn, qualifier),'--payload','fileb://'+str(path),'--log-type','Tail']
    args += [str(OUT/output)]
    meta=aws(*args)
    save(output.replace('.json','-meta.json'),meta)
    log=base64.b64decode(meta.get('LogResult') or '').decode(errors='replace')
    if log: save(output.replace('.json','-tail.txt'),log)
    if meta.get('FunctionError'): raise RuntimeError(fn+' '+(OUT/output).read_text())
    result=json.loads((OUT/output).read_text())
    if 'errorType' in result: raise RuntimeError(json.dumps(result))
    print('INVOKED',fn,qualifier or '$LATEST',json.dumps(result)[:260],flush=True)
    return result

def identity():
    ident=aws('sts','get-caller-identity')
    if ident.get('Account')!=ACCOUNT: raise RuntimeError('Wrong account')
    return ident

def probe():
    identity()
    results={}
    for name,args in [('lambda',['lambda','list-functions']),('layers',['lambda','list-layers']),('s3',['s3api','list-buckets']),('logs',['logs','describe-log-groups','--limit','1']),('cloudfront',['cloudfront','list-distributions']),('iam',['iam','get-role','--role-name','usms-lambda-exec-role'])]:
        r=aws(*args,optional=True); results[name]={'supported':'_error' not in r, 'error':r.get('_error')}
    save('lab-10-support-probe.json',results)
    lines=[datetime.datetime.now(datetime.timezone.utc).isoformat()]+[('SUPPORTED ' if r['supported'] else 'UNSUPPORTED ')+n+(' '+r['error'] if r['error'] else '') for n,r in results.items()]
    save('lab-10-support-probe.txt','\n'.join(lines)+'\n'); print('\n'.join(lines))
    for service in ('lambda','layers','s3','logs','iam'): assert results[service]['supported'],service
    return results

def dist_config(viewer,origin,third=None):
    assoc=[{'EventType':'viewer-request','LambdaFunctionARN':cfg(VIEWER)['FunctionArn']+':'+viewer,'IncludeBody':False},{'EventType':'origin-response','LambdaFunctionARN':cfg(ORIGIN)['FunctionArn']+':'+origin}]
    if third: assoc.append({'EventType':'viewer-response','LambdaFunctionARN':cfg(RESPONSE)['FunctionArn']+':'+third})
    d={'CallerReference':'usms-transcript-cdn-lab10','Comment':'usms-transcript-cdn - USMS transcript delivery with edge functions','Enabled':True,'PriceClass':'PriceClass_All','DefaultRootObject':'','Origins':{'Quantity':1,'Items':[{'Id':'usms-student-data-origin','DomainName':BUCKET+'.s3.us-east-1.amazonaws.com','OriginPath':'','CustomHeaders':{'Quantity':0},'S3OriginConfig':{'OriginAccessIdentity':''}}]},'DefaultCacheBehavior':{'TargetOriginId':'usms-student-data-origin','ViewerProtocolPolicy':'redirect-to-https','Compress':True,'MinTTL':0,'DefaultTTL':300,'MaxTTL':3600,'SmoothStreaming':False,'FieldLevelEncryptionId':'','TrustedSigners':{'Enabled':False,'Quantity':0},'AllowedMethods':{'Quantity':2,'Items':['GET','HEAD'],'CachedMethods':{'Quantity':2,'Items':['GET','HEAD']}},'ForwardedValues':{'QueryString':False,'Cookies':{'Forward':'none'},'Headers':{'Quantity':1,'Items':['x-usms-student']},'QueryStringCacheKeys':{'Quantity':0}},'LambdaFunctionAssociations':{'Quantity':len(assoc),'Items':assoc}}}
    save('templates/lab-10-distribution-config.json',d); return d

def distribution(d):
    items=aws('cloudfront','list-distributions',optional=True)
    if '_error' in items:
        save('lab-10-distribution.json',{'mode':'PATH B','reason':items['_error'],'configuration':d}); return
    found=[x for x in (items.get('DistributionList',{}).get('Items') or []) if 'usms-transcript-cdn' in x.get('Comment','')]
    if found:
        existing=aws('cloudfront','get-distribution-config','--id',found[0]['Id'])
        d['CallerReference']=existing['DistributionConfig']['CallerReference']; save('templates/lab-10-distribution-config.json',d)
        result=aws('cloudfront','update-distribution','--id',found[0]['Id'],'--if-match',existing['ETag'],'--distribution-config','file://templates/lab-10-distribution-config.json',optional=True)
    else:
        result=aws('cloudfront','create-distribution','--distribution-config','file://templates/lab-10-distribution-config.json',optional=True)
    if '_error' in result: result={'mode':'PATH B','reason':result['_error'],'configuration':d}
    save('lab-10-distribution.json',result); print('DISTRIBUTION',json.dumps(result)[:220],flush=True)

def base():
    probe()
    save('lab-10-role-trust-before.json',aws('iam','get-role','--role-name','usms-lambda-exec-role')['Role']['AssumeRolePolicyDocument'])
    if '_error' in aws('s3api','head-bucket','--bucket',BUCKET,optional=True): aws('s3api','create-bucket','--bucket',BUCKET)
    old=aws('s3api','get-bucket-tagging','--bucket',BUCKET,optional=True)
    tags={t['Key']:t['Value'] for t in old.get('TagSet',[])}; tags.update(Project='USMS',Tier='data',Lab='10')
    aws('s3api','put-bucket-tagging','--bucket',BUCKET,'--tagging',json.dumps({'TagSet':[{'Key':k,'Value':v} for k,v in tags.items()]}))
    aws('iam','update-assume-role-policy','--role-name','usms-lambda-exec-role','--policy-document','file://policies/trust-lambda-edge.json')
    create(VIEWER,'edge-viewer-request','index.mjs','nodejs20.x','index.handler')
    allow=invoke(VIEWER,'templates/lab-10-viewer-request-event.json','lab-10-viewer-allow.json')
    deny=invoke(VIEWER,'templates/lab-10-viewer-request-denied.json','lab-10-viewer-deny.json')
    assert allow['uri']=='/transcripts/2026/stu-00417.json'
    assert allow['headers']['x-usms-edge'][0]['value'].endswith('stu-00417')
    assert deny['status']=='403' and 'uri' not in deny
    v=versions(VIEWER); vv=v[0] if v else publish(VIEWER,'Lab 10 initial edge release')
    create(ORIGIN,'edge-origin-response','index.mjs','nodejs20.x','index.handler')
    origin=invoke(ORIGIN,'templates/lab-10-origin-response-event.json','lab-10-origin-response.json')
    for h in ['strict-transport-security','x-content-type-options','x-frame-options','referrer-policy']: assert h in origin['headers']
    v=versions(ORIGIN); ov=v[0] if v else publish(ORIGIN,'Lab 10 initial edge release')
    aws('lambda','update-function-configuration','--function-name',VIEWER,'--environment','Variables={USMS_STAGE=lab10,USMS_AUTH_HEADER=x-usms-student}')
    save('lab-10-env-mistake.json',cfg(VIEWER).get('Environment'))
    aws('lambda','update-function-configuration','--function-name',VIEWER,'--environment','Variables={}')
    assert not cfg(VIEWER).get('Environment',{}).get('Variables')
    distribution(dist_config(vv,ov))
    simulate('templates/lab-10-viewer-request-event.json')
    simulate('templates/lab-10-viewer-request-denied.json')
    simulate('templates/lab-10-viewer-request-event.json')
    create(NOTIFIER,'transcript-notifier','notifier.py','python3.12','notifier.handler')
    v=versions(NOTIFIER); nv=v[0] if v else publish(NOTIFIER,'Lab 10 initial regional release')
    alias=aws('lambda','get-alias','--function-name',NOTIFIER,'--name','live',optional=True)
    if '_error' in alias: alias=aws('lambda','create-alias','--function-name',NOTIFIER,'--name','live','--function-version',nv)
    v2=publish(NOTIFIER,'Lab 10 alias rollback demonstration')
    forward=aws('lambda','update-alias','--function-name',NOTIFIER,'--name','live','--function-version',v2)
    back=aws('lambda','update-alias','--function-name',NOTIFIER,'--name','live','--function-version',nv)
    save('lab-10-alias-rollback.json',{'forward':forward,'rollback':back,'versions':versions(NOTIFIER)})
    permission=aws('lambda','get-policy','--function-name',NOTIFIER,'--qualifier','live',optional=True)
    if '_error' in permission:
        aws('lambda','add-permission','--function-name',NOTIFIER,'--qualifier','live','--statement-id','usms-s3-transcript-upload','--action','lambda:InvokeFunction','--principal','s3.amazonaws.com','--source-arn','arn:aws:s3:::'+BUCKET,'--source-account',ACCOUNT)
    save('lab-10-resource-policy.json',json.loads(aws('lambda','get-policy','--function-name',NOTIFIER,'--qualifier','live')['Policy']))
    notification=aws('s3api','get-bucket-notification-configuration','--bucket',BUCKET)
    entries=[x for x in notification.get('LambdaFunctionConfigurations',[]) if x.get('Id')!='usms-transcript-upload']
    entries.append({'Id':'usms-transcript-upload','LambdaFunctionArn':alias['AliasArn'],'Events':['s3:ObjectCreated:*'],'Filter':{'Key':{'FilterRules':[{'Name':'prefix','Value':'transcripts/'},{'Name':'suffix','Value':'.json'}]}}})
    notification['LambdaFunctionConfigurations']=entries; notification.pop('ResponseMetadata',None)
    save('templates/lab-10-bucket-notification.json',notification)
    aws('s3api','put-bucket-notification-configuration','--bucket',BUCKET,'--notification-configuration','file://templates/lab-10-bucket-notification.json')
    source=next(p for p in [OUT/'lab-08-scaling-evidence.json',OUT/'lab-06-scaling-history.json',OUT/'lab-10-edge-trace.json'] if p.exists())
    upload(source,'transcripts/evidence/'+source.name)
    print('BASE RESOURCES CREATED',flush=True)

def upload(path,key):
    r=aws('s3api','put-object','--bucket',BUCKET,'--key',key,'--body',str(path),'--content-type','application/json')
    print('UPLOADED',key,r.get('ETag'),flush=True); return r

def simulate(event):
    req=invoke(VIEWER,event,'lab-10-chain-viewer.json')
    if 'status' in req:
        trace={'chain':['viewer-request'],'decision':'deny','status':req['status'],'headers':{k:v[0]['value'] for k,v in req['headers'].items()}}
        save('lab-10-edge-trace-deny.json',trace)
    else:
        e=json.loads(Path('templates/lab-10-origin-response-event.json').read_text()); e['Records'][0]['cf']['request']=req
        res=invoke(ORIGIN,e,'lab-10-chain-origin.json')
        trace={'chain':['viewer-request','origin','origin-response'],'decision':'allow','origin_mode':'simulated response; no CloudFront cache or S3 fetch','request_uri_after_normalisation':req['uri'],'status':res['status'],'headers':{k:v[0]['value'] for k,v in res['headers'].items()}}
    save('lab-10-edge-trace.json',trace); print(json.dumps(trace,indent=2)); return trace

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('action'); parser.add_argument('event',nargs='?',default='templates/lab-10-viewer-request-event.json'); a=parser.parse_args()
    identity()
    if a.action=='base': base()
    elif a.action=='probe': probe()
    elif a.action=='simulate': simulate(a.event)
    else: raise SystemExit('Unknown action '+a.action)
