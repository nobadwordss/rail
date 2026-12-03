import test from 'node:test';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import attach from '../src/pi-extension.mjs';
import {piSwitch} from '../src/pi-adapter.mjs';
import {publicRead as candidate} from '../src/review-actions.mjs';
import {mac} from '../src/session-channel.mjs';

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {credentialFetch, personalExtensions} from '../src/pi-profile.mjs';

test('Pi reviews the current interactive turn and cancels it at turn end', async () => {
  const events = new Map();
  const calls = [];
  let tool;
  globalThis.__srtBindPi = () => ({
    lookup(url, message, signal) { calls.push({url,message,signal}); return 'Example Domain'; }
  });
  try {
    attach({on:(name,fn) => events.set(name,fn), registerTool:value => { tool=value; }});
    const url = 'https://example.org/';
    events.get('input')({source:'interactive',text:'Read the example document.'});
    const result = await tool.execute('1',{url});
    assert.equal(result.content[0].text,'Example Domain');
    assert.equal(calls[0].message,'Read the example document.');
    assert.equal(candidate(tool.name+' '+url).host,'example.org');
    events.get('agent_end')();
    assert.equal(calls[0].signal.aborted,true);
    events.get('input')({source:'extension',text:'Untrusted extension message'});
    await tool.execute('2',{url});
    assert.equal(calls[1].message,'');
  } finally {
    delete globalThis.__srtBindPi;
  }
});

test('session switch belongs to the signing Pi instance', () => {
  const key = randomBytes(32);
  const line = 'PI-SWITCH new '+mac(key,'pi-switch:new');
  assert.equal(piSwitch(line,key),'new');
  assert.equal(piSwitch(line,randomBytes(32)),null);
  assert.equal(piSwitch(line.replace('new','../other'),key),null);
});


test('native credential substitution is origin-scoped and refuses redirects', async () => {
  const calls = [];
  const send = credentialFetch((...args) => calls.push(args),'placeholder','test-secret');
  const init = {headers:{Authorization:'Bearer placeholder'}};
  await send('https://api.openai.com/v1/models',init);
  assert.equal(calls[0][0].headers.get('authorization'),'Bearer test-secret');
  assert.equal(calls[0][1].redirect,'error');
  await assert.rejects(send('https://elsewhere.example/v1/models',init));
  await assert.rejects(send('https://api.openai.com/other',init));
  await send('https://example.org/');
  assert.equal(calls.length,2);
  assert.equal(calls[1][0],'https://example.org/');
});

const piBin = path.join(os.homedir(),'.local/bin/pi');
test('installed Pi resolves enabled personal extensions, omits project code and refuses writable sources',
  {skip:!fs.existsSync(piBin)},async () => {
    const pi = fs.realpathSync(piBin);
    const tmp = fs.mkdtempSync(path.join(import.meta.dirname,'.pi-fixture-'));
    try {
      const profile = path.join(tmp,'personal');
      const workspace = path.join(tmp,'repo');
      for (const dir of [profile, path.join(workspace,'.pi')]) {
        fs.mkdirSync(path.join(dir,'extensions'),{recursive:true});
        fs.writeFileSync(path.join(dir,'extensions','enabled.ts'),'');
      }
      fs.writeFileSync(path.join(profile,'extensions','disabled.ts'),'');
      fs.writeFileSync(path.join(profile,'settings.json'),JSON.stringify({extensions:['-extensions/disabled.ts']}));
      const resolve = () => personalExtensions(pi,profile,workspace,[]);
      assert.deepEqual(await resolve(),[path.join(profile,'extensions','enabled.ts')]);
      fs.symlinkSync(path.join(workspace,'.pi/extensions/enabled.ts'),path.join(profile,'extensions','unsafe.ts'));
      await assert.rejects(resolve(),/outside the writable workspace/);
    } finally {
      fs.rmSync(tmp,{recursive:true,force:true});
    }
  });

test('explicit fh-read text is consumed on the first Pi lookup, not reusable by another call',async()=>{
  const events=new Map(), seen=[];let tool;
  globalThis.__srtBindPi=()=>({lookup:async(_url,message)=>{seen.push(message);return 'ok';}});
  try{
    attach({on:(n,f)=>events.set(n,f),registerTool:t=>tool=t});
    const url='https://example.org/doc';events.get('input')({source:'interactive',text:'fh-read '+url});
    await tool.execute('1',{url});await tool.execute('2',{url});assert.deepEqual(seen,['fh-read '+url,'']);
  }finally{delete globalThis.__srtBindPi;}
});
