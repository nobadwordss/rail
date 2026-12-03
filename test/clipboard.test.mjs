import test from 'node:test';
import assert from 'node:assert/strict';
import {createHmac,randomBytes} from 'node:crypto';
import {clipboardReader,clipboardChannel,MAX_IMAGE} from '../src/clipboard.mjs';

const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9WHNfaEAAAAASUVORK5CYII=','base64');
const local={WAYLAND_DISPLAY:'wayland-1',XDG_RUNTIME_DIR:'/run/user/1000',FH_REVIEW_API_KEY:'unused',PATH:'/untrusted'};

test('bounded PNG only, trusted host executable, no inherited shell or secret environment',async()=>{
  const opts=[];
  for(const [raw,error,status] of [[png,null,0],[Buffer.from('not png'),null,3],[null,Error(),3],[null,{code:'ERR_CHILD_PROCESS_STDIO_MAXBUFFER'},4]]){
    const read=clipboardReader(local,(name)=>{assert.equal(name,'wl-paste');return '/usr/bin/wl-paste';},(bin,args,opt,end)=>{
      assert.equal(bin,'/usr/bin/wl-paste');assert.deepEqual(args,['--no-newline','--type','image/png']);opts.push(opt);end(error,raw);return {};
    });const result=await read(new AbortController().signal);assert.equal(result.status,status);if(status===0)assert.deepEqual(result.bytes,png);
  }
  for(const o of opts){assert.deepEqual(Object.keys(o.env).sort(),['PATH','WAYLAND_DISPLAY','XDG_RUNTIME_DIR']);assert.ok(!o.env.PATH.includes('/untrusted'));assert.equal(o.maxBuffer,MAX_IMAGE);assert.equal(o.cwd,'/');assert.ok(o.timeout>0);}
});
test('no host desktop read when headless, remote, multiplexed or missing helper',async()=>{
  for(const e of [{},...['SSH_CONNECTION','SSH_CLIENT','SSH_TTY','TMUX','STY'].map(k=>({...local,[k]:'yes'}))]){
    assert.equal((await clipboardReader(e,()=>assert.fail('unexpected tool lookup'))()).status,1);
  }
  assert.equal((await clipboardReader(local,()=>null)()).status,2);
});
test('desktop read needs a fresh outer key AND one authenticated TUI request; expires, never replays',async()=>{
  const key=randomBytes(32);let calls=0,now=0;const replies=[];
  const c=clipboardChannel({key,clock:()=>now,read:async()=>{calls++;return {status:0,bytes:png};},reply:b=>replies.push(b)});
  const req=i=>`FH-IMAGE ${i} ${createHmac('sha256',key).update('image:'+i).digest('hex')}`;
  await c.frame(req(1));assert.equal(calls,0);assert.equal(replies.at(-1)[4],5);
  c.gesture(1);await c.frame(`FH-IMAGE 2 ${'0'.repeat(64)}`);assert.equal(calls,0);
  await c.frame(req(2));assert.equal(calls,1);const b=replies.at(-1);assert.equal(b.readUInt32BE(0),2);assert.equal(b[4],0);assert.equal(b.readUInt32BE(5),png.length);assert.deepEqual(b.subarray(9),png);
  c.gesture(1);await c.frame(req(2));now+=1801;await c.frame(req(3));assert.equal(calls,1);
  c.gesture(2);await c.frame(req(4));await c.frame(req(5));await c.frame(req(6));assert.equal(calls,3);
  c.close();c.gesture(1);await c.frame(req(7));assert.equal(calls,3);
});
test('closing a run cancels a pending host reader and suppresses its reply',async()=>{
  const key=randomBytes(32);let signal;const c=clipboardChannel({key,read:s=>new Promise(done=>{signal=s;s.addEventListener('abort',()=>done({status:3}));}),reply:()=>assert.fail()});
  c.gesture(1);const job=c.frame(`FH-IMAGE 1 ${createHmac('sha256',key).update('image:1').digest('hex')}`);c.close();await job;assert.equal(signal.aborted,true);
});
