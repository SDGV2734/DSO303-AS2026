import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {handler as viewer} from './edge-viewer-request/index.mjs';
import {handler as origin} from './edge-origin-response/index.mjs';
import {handler as served} from './edge-viewer-response/index.mjs';
const event = JSON.parse(readFileSync(new URL('../../templates/lab-10-viewer-request-event.json', import.meta.url)));
const fresh = () => structuredClone(event);
let passed = 0;
async function test(name, run) { await run(); passed++; console.log('PASS',name); }
await test('normalizes mixed-case transcript URI and stamps the student', async()=>{
  const r=await viewer(fresh()); assert.equal(r.uri,'/transcripts/2026/stu-00417.json');
  assert.equal(r.headers['x-usms-edge'][0].value,'viewer-request-allow;student=stu-00417');
});
await test('missing and empty headers produce an uncached 403 response', async()=>{
  for(const value of [undefined,[],[{key:'X-USMS-Student',value:''}]]) {
    const e=fresh(); e.Records[0].cf.request.headers['x-usms-student']=value;
    const r=await viewer(e); assert.equal(r.status,'403'); assert.equal(r.headers['cache-control'][0].value,'no-store'); assert.ok(!('uri' in r));
  }
});
await test('mixed-case protected path cannot bypass the gate',async()=>{
  const e=fresh(); e.Records[0].cf.request.uri='/TRANSCRIPTS/private.json'; delete e.Records[0].cf.request.headers['x-usms-student'];
  assert.equal((await viewer(e)).status,'403');
});
await test('unprotected path continues without a student header',async()=>{
  const e=fresh(); e.Records[0].cf.request.uri='/ASSETS/Main.CSS'; delete e.Records[0].cf.request.headers['x-usms-student'];
  assert.equal((await viewer(e)).uri,'/assets/main.css');
});
await test('origin overwrites unsafe headers while retaining the response and chain',async()=>{
  const req=await viewer(fresh()); const response={status:'200',headers:{etag:[{value:'unchanged'}],'x-frame-options':[{value:'ALLOWALL'}]}};
  const r=await origin({Records:[{cf:{request:req,response}}]});
  assert.equal(r.headers['x-frame-options'][0].value,'DENY'); assert.equal(r.headers.etag[0].value,'unchanged');
  assert.equal(r.headers['x-usms-edge-chain'][0].value,'viewer-request-allow;student=stu-00417;origin-response');
});
await test('non-transcript response retains its original cache policy',async()=>{
  const r=await origin({Records:[{cf:{request:{uri:'/assets/a',headers:{}},response:{status:'200',headers:{'cache-control':[{value:'max-age=10'}]}}}}]});
  assert.equal(r.headers['cache-control'][0].value,'max-age=10'); assert.equal(r.headers['x-usms-edge-chain'][0].value,'origin-response-only');
});
await test('assessment handler adds its header without changing the status',async()=>{
  const r=await served({Records:[{cf:{response:{status:'200',headers:{}}}}]}); assert.equal(r.status,'200'); assert.equal(r.headers['x-usms-served-by'][0].value,'usms-edge');
});
console.log(`PASS=${passed} FAIL=0`);
