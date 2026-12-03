import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import os from 'node:os';import {randomBytes} from 'node:crypto';import {spawn} from 'node:child_process';import {createInterface} from 'node:readline';import {once} from 'node:events';import {Reviews} from '../src/review.mjs';
import pins from '../src/upstream-versions.json' with {type:'json'};
import {mac} from '../src/session-channel.mjs';
import {publicRead as candidate} from '../src/review-actions.mjs';
import {provider} from '../src/review-provider.mjs';
import {Policy} from '../src/policy.mjs';import {layout} from '../src/layout.mjs';
const cmd='fh-read https://www.iana.org/domains/reserved',msg='Please check IANA documentation about reserved domains.';
function harness(opts={}){const key=randomBytes(32),active=new Map(),replies=[],calls=[],logs=[],alerts=[];
const policy=new Policy({audit:(...x)=>logs.push(x),notice:()=>alerts.push(1),report:()=>{}});const reviews=new Reviews({key,policy,forbidden:()=>false,publicAddress:async()=>true,manager:{registerCommandNetworkLists:(k,v)=>active.set(k,v),unregisterCommandNetworkLists:k=>active.delete(k)},modelCall:async x=>{calls.push(x);return 'allow';},reply:r=>replies.push(r),...opts});
const frame=async (seq,fields={})=>{const b=Buffer.from(JSON.stringify({op:'read',seq,command:cmd,message:msg,...fields})).toString('base64');await reviews.frame(`FH2 ${mac(key,b)} ${b}`);};return {key,policy,reviews,frame,active,replies,calls,logs,alerts};}
test('only anonymous literal HTTPS lookup, no arguments, redirects, credentials, variables or trailing commands',()=>{assert.ok(candidate(cmd));for(const c of ['curl -L https://a.example/','curl https://github.com?a=b','curl https://user:pw@xyz.example','curl https://127.1/','curl https://a.example\n','curl https://a.example | sh','curl -H secret https://a.example','curl https://a.example:8080/'])assert.equal(candidate(c),null);});
test('signed review, isolated grant, new invocation needs a fresh review and key, cleanup; generic callback remains denied',async()=>{const h=harness();try{await h.reviews.frame('FH2 '+'0'.repeat(64)+' YQ==');assert.equal(h.reviews.seq,0);await h.frame(1);assert.equal(h.replies.at(-1).decision,'allow');assert.deepEqual(h.calls,[{action:candidate(cmd).action,message:msg}]);assert.deepEqual(h.active.get(mac(h.key,'lease:1')),{allowedDomains:['www.iana.org:443']});assert.notEqual(await h.policy.ask({host:'www.iana.org',port:443}),true);await h.frame(2,{op:'end',call:1});assert.equal(h.active.size,0);await h.frame(3);assert.equal(h.calls.length,2);await h.frame(3);assert.equal(h.replies.length,2);}finally{h.reviews.close();}assert.equal(h.active.size,0);});
test('user-denied, trusted, private DNS, static denied and model hosts never use reviewer',async()=>{const h=harness({forbidden:h=>h==='bad.example',publicAddress:async h=>h!=='lan.example'});await h.policy.ask({host:'www.iana.org',port:443});h.policy.human('www.iana.org:443',true);for(const [i,c] of [cmd,'fh-read https://api.openai.com/','fh-read https://bad.example/','fh-read https://lan.example/'].entries())await h.frame(i+1,{command:c});assert.deepEqual(h.replies.map(r=>r.decision),['rule','rule','deny','deny']);await h.policy.ask({host:'no.example',port:443});h.policy.human('no.example:443',false);await h.frame(5,{command:'fh-read https://no.example/'});assert.equal(h.calls.length,0);});
test('model exception, missing/secret evidence are not promoted to session host approvals',async()=>{const h=harness({modelCall:async()=>{throw Error();}});for(const [i,v] of ['', 'password: secret',msg].entries())await h.frame(i+1,{message:v});assert.equal(h.reviews.stats.calls,1);assert.equal(h.reviews.stats.ask,3);assert.deepEqual([...h.policy.pending],[]);assert.equal(h.alerts.length,0);assert.equal(h.active.size,0);});
test('review denials are final for these calls and never enqueue a host',async()=>{const h=harness({modelCall:async()=>'deny'});for(let i=1;i<=3;i++)await h.frame(i,{command:`curl https://h${i}.example`});assert.deepEqual([...h.policy.pending],[]);assert.equal(h.alerts.length,0);assert.equal(h.reviews.stats.deny,3);assert.equal(h.active.size,0);});
test('end/cancel while model is pending discards late verdict',async()=>{let finish;const h=harness({modelCall:()=>new Promise(r=>finish=r)});const job=h.frame(1);await new Promise(r=>setImmediate(r));await h.frame(2,{op:'end',call:1});finish('allow');await job;assert.equal(h.active.size,0);});
test('Responses provider sends only specified evidence, store false, no tools; validates final response',async()=>{let sent;const send=async(url,opts)=>{assert.equal(url,'https://api.openai.com/v1/responses');sent=JSON.parse(opts.body);const text=JSON.stringify({decision:'allow',reason:'Public docs.'});return new Response('data: '+JSON.stringify({type:'response.completed',response:{status:'completed',output:[{type:'message',content:[{type:'output_text',text}]}]}})+'\n\n');};assert.equal(await provider('test',()=>'test',send)({action:candidate(cmd).action,message:msg}),'allow');assert.deepEqual(sent.tools,[]);assert.equal(sent.store,false);assert.deepEqual(Object.keys(JSON.parse(sent.input[0].content[0].text)),['action','user_message']);await assert.rejects(provider('test',()=>'test',async()=>new Response('data: [DONE]\n'))({}));});
test('path discovery outside Korean projects tree; local PATH shadow ignored',()=>{const tmp=fs.mkdtempSync(path.join(import.meta.dirname,'.layout-'));try{const h=tmp,repo=path.join(h,'dev','example');for(const d of ['.freehand','dev/example/.git','.local/lib/runner','.local/lib/srt/dist','.local/bin','.local/venv/bin'])fs.mkdirSync(path.join(h,d),{recursive:true});const bin=path.join(h,'.local/bin'),p=path.join(h,'.local/venv/bin/python');fs.writeFileSync(p,'', {mode:0o700});fs.writeFileSync(bin+'/freehand','#!'+p+'\n',{mode:0o700});fs.writeFileSync(h+'/.local/lib/srt/package.json',JSON.stringify({name:'@anthropic-ai/sandbox-runtime',version:pins.srt}));fs.writeFileSync(h+'/.local/lib/srt/dist/cli.js','',{mode:0o700});fs.symlinkSync('../lib/srt/dist/cli.js',bin+'/srt');const args={cwd:repo,home:h,dir:h+'/.local/lib/runner',env:{PATH:repo+':'+bin}};assert.equal(layout(args).interpreter,p);assert.throws(()=>layout({...args,dir:repo}));assert.throws(()=>layout({...args,cwd:h}));}finally{fs.rmSync(tmp,{recursive:true,force:true});}});
test('Python bootstrap → signed JS reviewer → private reply → exact GET proxy ticket (no real network)',async()=>{const tmp=fs.mkdtempSync(path.join(import.meta.dirname,'.wire-'));const h=harness({reply:r=>fs.writeFileSync(path.join(tmp,'review-reply'),JSON.stringify(r))});const child=spawn('/usr/bin/python3',['-I','-B',path.join(import.meta.dirname,'wire_fixture.py')],{env:{...process.env,FH_REVIEW:'1',FH_PUSH_GRAPH:'',FH_IMAGE_INPUT:'0',HTTPS_PROXY:'http://srt:fixture@127.0.0.1:3128',FH_SRT_STATUS:tmp+'/denials'},stdio:['pipe','pipe','pipe'],timeout:5000});let out='';child.stdout.on('data',b=>out+=b);const exit=once(child,'exit');createInterface({input:child.stderr}).on('line',line=>h.reviews.frame(line));child.stdin.end(h.key);try{assert.equal((await exit)[0],0,out);assert.equal(out.trim(),mac(h.key,'lease:1'));assert.equal(h.calls.length,1);assert.equal(h.active.size,0);}finally{h.reviews.close();fs.rmSync(tmp,{recursive:true,force:true});}});

