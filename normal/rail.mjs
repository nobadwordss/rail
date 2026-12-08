#!/usr/bin/env node
// Experimental, side-by-side launcher. Install from a trusted location, not the workspace being edited.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {publicTLS} from './policy.mjs';
import {admitWorkspace,protectedStores,selectWorkspace} from './paths.mjs';

const fail = message => { throw Error(message); };
const real = fs.realpathSync, under = (p,base) => p===base || p.startsWith(base+'/');
const literal = p => ({path:p,literal:true});
const join = path.join;
const sys = '/usr/local/bin:/usr/bin:/bin';
const help = 'Usage: rail-normal freehand [ARGS...] | doctor | run -- COMMAND [ARGS...]';
const signedOut='{}\n';
// Only Rail's synthetic, project-local store is readable. Real credentials are
// never copied in. FreeHand handles FileNotFoundError, not EACCES or empty JSON.
function checkSignedOutStore(root,state) {
  const {O_RDONLY,O_DIRECTORY,O_NOFOLLOW,O_NONBLOCK}=fs.constants;
  const fds=[];
  const open=(p,flags)=>{const fd=fs.openSync(p,flags);fds.push(fd);return fd;};
  try {
    const stateFd=open(state,O_RDONLY|O_DIRECTORY|O_NOFOLLOW);
    const profileFd=open(`/proc/self/fd/${stateFd}/.freehand`,O_RDONLY|O_DIRECTORY|O_NOFOLLOW);
    const dest=`/proc/self/fd/${profileFd}/auth.json`;
    const fd=open(dest,O_RDONLY|O_NOFOLLOW|O_NONBLOCK),st=fs.fstatSync(fd);
    if(!st.isFile()||st.uid!==process.getuid()||st.nlink!==1) fail('Unsafe project auth placeholder');
    if(st.size===0){
      // Migrate only the old empty sentinel. Atomic replacement in the pinned
      // profile never writes through an existing inode or a redirected parent.
      const tmp=fs.mkdtempSync(join(root,'.auth-init-'));
      try {const p=join(tmp,'empty.json');fs.writeFileSync(p,signedOut,{flag:'wx',mode:0o600});fs.renameSync(p,dest);}
      finally {fs.rmdirSync(tmp);}
    } else {
      const buf=Buffer.alloc(signedOut.length);
      if(st.size!==buf.length||fs.readSync(fd,buf,0,buf.length,0)!==buf.length||buf.toString()!==signedOut) fail('Unexpected project auth placeholder');
    }
  } finally {for (const fd of fds.reverse()) fs.closeSync(fd);}
}
function privateDir(p) {
  if (!fs.existsSync(p)) fs.mkdirSync(p,{mode:0o700});
  const st=fs.lstatSync(p);
  if (!st.isDirectory() || real(p)!==p || st.uid!==process.getuid() || (st.mode&0o077)) fail('Private directory required: '+p);
  return p;
}
function backend(home,cwd) {
  const roots=[join(home,'.local'),'/usr','/opt'];
  const trusted=p=>roots.some(r=>under(p,r)) && !under(p,cwd);
  function tool(name) {
    for (const dir of [join(home,'.local/bin'),...sys.split(':')]) {
      const p=join(dir,name); if (!fs.existsSync(p)) continue;
      const actual=real(p); if (!trusted(actual)) fail('Untrusted installation: '+name);
      return actual;
    }
    fail('Missing '+name+' in ~/.local/bin or system bin directories');
  }
  const pkg=path.dirname(path.dirname(tool('srt')));
  const meta=JSON.parse(fs.readFileSync(join(pkg,'package.json'),'utf8'));
  if (meta.name!=='@anthropic-ai/sandbox-runtime' || meta.version!=='0.0.83') fail('Install @anthropic-ai/sandbox-runtime@0.0.83');
  const entry=tool('freehand');
  const python=fs.readFileSync(entry,'utf8').split('\n',1)[0].match(/^#!(\/[^\r\n]*\/python(?:3(?:\.\d+)?)?)$/)?.[1];
  if (!python || !trusted(python) || !trusted(real(python))) fail('FreeHand requires a trusted Python console-script install');
  // Only complete, dedicated venvs may be re-exposed under a denied host home.
  const venv=path.dirname(path.dirname(python));
  if (under(venv,home) && (!fs.existsSync(join(venv,'pyvenv.cfg')) || !under(entry,join(venv,'bin')))) fail('Install FreeHand in a dedicated venv (e.g. uv tool install freehand-ai)');
  const runtime=path.dirname(path.dirname(real(python)));
  if (under(runtime,home) && !under(runtime,join(home,'.local/share/uv/python'))) fail('Unsupported user Python runtime');
  // uv's venv shebang can traverse a minor-version alias before reaching the
  // installed patch version. Keep the dedicated Python toolchain tree readable.
  return {pkg,entry,python,read:[venv,...(under(runtime,home)?[join(home,'.local/share/uv/python')]:[])].filter(p=>under(p,home))};
}
async function main(args) {
  if (['--help','-h'].includes(args[0])) {console.log(help);return 0;}
  if (process.platform!=='linux' || process.getuid()===0) fail('Normal Mode requires non-root Linux; no unsandboxed fallback');
  const [action,...rest]=args, doctor=action==='doctor' || (action==='freehand' && rest.length===1 && rest[0]==='doctor');
  if (!doctor && action!=='freehand' && !(action==='run' && rest[0]==='--' && rest.length>=2)) fail(help);
  const start=real('.'),home=real(os.userInfo().homedir),here=real(path.dirname(fileURLToPath(import.meta.url)));
  const cwd=selectWorkspace(start,home,action);
  admitWorkspace(cwd,path.dirname(here));
  if (under(home,cwd)||under(here,cwd)||['/usr','/opt','/var','/etc','/run','/tmp','/dev','/proc','/sys'].some(p=>under(cwd,p)) || (under(cwd,home)&&path.relative(home,cwd).startsWith('.')) || !fs.existsSync(join(cwd,'.git'))) fail('Use a dedicated Git workspace, separate from the launcher and host settings');
  if (Object.keys(process.env).some(k=>/^(?:(?:https?|all)_proxy|CLAUDE_CODE_HOST_(HTTP|SOCKS)_PROXY_PORT)$/i.test(k)&&process.env[k])) fail('Host proxy is active; cannot verify direct public-address policy');
  if(cwd!==start){process.chdir(cwd);console.error('Rail workspace: '+cwd);}
  const b=backend(home,cwd);
  process.umask(0o077);
  const root=privateDir(join(home,'.rail-normal'));
  const state=join(root,createHash('sha256').update(cwd).digest('hex'));
  // Prepare absent protected leaves before the first mount: otherwise SRT
  // masks their parent read-only, preventing FreeHand from saving sessions.
  // Never create a host file through state that a previous sandbox could edit.
  if (!fs.existsSync(state)) {
    const fresh=fs.mkdtempSync(join(root,'.init-'));
    try {
      fs.mkdirSync(join(fresh,'.freehand'),{mode:0o700});
      fs.mkdirSync(join(fresh,'tmp'),{mode:0o700});
      fs.writeFileSync(join(fresh,'.freehand/auth.json'),signedOut,{flag:'wx',mode:0o600});
      try {fs.renameSync(fresh,state);} catch(e){if(!['EEXIST','ENOTEMPTY'].includes(e.code))throw e;}
    } finally {fs.rmSync(fresh,{recursive:true,force:true});}
  }
  for(const p of [state,join(state,'.freehand'),join(state,'tmp')]) {
    const s=fs.lstatSync(p); if(!s.isDirectory()||real(p)!==p||s.uid!==process.getuid()||(s.mode&0o077)) fail('Untrusted project state; start from a fresh state directory');
  }
  checkSignedOutStore(root,state);
  const env={HOME:home,PATH:sys,LANG:'C.UTF-8',TERM:process.env.TERM||'xterm',SHELL:'/bin/bash'};
  const reads=[cwd,state,join(b.pkg,'vendor'),...b.read];
  const extra=protectedStores(home,process.env,reads);
  const key=process.env.OPENAI_API_KEY;
  for (const k of Object.keys(process.env)) delete process.env[k];
  Object.assign(process.env,env);
  if(key) process.env.OPENAI_API_KEY=key; // SRT and its host helpers are trusted; the wrapped child gets a sentinel
  const {SandboxManager:m,SandboxRuntimeConfigSchema:schema}=await import(pathToFileURL(join(b.pkg,'dist/index.js')));
  const api='api.openai.com:443';
  const cfg={filesystem:{denyRead:[home,...extra,`/run/user/${process.getuid()}`,'/run/secrets','/tmp/claude'].map(literal),allowRead:reads.map(literal),allowWrite:[cwd,state].map(literal),denyWrite:['/tmp/claude',join(cwd,'.git'),join(state,'.freehand/auth.json')].map(literal)},
    network:{allowedDomains:[api],deniedDomains:[],allowAllUnixSockets:false,deniedResolvedAddresses:['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10','fc00::/7'],requireHostMatch:true,
      ...(key?{tlsTerminate:{},refuseOpaqueTunnels:true}:{})},
    ...(key?{credentials:{envVars:[{name:'OPENAI_API_KEY',mode:'mask',injectHosts:['api.openai.com']}]}}:{})};
  const checks=m.checkDependencies(); if(checks.errors.length||checks.warnings.length) fail([...checks.errors,...checks.warnings].join('; '));
  const inner=['/usr/bin/env',`HOME=${state}`,`TMPDIR=${state}/tmp`,`FREEHAND_HOME=${state}/.freehand`,`PATH=${path.dirname(b.python)}:${sys}`,'GIT_CONFIG_GLOBAL=/dev/null','GIT_CONFIG_NOSYSTEM=1','GIT_TERMINAL_PROMPT=0','PYTHONNOUSERSITE=1',`RAIL_FREEHAND=${b.entry}`];
  if(doctor) inner.push('/usr/bin/python3','-I','-c',`import os,socket\nfor k in ('SSH_AUTH_SOCK','GH_TOKEN','DBUS_SESSION_BUS_ADDRESS'): assert k not in os.environ\ntry: socket.socket(socket.AF_UNIX)\nexcept PermissionError: pass\nelse: raise RuntimeError('Unix sockets not blocked')\nassert os.access('.',os.W_OK) and not os.access('.git',os.W_OK)\nprint('PASS: workspace writable; Git metadata read-only; AF_UNIX blocked; host auth channels absent.')`);
  else if(action==='run') inner.push(...rest.slice(1));
  else {if(['login','logout'].includes(rest[0])) fail('Use host OPENAI_API_KEY; do not put a login in project state'); inner.push(b.python,'-I','-B',b.entry,...rest);}
  let child;
  const signals=['SIGINT','SIGTERM','SIGHUP']; const forward=s=>child?.kill(s);
  try {
    await m.initialize(schema.parse(cfg),async req=>publicTLS(req));
    if(!m.isSandboxingEnabled()) fail('Sandbox disabled');
    const quoted=inner.map(v=>`'${v.replaceAll("'","'\\''")}'`).join(' ');
    const command=await m.wrapWithSandbox('exec '+quoted,'/bin/bash');
    if(m.getLinuxGlobPatternWarnings().length) fail('Unenforced filesystem rule');
    child=spawn('/bin/sh',['-c',command],{env,stdio:'inherit'});
    for(const s of signals) process.on(s,forward);
    const [code,signal]=await once(child,'close'); return code??(signal==='SIGINT'?130:1);
  } finally {for(const s of signals) process.off(s,forward); m.cleanupAfterCommand(); await m.reset();}
}
try {process.exitCode=await main(process.argv.slice(2));} catch(e){console.error('rail-normal: '+e.message);process.exitCode=1;}
