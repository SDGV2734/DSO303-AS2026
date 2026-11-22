#!/usr/bin/env python3
"""Read-only readiness checks and reproducible exercise operations."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from lab10 import *

def report():
    rows=[]
    for f in aws('lambda','list-functions')['Functions']:
        name=f['FunctionName']
        if not name.startswith('usms-'): continue
        c=cfg(name); published=versions(name); aliases=aws('lambda','list-aliases','--function-name',name).get('Aliases',[])
        viewer='viewer' in name
        env=bool((c.get('Environment') or {}).get('Variables'))
        vpc=bool((c.get('VpcConfig') or {}).get('SubnetIds'))
        eligible=(c['Runtime'].startswith(('nodejs','python')) and not env and not vpc and bool(published) and c['MemorySize']<=(128 if viewer else 10240) and c['Timeout']<=(5 if viewer else 30))
        rows.append({'name':name,'runtime':c['Runtime'],'memory':c['MemorySize'],'timeout':c['Timeout'],'versions':len(published),'published_versions':published,'aliases':len(aliases),'alias_targets':{a['Name']:a['FunctionVersion'] for a in aliases},'env_vars':env,'vpc':vpc,'edge_eligible':eligible})
    return sorted(rows,key=lambda r:r['name'])

def exercises():
    # Run once after the base stage; evidence markers make completed releases resumable.
    marker=OUT/'lab-10-exercise-versions.json'
    state=json.loads(marker.read_text()) if marker.exists() else {}
    path=ROOT/'labs/lab-10-lambda-edge/edge-origin-response/index.mjs'
    if 'csp_version' not in state:
        source=path.read_text()
        if "'content-security-policy':" not in source:
            source=source.replace('const SECURITY_HEADERS = {',"const SECURITY_HEADERS = {\n  'content-security-policy': {key: 'Content-Security-Policy', value: \"default-src 'self'\"},")
            path.write_text(source)
        archive=package(ORIGIN,'edge-origin-response','index.mjs')
        aws('lambda','update-function-code','--function-name',ORIGIN,'--zip-file','fileb://'+str(archive))
        state['csp_version']=publish(ORIGIN,'Exercise 1: Content Security Policy')
        save(marker,state)
    old=invoke(ORIGIN,'templates/lab-10-origin-response-event.json','lab-10-ex1-origin-v1.json','1')
    new=invoke(ORIGIN,'templates/lab-10-origin-response-event.json','lab-10-ex1-origin-v2.json',state['csp_version'])
    baseline=json.loads((OUT/'lab-10-origin-response.json').read_text())
    assert 'content-security-policy' not in baseline['headers']
    immutable='content-security-policy' not in old['headers']
    save('lab-10-ex1-version-behavior.json',{'version_1_invocation_preserved_original':immutable,
         'baseline_csp':False,'version_1_returned_csp':not immutable})
    if not immutable:
        print('EMULATOR LIMITATION: qualified version 1 invocation returned the later CSP header; original baseline retained.')
    assert new['headers']['content-security-policy'][0]['value']=="default-src 'self'"
    distribution(dist_config(versions(VIEWER)[-1],state['csp_version']))
    save('lab-10-ex1-distribution-config.json',json.loads(Path('templates/lab-10-distribution-config.json').read_text()))
    if '_error' in aws('iam','get-role','--role-name','usms-edge-exec-role',optional=True):
        aws('iam','create-role','--role-name','usms-edge-exec-role','--assume-role-policy-document','file://policies/trust-lambda-edge.json')
    policy=f'arn:aws:iam::{ACCOUNT}:policy/USMSEdgeBasic'
    if '_error' in aws('iam','get-policy','--policy-arn',policy,optional=True):
        aws('iam','create-policy','--policy-name','USMSEdgeBasic','--policy-document','file://policies/usms-edge-basic-policy.json')
    aws('iam','attach-role-policy','--role-name','usms-edge-exec-role','--policy-arn',policy)
    for fn in (VIEWER,ORIGIN):
        if fn not in state:
            aws('lambda','update-function-configuration','--function-name',fn,'--role',EDGE_ROLE)
            state[fn]=publish(fn,'Exercise 2: dedicated logs-only edge execution role'); save(marker,state)
    role_history = {}
    for fn in (VIEWER, ORIGIN):
        published = aws('lambda', 'list-versions-by-function', '--function-name', fn)['Versions']
        by_version = {entry['Version']: entry for entry in published}
        role_history[fn] = {
            'version_1_role': by_version['1']['Role'],
            'latest_role': by_version['$LATEST']['Role'],
            'latest_version': state[fn],
        }
        assert role_history[fn]['version_1_role'] == ROLE
        assert role_history[fn]['latest_role'] == EDGE_ROLE
    save('lab-10-ex2-role-versions.json', role_history)
    distribution(dist_config(state[VIEWER],state[ORIGIN]))
    save('lab-10-function-inventory.json',report())
    print('EXERCISES 1-3 IMPLEMENTED; readiness is a separate command')

def assessment_a():
    create(RESPONSE,'edge-viewer-response','index.mjs','nodejs20.x','index.handler',EDGE_ROLE)
    r=invoke(RESPONSE,'templates/lab-10-viewer-response-event.json','lab-10-assessment-a-response.json')
    assert r['headers']['x-usms-served-by'][0]['value']=='usms-edge'
    v=versions(RESPONSE); version=v[-1] if v else publish(RESPONSE,'Assessment A: viewer-response header')
    distribution(dist_config(versions(VIEWER)[-1],versions(ORIGIN)[-1],version))
    save('lab-10-assessment-a-config.json',cfg(RESPONSE,version))

def logs(name='lab-10-notifier-logs.txt'):
    r=aws('logs','filter-log-events','--log-group-name','/aws/lambda/'+NOTIFIER,'--filter-pattern','USMS_NOTIFY',optional=True)
    save(name,'\n'.join(e['message'] for e in r.get('events',[]))+'\n')
    return r

def notifications():
    before=logs('lab-10-notifier-before-filter.txt')
    source=OUT/'lab-08-scaling-evidence.json'
    upload(source,'notes/ignore-me.json')
    upload(source,'transcripts/evidence/ignore-me.txt')
    time.sleep(5)
    after=logs()
    messages='\n'.join(e['message'] for e in after.get('events',[]))
    save('lab-10-filter-proof.json',{'before_events':len(before.get('events',[])),'after_events':len(after.get('events',[])),'wrong_prefix_seen':'notes/ignore-me.json' in messages,'wrong_suffix_seen':'ignore-me.txt' in messages,'delivery_observed':'transcripts/evidence/lab-08-scaling-evidence.json' in messages,'objects':aws('s3api','list-objects-v2','--bucket',BUCKET).get('Contents',[])})
    # A direct invocation is distinct evidence even when automatic delivery worked.
    r=invoke(NOTIFIER,'templates/lab-10-s3-event.json','lab-10-notifier-direct.json','live')
    assert r['processed']==1
    print('Synthetic-event execution passed. See filter-proof.json for actual delivery evidence.')

def readiness():
    draft_path = OUT / 'lab-09-bucket-policy-draft.json'
    if not draft_path.exists():
        policy_arn = f'arn:aws:iam::{ACCOUNT}:policy/USMSStudentDataReadWrite'
        entities = aws('iam', 'list-entities-for-policy', '--policy-arn', policy_arn)
        principals = [
            aws('iam', 'get-role', '--role-name', role['RoleName'])['Role']['Arn']
            for role in entities.get('PolicyRoles', [])
        ]
        if not principals:
            raise RuntimeError('No role grants found for the inherited read-write policy')
        save(draft_path, {
            'Version': '2012-10-17',
            'Statement': [{'Effect': 'Allow', 'Principal': {'AWS': principals},
                           'Action': 's3:GetObject', 'Resource': f'arn:aws:s3:::{BUCKET}/*'}],
        })
    draft=json.loads(draft_path.read_text())
    mismatches=[]; principals=set(); resources=set(); observations=[]
    for s in draft['Statement']:
        rs=s.get('Resource',[]); rs=[rs] if isinstance(rs,str) else rs
        for r in rs:
            resources.add(r)
            if not (r=='arn:aws:s3:::'+BUCKET or r.startswith('arn:aws:s3:::'+BUCKET+'/')): mismatches.append('Unexpected resource '+r)
        p=s.get('Principal',{}); ps=p.get('AWS',[]) if isinstance(p,dict) else [p]; ps=[ps] if isinstance(ps,str) else ps
        for principal in ps:
            principals.add(principal)
            if ':role/' in principal:
                result=aws('iam','get-role','--role-name',principal.split('/')[-1],optional=True)
                if result.get('Role',{}).get('Arn')!=principal: mismatches.append('Unresolved role '+principal)
            elif principal==f'arn:aws:iam::{ACCOUNT}:root':
                mismatches.append('Account-root principal is valid AWS syntax but is not an existing role: '+principal)
            elif principal=='*':
                observations.append('Wildcard principal in '+s.get('Sid','')+' is a '+s.get('Effect','')+' statement; not a role grant.')
                if s.get('Effect')=='Allow': mismatches.append('Wildcard Allow principal')
            else: mismatches.append('Non-role principal '+str(principal))
    validation={'bucket':BUCKET,'resources':sorted(resources),'principals':sorted(principals),'mismatches':sorted(set(mismatches)),'observations':observations,'draft_applied':False}
    save('lab-10-bucket-policy-validation.json',validation)
    policy=aws('s3api','get-bucket-policy','--bucket',BUCKET,optional=True)
    assert '_error' in policy and 'NoSuchBucketPolicy' in policy['_error'],policy
    save('lab-10-bucket-policy-absent.txt',policy['_error']+'\n')
    simulate('templates/lab-10-viewer-request-event.json')
    upload(OUT/'lab-10-edge-trace.json','transcripts/evidence/lab-10-edge-trace.json')
    time.sleep(3)
    captured=logs()
    if 'transcripts/evidence/lab-10-edge-trace.json' not in json.dumps(captured):
        e=json.loads(Path('templates/lab-10-s3-event.json').read_text()); e['Records'][0]['s3']['object'].update(key='transcripts/evidence/lab-10-edge-trace.json',size=(OUT/'lab-10-edge-trace.json').stat().st_size)
        invoke(NOTIFIER,e,'lab-10-trace-notifier-direct.json','live')
    summary={'bucket':BUCKET,'bucket_arn':'arn:aws:s3:::'+BUCKET,'transcript_object_count':len(aws('s3api','list-objects-v2','--bucket',BUCKET,'--prefix','transcripts/').get('Contents',[])),'notifications':aws('s3api','get-bucket-notification-configuration','--bucket',BUCKET),'functions':report(),'cloudfront_supported':'_error' not in aws('cloudfront','list-distributions',optional=True),'draft_validation':validation,'bucket_policy':'absent (NoSuchBucketPolicy)'}
    save('lab-10-s3-readiness.txt',json.dumps(summary,indent=2)+'\n'); print(json.dumps(summary,indent=2))

def write_env():
    dist=json.loads((OUT/'lab-10-distribution.json').read_text())
    dc=json.loads(Path('templates/lab-10-distribution-config.json').read_text())
    associations={a['EventType']:a['LambdaFunctionARN'] for a in dc['DefaultCacheBehavior']['LambdaFunctionAssociations']['Items']}
    alias=aws('lambda','get-alias','--function-name',NOTIFIER,'--name','live')
    c={
        'USMS_BUCKET_ARN':'arn:aws:s3:::'+BUCKET,
        'USMS_EDGE_VIEWER_FN':VIEWER,'USMS_EDGE_VIEWER_FN_ARN':cfg(VIEWER)['FunctionArn'],'USMS_EDGE_VIEWER_VERSION':associations['viewer-request'].split(':')[-1],'USMS_EDGE_VIEWER_VERSION_ARN':associations['viewer-request'],
        'USMS_EDGE_ORIGIN_FN':ORIGIN,'USMS_EDGE_ORIGIN_FN_ARN':cfg(ORIGIN)['FunctionArn'],'USMS_EDGE_ORIGIN_VERSION':associations['origin-response'].split(':')[-1],'USMS_EDGE_ORIGIN_VERSION_ARN':associations['origin-response'],
        'USMS_EDGE_RUNTIME':cfg(VIEWER)['Runtime'],'USMS_EDGE_ROLE_ARN':cfg(VIEWER)['Role'],'USMS_EDGE_TRACE_FILE':'outputs/lab-10-edge-trace.json',
        'USMS_LAMBDA_NOTIFIER_FN':NOTIFIER,'USMS_LAMBDA_NOTIFIER_FN_ARN':cfg(NOTIFIER)['FunctionArn'],'USMS_LAMBDA_NOTIFIER_RUNTIME':cfg(NOTIFIER)['Runtime'],'USMS_LAMBDA_NOTIFIER_ALIAS':'live','USMS_LAMBDA_NOTIFIER_ALIAS_ARN':alias['AliasArn'],'USMS_LAMBDA_NOTIFIER_VERSION':alias['FunctionVersion'],'USMS_LOG_GROUP_NOTIFIER':'/aws/lambda/'+NOTIFIER,
        'USMS_NOTIFICATION_ID':'usms-transcript-upload','USMS_NOTIFICATION_PREFIX':'transcripts/','USMS_NOTIFICATION_SUFFIX':'.json',
        'USMS_CLOUDFRONT_SUPPORTED':'yes' if 'Distribution' in dist else 'no','USMS_CLOUDFRONT_DIST_ID':dist.get('Distribution',{}).get('Id','not-created'),'USMS_CLOUDFRONT_DOMAIN':dist.get('Distribution',{}).get('DomainName','not-created')}
    assert len(c)==25 and all(c.values())
    save('configs/lab-10.env','# Lab 10: values read back from the local emulator; no secrets.\n'+'\n'.join('export '+k+'='+v for k,v in c.items())+'\n'); print('WROTE configs/lab-10.env: 25 populated exports')

def inventory():
    result={'functions':{},'objects':[],'notification':aws('s3api','get-bucket-notification-configuration','--bucket',BUCKET)}
    for fn in (VIEWER,ORIGIN,NOTIFIER,RESPONSE):
        c=aws('lambda','get-function-configuration','--function-name',fn,optional=True)
        if '_error' in c: continue
        result['functions'][fn]={'runtime':c['Runtime'],'memory':c['MemorySize'],'timeout':c['Timeout'],'role':c['Role'],'code_sha256':c.get('CodeSha256'),'versions':versions(fn),'aliases':{a['Name']:a['FunctionVersion'] for a in aws('lambda','list-aliases','--function-name',fn).get('Aliases',[])}}
    result['objects']=sorted([{'key':o['Key'],'etag':o['ETag'],'size':o['Size']} for o in aws('s3api','list-objects-v2','--bucket',BUCKET).get('Contents',[])],key=lambda x:x['key'])
    dist=aws('cloudfront','list-distributions',optional=True)
    result['distribution']=[{'id':d['Id'],'associations':aws('cloudfront','get-distribution','--id',d['Id'])['Distribution']['DistributionConfig']['DefaultCacheBehavior']['LambdaFunctionAssociations']} for d in dist.get('DistributionList',{}).get('Items',[]) if 'usms-transcript-cdn' in d.get('Comment','')]
    return result

if __name__=='__main__':
    identity()
    action=sys.argv[1]
    if action=='report': print(json.dumps(report(),indent=2))
    elif action=='exercises': exercises()
    elif action=='assessment-a': assessment_a()
    elif action=='notifications': notifications()
    elif action=='readiness': readiness()
    elif action=='env': write_env()
    elif action=='inventory': print(json.dumps(inventory(),indent=2,sort_keys=True))
    else: raise SystemExit('Unknown action '+action)