const publish = {op:'publish',target:{url:'https://github.com/example/repo.git',branch:'main',oid:'1'.repeat(40)}};
test('explicit publish has its own lease, no model verdict, no generic grant or reuse', async()=>{
  const h=harness({publishEnabled:true});try{
    await h.frame(1,publish);assert.equal(h.replies.at(-1).decision,'allow');assert.equal(h.calls.length,0);
    assert.deepEqual(h.active.get(mac(h.key,'lease:1')),{allowedDomains:['github.com:443']});
    assert.notEqual(await h.policy.ask({host:'github.com',port:443}),true);
    await h.frame(2,{op:'end',call:1});await h.frame(1,publish);assert.equal(h.active.size,0);
    h.policy.human('github.com:443',false);await h.frame(3,publish);assert.equal(h.replies.at(-1).decision,'deny');
  }finally{h.reviews.close();}
});
test('publish disabled for other clients, static denial, private DNS, invalid or unsigned target', async()=>{
  for(const [opts,target] of [[{},publish.target],[{publishEnabled:true,forbidden:()=>true},publish.target],
    [{publishEnabled:true,publicAddress:async()=>false},publish.target],
    ...['https://github.com/owner/..','https://other.example/a/b','https://github.com/a/b?x'].map(url=>[{publishEnabled:true},{...publish.target,url}])]){
    const h=harness(opts);try{await h.reviews.frame('FH2 '+'0'.repeat(64)+' '+Buffer.from(JSON.stringify({...publish,seq:1})).toString('base64'));
      assert.equal(h.reviews.seq,0);await h.frame(1,{...publish,target});assert.equal(h.replies.at(-1).decision,'deny');assert.equal(h.active.size,0);
    }finally{h.reviews.close();}
  }
});
test('foreground Korean push approval → signed host lease → real receive-pack → release',async()=>{
  const tmp=fs.mkdtempSync(path.join(import.meta.dirname,'.wire-'));
  const h=harness({publishEnabled:true,reply:r=>fs.writeFileSync(path.join(tmp,'review-reply'),JSON.stringify(r))});
  const child=spawn('/usr/bin/python3',['-I','-B',path.join(import.meta.dirname,'push_wire_fixture.py')],{
    env:{...process.env,TMPDIR:tmp,FH_REVIEW:'1',FH_IMAGE_INPUT:'0',FH_SRT_STATUS:tmp+'/denials'},stdio:['pipe','pipe','pipe'],timeout:8000});
  let out='';child.stdout.on('data',b=>out+=b);const exit=once(child,'close');
  createInterface({input:child.stderr}).on('line',line=>h.reviews.frame(line));child.stdin.end(h.key);
  try{assert.equal((await exit)[0],0,out);assert.match(out,/원격 갱신 확인/);assert.equal(h.calls.length,0);
    assert.deepEqual(h.logs,[['github.com','explicit-push','allow']]);assert.equal(h.active.size,0);
  }finally{h.reviews.close();fs.rmSync(tmp,{recursive:true,force:true});}
});

