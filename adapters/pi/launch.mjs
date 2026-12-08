import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {spawnSync} from 'node:child_process';
import {selectWorkspace,admitWorkspace} from '../../normal/paths.mjs';

const root=fileURLToPath(new URL('../../',import.meta.url));
const node='/usr/bin/node', pinned='1.8.0';
const die=m=>{throw Error(m);};
export function piArgs(extension, input) {
  const args=['--offline','--no-approve','--no-extensions','--no-mcp','--no-skills','--no-prompt-templates','--no-themes','--no-context-files','--no-builtin-tools','--tools','rail_bash','-e',extension];
  for(let i=0;i<input.length;i++){
    const f=input[i];
    if(['--continue','--resume','--no-session'].includes(f))args.push(f);
    else if(f==='--model' && /^[A-Za-z0-9][A-Za-z0-9._:/-]*$/.test(input[i+1]??''))args.push(f,input[++i]);
    else if(['-p','--print'].includes(f) && i+2===input.length && input[i+1]?.trim() && !/^\s*[@!/-]/u.test(input[i+1]))args.push('--print','--',input[++i]);
    else die('Supported: rail pi [--continue | --resume] [--model NAME] [-p "message"].');
  }
  return args;
}
function main(input){
  const extension=fs.realpathSync(path.join(root,'adapters/pi/normal.mjs')), args=piArgs(extension,input);
  const home=fs.realpathSync(os.userInfo().homedir), here=fs.realpathSync('.');
  if(process.env.HOME!==home || process.platform!=='linux' || !process.getuid())die('Use your normal non-root Linux login.');
  const cwd=selectWorkspace(here,home,'pi');
  admitWorkspace(cwd,fs.realpathSync(root));
  if(process.env.RAIL_SOURCE_ROOT)admitWorkspace(cwd,process.env.RAIL_SOURCE_ROOT);
  // Match stock Pi's per-project path; project settings must never select host session storage.
  const profile=process.env.PI_CODING_AGENT_DIR || path.join(home,'.pi/agent');
  const sessions=path.join(profile,'sessions','--'+cwd.slice(1).replace(/[/\\:]/g,'-')+'--');
  if(!path.isAbsolute(profile) || !sessions.startsWith(home+'/'))die('Expected a trusted Pi profile under your home.');
  for(let p=profile;p!==home;p=path.dirname(p)){
    if(!p.startsWith(home+'/') || p===cwd || p.startsWith(cwd+'/') || fs.realpathSync(p)!==p)die('Untrusted Pi profile path.');
  }
  for(const p of [path.dirname(sessions),sessions]){
    const st=fs.lstatSync(p,{throwIfNoEntry:false});
    if(st && (!st.isDirectory() || st.uid!==process.getuid() || (st.mode&0o022)))die('Untrusted Pi sessions directory.');
  }
  if(cwd===profile || cwd.startsWith(profile+'/') || profile.startsWith(cwd+'/'))die('Pi profile overlaps workspace.');
  args.unshift('--session-dir',sessions);
  // Launch the exact managed release, not an executable resolved through project PATH.
  const install=path.join(home,'.pi/agent/install'), pkg=path.join(install,'releases',pinned,'node_modules/@earendil-works/pi-coding-agent');
  if(fs.readFileSync(path.join(install,'current-version'),'utf8').trim()!==pinned)die('Rail Normal requires a qualified Pi release: '+pinned);
  const entry=path.join(pkg,'dist/bundle/cli.js'), meta=JSON.parse(fs.readFileSync(path.join(pkg,'package.json'),'utf8'));
  if(meta.name!=='@earendil-works/pi-coding-agent' || meta.version!==pinned || fs.realpathSync(entry)!==entry)die('Expected the trusted managed Pi '+pinned+' installation.');
  // Do not start a model session with a broken OS backend; this is the real policy, not a version probe.
  const check=spawnSync(node,[path.join(root,'core/exec.mjs'),'--mode','normal','--','/usr/bin/true'],{cwd,env:{PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:15000});
  if(check.error || check.status!==0)die(check.stderr?.trim()||'Normal + SRT preflight failed.');
  process.chdir(cwd);
  if(cwd!==here)console.error('rail: workspace '+cwd);
  const env={...process.env,PATH:'/usr/bin:/bin',PWD:cwd,PI_MANAGED_INSTALL_ROOT:install};
  for(const k of Object.keys(env))if(/^(?:LD_|NODE_|BASH_FUNC_|GIT_CONFIG_|GIT_DIR$|GIT_WORK_TREE$|BASH_ENV$|ENV$|PI_PACKAGE_DIR$|PI_SELF_UPDATE_COMMAND$)/.test(k))delete env[k];
  // The host UI may query Git; it must not run project-defined external helpers.
  Object.assign(env,{GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_CONFIG_COUNT:'3',GIT_CONFIG_KEY_0:'core.fsmonitor',GIT_CONFIG_VALUE_0:'false',GIT_CONFIG_KEY_1:'core.hooksPath',GIT_CONFIG_VALUE_1:'/dev/null',GIT_CONFIG_KEY_2:'core.untrackedCache',GIT_CONFIG_VALUE_2:'false'});
  if(!process.execve)die('System Node with process.execve support required.');
  process.execve(node,[node,'--disable-warning=ExperimentalWarning',entry,...args],env);
}
if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){try{main(process.argv.slice(2));}catch(e){console.error('rail pi: '+e.message);process.exitCode=1;}}
