import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import {homedir} from 'node:os';import {pathToFileURL} from 'node:url';
import pins from '../src/upstream-versions.json' with {type:'json'};
import {privateNets} from '../src/policy.mjs';
const pkg=path.join(homedir(),'.local/lib/node_modules/@anthropic-ai/sandbox-runtime');
test('installed SRT direct dial rejects private-only and filters mixed DNS answers without second lookup',{skip:!fs.existsSync(pkg)},async()=>{
  assert.equal(JSON.parse(fs.readFileSync(path.join(pkg,'package.json'))).version,pins.srt);
  const {createResolvedAddressGuard:g}=await import(pathToFileURL(path.join(pkg,'dist/sandbox/resolved-address-guard.js')));
  let answers,lookups=0;
  const lookup=g({deniedResolvedAddresses:privateNets,localAddresses:()=>[],resolve:(_h,_opt,cb)=>{lookups++;cb(null,answers);}}).lookupFor(443);
  const dial=()=>new Promise((yes,no)=>lookup('fixture.example',{all:true},(e,a)=>e?no(e):yes(a)));
  for(const address of ['127.0.0.1','::1','::ffff:192.168.1.1','169.254.1.2','fc00::1','10.2.3.4','172.17.0.1','100.64.2.1']){answers=[{address,family:address.includes(':')?6:4}];await assert.rejects(dial(),{code:'ERR_SRT_RESOLVED_ADDRESS_DENIED'});}
  answers.push({address:'1.1.1.1',family:4});assert.deepEqual(await dial(),[answers[1]]);assert.equal(lookups,9);
});

test('pre-review boundary uses installed SRT rules, including strict allowlist and deny precedence',{skip:!fs.existsSync(pkg)},async()=>{
  const {reviewBoundaries}=await import('../src/srt-network.mjs');
  const rules={allowedDomains:['docs.example:443','bad.example:443'],deniedDomains:['bad.example:443'],deniedResolvedAddresses:privateNets};
  for(const strictAllowlist of [false,true]){
    const guard=await reviewBoundaries(pkg,{...rules,strictAllowlist});
    assert.equal(guard.forbidden('docs.example'),false);assert.equal(guard.forbidden('bad.example'),true);
    assert.equal(guard.forbidden('other.example'),strictAllowlist);
  }
});