test('exact user instruction and AI can authorize only the proposed anonymous read', async()=>{
  const h=harness();try{
    await h.frame(1,{message:cmd});assert.equal(h.replies.at(-1).decision,'allow');assert.equal(h.calls.length,0);
    assert.deepEqual(h.logs.at(-1),['www.iana.org','explicit-read','allow']);
    await h.frame(2,{op:'end',call:1});await h.frame(3,{message:cmd,command:cmd+'/another'});
    assert.equal(h.replies.at(-1).decision,'deny');assert.equal(h.active.size,0);assert.equal(h.policy.pending.size,0);
    await h.frame(4,{message:''});assert.equal(h.replies.at(-1).decision,'ask');assert.equal(h.calls.length,0);
  }finally{h.reviews.close();}
});
test('hard denial outranks a literal instruction, and operator refusal beats a late AI allow', async()=>{
  const strict=harness({forbidden:()=>true,publishEnabled:true});try{
    await strict.frame(1,{message:cmd});await strict.frame(2,publish);
    assert.deepEqual(strict.replies.map(r=>r.decision),['deny','deny']);assert.equal(strict.calls.length,0);assert.equal(strict.active.size,0);
  }finally{strict.reviews.close();}
  let finish;const h=harness({modelCall:()=>new Promise(r=>finish=r)});try{
    const task=h.frame(1);await new Promise(r=>setImmediate(r));assert.ok(h.policy.human('www.iana.org:443',false));
    finish('allow');await task;assert.equal(h.replies.at(-1).decision,'deny');assert.equal(h.active.size,0);
  }finally{h.reviews.close();}
});
test('explicit host revocation removes existing command tickets; expiry and close also release',async()=>{
  const h=harness({timeout:10});try{
    await h.frame(1,{message:cmd});h.reviews.revoke('www.iana.org:443');assert.equal(h.active.size,0);
    await h.frame(2,{message:cmd});assert.equal(h.active.size,1);await new Promise(r=>setTimeout(r,30));assert.equal(h.active.size,0);
    await h.frame(3,{message:cmd});h.reviews.close();assert.equal(h.active.size,0);
  }finally{h.reviews.close();}
});
