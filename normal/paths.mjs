import fs from 'node:fs';
import path from 'node:path';
import {execFileSync} from 'node:child_process';

const inside=(p,root)=>{const rel=path.relative(root,p);return rel===''||(!rel.startsWith('..'+path.sep)&&rel!=='..'&&!path.isAbsolute(rel));};
const overlap=(a,b)=>inside(a,b)||inside(b,a);

// Home is a launch location, never a sandbox write grant. Generic `run` does
// not silently relocate commands. Only adopt a starter created by Rail itself.
export function selectWorkspace(cwd,home,action) {
  if(cwd!==home || !['freehand','doctor'].includes(action)) return cwd;
  const dest=path.join(home,'RailWorkspace'), git=path.join(dest,'.git'), marker=path.join(git,'rail-starter-v1');
  let created=false;
  try {fs.mkdirSync(dest,{mode:0o700});created=true;} catch(e){if(e.code!=='EEXIST')throw e;}
  if(created){
    execFileSync('/usr/bin/git',['init','--quiet','--template=','.'],{cwd:dest,env:{HOME:home,PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null'}});
    // SRT mounts hooks read-only. Prepare its empty mount point without copying any hooks.
    fs.mkdirSync(path.join(git,'hooks'),{recursive:true,mode:0o700});
    fs.writeFileSync(marker,'Rail starter workspace\n',{flag:'wx',mode:0o600});
  }
  const st=fs.lstatSync(dest);
  if(!st.isDirectory() || st.uid!==process.getuid() || st.mode&0o077 || !fs.lstatSync(git,{throwIfNoEntry:false})?.isDirectory() || !fs.lstatSync(marker,{throwIfNoEntry:false})?.isFile())
    throw Error('Will not use an unrelated ~/RailWorkspace. Start rail freehand inside your own Git project instead.');
  return dest;
}

export function admitWorkspace(cwd,launcherRoot) {
  const git=path.join(cwd,'.git');
  if(overlap(cwd,launcherRoot)||!fs.lstatSync(git,{throwIfNoEntry:false})?.isDirectory() || fs.existsSync(path.join(git,'commondir')))
    throw Error('Use a standalone Git checkout outside the Rail checkout; linked worktrees are not supported');
}

// Inspect names/targets only, never credentials. Preserve relocated known stores
// even when their canonical target is no longer under the account home mask.
export function protectedStores(home,env,readRoots) {
  const stores=new Set(), names=['.ssh','.freehand','.freehand/auth.json','.gnupg','.git-credentials','.netrc','.aws','.config/gh','.kube','.docker','.local/share/keyrings'];
  const paths=names.map(n=>path.join(home,n));
  for(const k of ['FREEHAND_HOME','GNUPGHOME','AWS_SHARED_CREDENTIALS_FILE','AWS_CONFIG_FILE','DOCKER_CONFIG','GH_CONFIG_DIR','NETRC','SSH_AUTH_SOCK']) if(env[k]) paths.push(env[k]);
  if(env.FREEHAND_HOME) paths.push(path.join(env.FREEHAND_HOME,'auth.json'));
  if(env.KUBECONFIG) paths.push(...env.KUBECONFIG.split(path.delimiter).filter(Boolean));
  const ssh=path.join(home,'.ssh');
  if(fs.existsSync(ssh)) for(const ent of fs.readdirSync(ssh,{withFileTypes:true})) if(ent.isSymbolicLink()) paths.push(path.join(ssh,ent.name));
  for(const p of paths){
    if(!path.isAbsolute(p))throw Error('Host credential path must be absolute');
    let target;try {target=fs.realpathSync(p);}catch(e){if(e.code==='ENOENT'||e.code==='ENOTDIR')continue;throw e;}
    if(readRoots.some(r=>overlap(target,r)))throw Error('A required sandbox grant overlaps a host credential store');
    if(!inside(target,home))stores.add(target);
  }
  return [...stores];
}
