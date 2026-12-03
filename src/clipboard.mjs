// Only the trusted outer PTY can grant a gesture. Only the pinned TUI's existing
// Ctrl+V handler can consume it. Never read text, ask the child for a path, open a
// display inside SRT, or place the image in a temporary file.
import {createHmac,timingSafeEqual} from 'node:crypto';
import {performance} from 'node:perf_hooks';
import {execFile} from 'node:child_process';
import {systemTool,systemPath} from './linux.mjs';

export const MAX_IMAGE=4_000_000;
const magic=Buffer.from('89504e470d0a1a0a','hex');
export function clipboardReader(env,tool=systemTool,exec=execFile){
  // A remote or shared terminal does not imply consent from the PC's desktop.
  if(env.SSH_CONNECTION||env.SSH_CLIENT||env.SSH_TTY||env.TMUX||env.STY||!env.WAYLAND_DISPLAY||!env.XDG_RUNTIME_DIR)
    return async()=>({status:1});
  const bin=tool('wl-paste',true);
  if(!bin)return async()=>({status:2});
  const desktop={PATH:systemPath,WAYLAND_DISPLAY:env.WAYLAND_DISPLAY,XDG_RUNTIME_DIR:env.XDG_RUNTIME_DIR};
  return signal=>new Promise(resolve=>{
    // Request only PNG. In particular, never probe/fall back to clipboard text.
    const cp=exec(bin,['--no-newline','--type','image/png'],{env:desktop,cwd:'/',encoding:'buffer',
      timeout:2200,killSignal:'SIGKILL',maxBuffer:MAX_IMAGE,signal},(err,out)=>{
      if(err?.code==='ERR_CHILD_PROCESS_STDIO_MAXBUFFER')return resolve({status:4});
      if(err||!out?.length||!out.subarray(0,8).equals(magic))return resolve({status:3});
      resolve(out.length<=MAX_IMAGE?{status:0,bytes:out}:{status:4});
    });
    cp.stdin?.end();
  });
}

export function clipboardChannel({key,read,reply,clock=()=>performance.now()}){
  let permits=[],busy=false,closed=false,last=0;
  const abort=new AbortController();
  function send(seq,status,bytes=Buffer.alloc(0)){
    if(closed)return;
    const header=Buffer.alloc(9); header.writeUInt32BE(seq);header[4]=status;header.writeUInt32BE(bytes.length,5);
    reply(Buffer.concat([header,bytes]));
  }
  return {
    gesture(count){const now=clock();permits=permits.filter(t=>t>=now);for(let i=0;i<Math.min(count,4);i++)permits.push(now+1800);permits=permits.slice(-4);},
    async frame(line){
      const m=/^FH-IMAGE ([1-9]\d{0,9}) ([a-f0-9]{64})$/.exec(line);if(!m||closed)return;
      const seq=Number(m[1]);if(seq<=last||seq>0xffffffff||!timingSafeEqual(Buffer.from(m[2],'hex'),createHmac('sha256',key).update('image:'+m[1]).digest()))return;
      last=seq;permits=permits.filter(t=>t>=clock());
      if(!permits.length||busy){send(seq,5);return;}permits.shift();busy=true;
      try{const {status,bytes}=await read(abort.signal);send(seq,status,bytes);}finally{busy=false;}
    },
    close(){closed=true;permits=[];abort.abort();}
  };
}
