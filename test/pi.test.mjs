import test from 'node:test';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import attach from '../src/pi-extension.mjs';
import {piSwitch} from '../src/pi-adapter.mjs';
import {candidate, mac} from '../src/review.mjs';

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
