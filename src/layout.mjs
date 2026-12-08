// Discover installations without executing any program from PATH or from the checkout.
import fs from 'node:fs';
import path from 'node:path';
import upstream from './upstream-versions.json' with {type:'json'};
export const inside=(p,base)=>p===base || p.startsWith(base+path.sep);
// Both normal launch and resume must apply the same workspace exclusions.
export function assertWorkspace(cwd,home) {
  const state=path.join(home,'.freehand');
  if([path.join(home,'.local'),path.join(home,'.config'),'/usr','/opt','/nix/store','/run/current-system'].some(r=>inside(cwd,r)||inside(r,cwd)) || cwd.startsWith(home+'/.') || cwd==='/' || inside(home,cwd) || inside(cwd,state) || inside(state,cwd) || !fs.existsSync(path.join(cwd,'.git')))throw Error('Start from a Git repository root, not HOME or FreeHand state');
}

export function layout({cwd,home,dir,env,agent="freehand"}) {
  cwd=fs.realpathSync(cwd); home=fs.realpathSync(home); dir=fs.realpathSync(dir);
  const state=path.join(home,'.freehand');
  assertWorkspace(cwd,home);
  if((agent==='freehand'||fs.existsSync(state)) && fs.realpathSync(state)!==state)throw Error('Unexpected FreeHand state symlink');
  const safe=p=>{if(!path.isAbsolute(p)||[cwd,state,'/tmp','/var/tmp','/dev/shm'].some(base=>inside(p,base)))throw Error('Keep host code and control files outside sandbox write roots: '+p);return p;};
  // Only conventional host-owned install trees, not another agent-writable project or CWD on PATH.
  const locations=[path.join(home,'.local'),'/usr','/opt','/nix/store','/run/current-system'];
  const installed=p=>{safe(p);if(!locations.some(base=>inside(p,base)))throw Error('Use a reviewed installation in a trusted system or user installation tree');return p;};
  installed(dir);
  function executable(name){
    for(const d of (env.PATH??'').split(path.delimiter)){
      if(!path.isAbsolute(d)||!locations.some(base=>inside(d,base)))continue;
      const p=path.join(d,name);if(!fs.existsSync(p))continue;
      const real=installed(fs.realpathSync(p));fs.accessSync(real,fs.constants.X_OK);return real;
    }throw Error(name+' not found on trusted PATH');
  }
  const pkg=installed(path.resolve(path.dirname(executable('srt')),'..'));
  const meta=JSON.parse(fs.readFileSync(path.join(pkg,'package.json'),'utf8'));
  if(meta.name!=='@anthropic-ai/sandbox-runtime'||meta.version!==upstream.srt)throw Error(`Expected SRT ${upstream.srt}`);
  if (agent === 'pi') {
    const pi = executable('pi');
    const piRoot = path.resolve(path.dirname(pi), '../..');
    const metadata = JSON.parse(fs.readFileSync(path.join(piRoot, 'package.json'), 'utf8'));
    if (metadata.name !== '@earendil-works/pi-coding-agent' || metadata.version !== upstream.pi) {
      throw Error(`srt pi requires the npm distribution @earendil-works/pi-coding-agent@${upstream.pi}`);
    }
    return {cwd, pkg, pi, safe};
  }
  const entry=executable('freehand');
  const interpreter=fs.readFileSync(entry,'utf8').split('\n',1)[0].match(/^#!(\/[^\r\n]+\/python(?:3(?:\.\d+)?)?)$/)?.[1];
  // Keep the venv spelling (realpath(python) alone loses its site-packages).
  if(!interpreter)throw Error('FreeHand needs an installed Python console script with an absolute interpreter');
  installed(interpreter);installed(fs.realpathSync(interpreter));
  return {cwd,pkg,interpreter,entry,safe};
}
