#!/usr/bin/node
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import net from 'node:net';
import {randomBytes} from 'node:crypto';
import {Reviews,provider,tokenSource} from './review.mjs';
import {readControlFrames, resumeSelection} from './session-channel.mjs';
import {spawn,execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {freehandPlan,freehandTarget} from './freehand-plan.mjs';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createInterface} from 'node:readline';
import {once} from 'node:events';
import {config,checkParent,childEnv,masks} from './config.mjs';
import {systemTool, systemPath, runtimeRoot} from './linux.mjs';
import {preparePi, piSwitch} from './pi-adapter.mjs';
import {layout} from './layout.mjs';
import {clipboardChannel,clipboardReader} from './clipboard.mjs';
import {Policy,endpoint} from './policy.mjs';

const dir=path.dirname(fileURLToPath(import.meta.url)), home=os.homedir(), uid=process.getuid();
const root=runtimeRoot(home,uid,process.env.XDG_RUNTIME_DIR), hub=path.join(root,'freehand-srt');
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const quote=s=>`'${s.replaceAll("'", "'\\''")}'`;
function owned(p){const s=fs.lstatSync(p); if(!s.isDirectory() || s.uid!==uid || (s.mode&0o077)) throw Error('Unsafe runtime directory: '+p);}
function trustedList(){
  const f=path.join(home,'.config/freehand-srt/trusted.json'); if(!fs.existsSync(f)) return [];
  const list=read(f); if(!Array.isArray(list) || list.length>1024) throw Error('Invalid trusted.json');
  return list.map(k=>{const [host,port,...extra]=typeof k==='string'?k.split(':'):[];
    const e=endpoint(host,Number(port)); if(!e||extra.length||e.key!==k) throw Error('Expected exact canonical host:port in trusted.json'); return k;});
}
async function control(args){
  const [op,id,key,...extra]=args;
  if(!/^(pending|allow|deny|stats)$/.test(op)||!/^run-[A-Za-z0-9]{6}$/.test(id??'')||extra.length||((op==='pending'||op==='stats')!==(!key))) throw Error('Usage: pending RUN | allow RUN host:port | deny RUN host:port');
  owned(root); owned(hub); owned(path.join(hub,id)); const sock=net.createConnection(path.join(hub,id,'admin.sock'));
  sock.setTimeout(3000,()=>sock.destroy(Error('admin timeout')));
  sock.on('data',d=>process.stdout.write(d)); await once(sock,'connect'); sock.write(JSON.stringify({op,key})+'\n'); await once(sock,'close');
}
function adminServer(policy,metrics) {
  return net.createServer(sock=>{
    sock.on('error',()=>{}); sock.setTimeout(3000,()=>sock.destroy()); let buf=''; sock.on('data',chunk=>{
      buf+=chunk; if(buf.length>1024)return sock.destroy(); if(!buf.includes('\n'))return;
      try {const {op,key}=JSON.parse(buf.trim());
        if(op==='stats')sock.end(JSON.stringify(metrics())+'\n');
        else if(op==='pending')sock.end([...policy.pending].join('\n')+'\n');
        else if(['allow','deny'].includes(op)&&policy.human(key,op==='allow'))sock.end('Applied to next request.\n');
        else sock.end('No such pending decision.\n');
      }catch{sock.destroy();}
    });
  });
}
async function launch(args,hostEnv){
  checkParent(hostEnv); // Never remove an upstream policy or start a host proxy from inside an outer sandbox.
  if(process.platform!=='linux'||uid===0)throw Error('Requires a non-root Linux user');
  const piMode = args[0] === 'pi';
  if (piMode) args = args.slice(1);
  let model = piMode ? 'gpt-6.2-sol' : undefined;
  if(args[0]==='--review'){
    model=args[1];if(typeof model!=='string'|| !/^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(model))throw Error('Expected --review MODEL [--resume SESSION]');
    args=args.slice(2);
  }
  let piArgs = [];
  if (piMode) {
    piArgs = args;
    const picker = args.length === 1 && ['--continue','--resume','-c','-r'].includes(args[0]);
    const selected = args.length === 2 && args[0] === '--session' && /^[0-9a-f-]{36}$/.test(args[1]);
    if (args.length && !picker && !selected) throw Error('Usage: srt pi [--review MODEL] [--continue | --resume | --session UUID]');
    args = [];
  }
  const requestedModel=model;
  const doctor=args.length===1&&args[0]==='doctor';
  if(!doctor && args.length && !(args.length===2&&args[0]==='--resume'&&/^\d{8}-\d{6}-[a-f0-9]+$/.test(args[1])))throw Error('Usage: launch.mjs [--resume SESSION | doctor]');
  if(!doctor&&(!process.stdin.isTTY||!process.stdout.isTTY))throw Error('An interactive terminal is required');
  const {cwd,pkg,interpreter,entry,pi,safe:outside}=layout({cwd:process.cwd(),home,dir,env:hostEnv,agent:piMode?'pi':'freehand'});
  if(cwd.startsWith(root+'/'))throw Error('The runtime directory cannot be a workspace');
  outside(root);outside(hub); outside(path.join(home,'.config/freehand-srt'));outside(path.join(home,'.srt-settings.json'));
  if(args[0]==='--resume' && read(path.join(home,'.freehand/sessions',args[1],'session.json')).cwd!==cwd)throw Error('Resume only in the original repository');
  const profilePath = hostEnv.PI_CODING_AGENT_DIR || '~/.pi/agent';
  const agentDir = path.resolve(profilePath.replace(/^~(?=\/|$)/,() => home));
  if (piMode) {
    outside(agentDir);
    if (fs.existsSync(agentDir)) outside(fs.realpathSync(agentDir));
  }
  const protectedPaths=masks(home,root,piMode ? ['.freehand',path.relative(home,path.join(agentDir,'auth.json'))] : []);
  let base;
  try {
    base = read(path.join(home, '.srt-settings.json'));
  } catch (error) {
    if (error.code !== 'ENOENT' || fs.lstatSync(path.join(home,'.srt-settings.json'),{throwIfNoEntry:false})) throw error;
    base = read(path.join(dir, 'default-settings.json'));
  }
  const cfg=config(base,home,protectedPaths);
  const trusted=trustedList();
  if(model&&doctor)throw Error('Run doctor without --review');
  const notify = systemTool('notify-send', true);
  const bash = systemTool('bash');
  const shell = systemTool('sh');
  const notifyEnv={PATH:systemPath,HOME:home,XDG_RUNTIME_DIR:root,DBUS_SESSION_BUS_ADDRESS:`unix:path=${root}/bus`};
  process.umask(0o077); owned(root);fs.mkdirSync(hub,{recursive:true,mode:0o700});owned(hub);
  const run=fs.mkdtempSync(path.join(hub,'run-')),id=path.basename(run),status=path.join(run,'denials');
  let selected,manager,server,child,unsubscribe,reviews,images,notices=0,stopping=false;
  function stop(){stopping=true;child?.kill('SIGTERM');}
  const signals=['SIGHUP','SIGTERM','SIGINT']; for(const s of signals)process.on(s,stop);
  try {
    // Keep the supervisor and all helper children free of ambient credentials or shell initializers.
    const safe=childEnv(hostEnv,home,status); for(const k of Object.keys(process.env))delete process.env[k]; Object.assign(process.env,safe);
    safe.SHELL=bash; safe.FH_SH=shell; safe.FH_GIT=systemTool('git');
    process.env.PATH=systemPath;
    const mod=await import(pathToFileURL(path.join(pkg,'dist/index.js'))); manager=mod.SandboxManager;
    if(manager.askCallbackDenyReason!==true)throw Error('Reasoned denial unavailable');
    const deps=manager.checkDependencies(); if(deps.errors.length||deps.warnings.length)throw Error([...deps.errors,...deps.warnings].join('; '));
    const tail=[];fs.writeFileSync(status,'No recorded rule denial.\n',{mode:0o600});
    const report=(key,reason)=>{const line=`${key}: ${reason}`;if(tail.at(-1)!==line){tail.push(line);if(tail.length>8)tail.shift();fs.writeFileSync(status,tail.join('\n')+'\n');}};
    const log=path.join(run,'audit.jsonl'); let bytes=0;
    const audit=(host,stage,result)=>{const line=JSON.stringify({host,stage,result})+'\n';if(bytes>262144){fs.truncateSync(log);bytes=0;}fs.appendFileSync(log,line,{mode:0o600});bytes+=Buffer.byteLength(line);};
    const policy=new Policy({trusted,audit,report,
      notice:()=>{notices++; console.error(`Pending network approval: freehand-srt pending ${id}`); if(!notify)return;const n=spawn(notify,['FreeHand 네트워크 승인',`다른 터미널: pending ${id}`],{env:notifyEnv,stdio:'ignore',timeout:2500});n.on('error',()=>{});}
    });
    const piTarget = piMode ? preparePi({home, cwd, dir, run, pi, cfg, safe, args:piArgs, agentDir, apiKey:Boolean(hostEnv.FH_REVIEW_API_KEY)}) : null;
    // No session-attributed grant during discovery, or at any point in basic mode.
    let channel=piMode;
    await manager.initialize(mod.SandboxRuntimeConfigSchema.parse(cfg),async dest=>{
      if(channel)return policy.ask(dest);
      const reason='Base SRT mode: additional network grants are disabled.';
      report(endpoint(dest.host,dest.port)?.key ?? 'blocked',reason);return {allow:false,reason};
    });
    let plan;
    if(!piMode){
      const probe=[interpreter,'-I','-B',path.join(dir,'freehand_compat.py')].map(quote).join(' ');
      const wrappedProbe=await manager.wrapWithSandbox(probe,bash);
      if(stopping||manager.getLinuxGlobPatternWarnings().length)throw Error('Interrupted or unsupported mask');
      let version;
      try{const {stdout}=await promisify(execFile)(shell,['-c',wrappedProbe],{env:safe,timeout:8000,maxBuffer:8192});version=stdout.trim();}
      catch{throw Error('Cannot inspect FreeHand metadata inside SRT. No session started.');}
      manager.cleanupAfterCommand();
      if(stopping)throw Error('Interrupted during compatibility check');
      plan=freehandPlan(version,Boolean(model));
      channel=!doctor && plan.channel;
      safe.FH_FREEHAND_VERSION=version;
      if(!plan.review)model=undefined;
      console.error(`FreeHand ${version}: ${channel?'reviewed session':doctor?'doctor':'base SRT (no session grants)'}; clipboard=${!doctor&&plan.clipboard}, review=${!doctor&&plan.review}, push=${!doctor&&plan.push}, undo adapters=${plan.undo.join(',')||'none'}`);
      if(!plan.channel&&!plan.undo.length)console.error('Using stock FreeHand; native /undo is unverified. Avoid using it on nested checkouts.');
    }
    if(channel)safe.FH_SESSION_CHANNEL='1';
    if(!doctor&&plan?.clipboard)safe.FH_IMAGE_INPUT='1';
    if(model)safe.FH_REVIEW='1';
    if(!doctor&&plan?.push){
      // Read-only to the sandbox. Local graph queries must never execute using
      // mutable project Git config, replace refs, grafts or hooks.
      safe.FH_PUSH_GRAPH=path.join(run,'push-graph.git');
      for(const sub of ['objects','refs'])fs.mkdirSync(path.join(safe.FH_PUSH_GRAPH,sub),{recursive:true});
      fs.writeFileSync(path.join(safe.FH_PUSH_GRAPH,'HEAD'),'ref: refs/heads/unborn\n');
    }
    const token=model?tokenSource(home,hostEnv.FH_REVIEW_API_KEY):null;
    if(channel){
      server=adminServer(policy,()=>({...reviews?.summary(),totalHumanNotices:notices}));server.listen(path.join(run,'admin.sock'));await once(server,'listening');
    }
    // Private DNS answers are denied AFTER ask() returns. Record only normalized destinations,
    // never arbitrary event text, URLs, command attribution, or request payloads.
    unsubscribe=manager.getSandboxViolationStore().subscribe(events=>{
      const m=/^deny network-outbound ([a-z0-9.-]+):(\d+) \(resolved to [^()]+\)$/i.exec(events.at(-1)?.line??'');
      if(m){const e=endpoint(m[1],Number(m[2]));if(e){report(e.key,'Resolved address blocked. Private and local services are not allowed.');audit(e.host,'rule','deny');}}
    });
    const key=channel?randomBytes(32):null;
    if(model||plan?.push){
      const {matchesDomainPatternWithPort:match}=await import(pathToFileURL(path.join(pkg,'dist/sandbox/domain-pattern.js')));
      const forbidden=host=>cfg.network.deniedDomains.some(p=>match(host,443,p));
      if(model && forbidden('api.openai.com'))throw Error('Base policy denies the review service');
      const {createResolvedAddressGuard}=await import(pathToFileURL(path.join(pkg,'dist/sandbox/resolved-address-guard.js')));
      const lookup=createResolvedAddressGuard(cfg.network).lookupFor(443);
      const publicAddress=host=>new Promise(resolve=>{const t=setTimeout(()=>resolve(false),1800);lookup(host,{all:true},(err,ips)=>{clearTimeout(t);resolve(!err&&ips?.length>0);});});
      reviews=new Reviews({key,policy,manager,forbidden,publicAddress,publishEnabled:Boolean(plan?.push),modelCall:model?provider(model,token):null,reply:value=>{
        const f=path.join(run,'review-reply');fs.writeFileSync(f+'.new',JSON.stringify(value));fs.renameSync(f+'.new',f);
      }});
    }
    const checks=protectedPaths.map(p=>[p,fs.statSync(p).isDirectory()?'dir':'file']);
    const python = piMode ? systemTool('python3') : interpreter;
    const target = piTarget ?? freehandTarget(plan,{interpreter,entry,dir},args);
    const cmd=[python,'-I','-B',path.join(dir,'check.py'),JSON.stringify(checks),
               piMode?'pi':doctor?'doctor':'run',...target].map(quote).join(' ');
    const wrapped=await manager.wrapWithSandbox(cmd,bash);
    if(stopping || manager.getLinuxGlobPatternWarnings().length)throw Error('Interrupted or unsupported mask; refusing to start');
    if(doctor){
      child=spawn(shell,['-c',wrapped],{env:safe,stdio:['ignore','inherit','inherit']});
    }else if(!channel){
      // Keep terminal escape filtering, but no grant detector, control fd, key or admin socket.
      child=spawn(systemTool('python3'),['-I','-B',path.join(dir,'pty_bridge.py'),wrapped,'--basic'],{env:safe,stdio:'inherit'});
    }else{
      console.error(`${piMode?'Pi':'FreeHand'} network session: ${id}. Host terminal: node ${dir}/launch.mjs pending ${id}`);
      child=spawn(systemTool('python3'),['-I','-B',path.join(dir,'pty_bridge.py'),wrapped],{env:safe,stdio:['inherit','inherit','inherit','pipe','pipe','pipe','pipe']});
      const live=child;
      live.stdio[5].on('error', err=>{
        if(images && err.code==='EPIPE')images.close(); // paste failure need not kill a healthy TUI
        else stop();
      });
      if(piMode)live.stdio[5].end(Buffer.concat([key, Buffer.from(token())]));
      else {
        live.stdio[5].write(key);
        if(plan.clipboard)images=clipboardChannel({key,read:clipboardReader(hostEnv),reply:data=>live.stdio[5].write(data)});
      }
      readControlFrames(live.stdio[6], line => {
        const session = piMode ? piSwitch(line,key) : resumeSelection(line,key);
        if (session) selected = session;
        else if(images&&line.startsWith('FH-IMAGE '))images.frame(line).catch(stop);
        else reviews?.frame(line).catch(stop);
      });
      live.stdio[4].on('error',()=>stop());
      createInterface({input:live.stdio[3]}).on('line',line=>{
        try{
          const event=JSON.parse(line);
          if(Array.isArray(event)){for(const [host,port] of event)policy.grant(host,port);}
          else if(images&&Number.isInteger(event?.imageKeys)&&event.imageKeys>=1&&event.imageKeys<=4)images.gesture(event.imageKeys);
          else throw Error('Unknown terminal event');
          live.stdio[4].write('+');
        }catch{stop();}
      });
    }
    const [code]=await once(child,'close');
    if(code===75 && selected && !stopping && piMode) return ['pi','--review',model,...(selected==='new'?[]:['--session',selected])];
    if(code===75 && selected && !stopping)return [...(requestedModel?['--review',requestedModel]:[]),'--resume',selected];
    process.exitCode=code??1;
  } finally {
    images?.close();
    if(reviews){reviews.close();console.error('Network review totals:',JSON.stringify({...reviews.summary(),totalHumanNotices:notices}));}
    unsubscribe?.();child?.kill('SIGTERM'); if(server?.listening)await new Promise(resolve=>server.close(resolve));
    try {manager?.cleanupAfterCommand();await manager?.reset();} finally {fs.rmSync(run,{recursive:true,force:true}); for(const s of signals)process.off(s,stop);}
  }
}
try {const args=process.argv.slice(2);if(['pending','allow','deny','stats'].includes(args[0]))await control(args);else {
  const hostEnv={...process.env};
  let next=args;
  while(next)next=await launch(next,hostEnv);
}}catch(e){console.error(e.message);process.exitCode=1;}
