// Experimental registration helper. No default export: not a CLI or installable extension.
import {spawn} from 'node:child_process';
import {lstatSync, realpathSync} from 'node:fs';
import {dirname, isAbsolute, join, sep} from 'node:path';
import {userInfo} from 'node:os';
import {protectedStores} from '../../normal/paths.mjs';

const NAME = 'rail_bash';
const inside = (p, root) => p === root || p.startsWith(root + sep);
const onlyRail = names => names.length === 1 && names[0] === NAME;
const absolute = p => {
  if (!isAbsolute(p)) throw Error('Absolute trusted bootstrap paths required');
  return realpathSync(p);
};

// Keep draining after truncation; never spool model-controlled output on the host.
function capture(stream) {
  const chunks=[]; let bytes=0, truncated=false;
  stream.on('data', b => {
    const n = Math.min(b.length, 64 * 1024 - bytes);
    if (n) chunks.push(Buffer.from(b.subarray(0,n)));
    bytes += n; truncated ||= n !== b.length;
  });
  return () => ({text:Buffer.concat(chunks).toString('utf8'), truncated});
}

/** All options come from the trusted host, never project settings, Pi env, or model arguments. */
export function registerRailProbe(pi, options) {
  const node=absolute(options.node), core=absolute(options.core), workspace=absolute(options.workspace), mode=options.mode;
  const rail=dirname(dirname(core)), git=join(workspace,'.git');
  // Check relocated host stores *before* building the clean Core environment.
  // Path metadata only: do not load a provider account or forward a token.
  const home=userInfo().homedir;
  protectedStores(home,process.env,[workspace]);
  const profile=process.env.PI_CODING_AGENT_DIR || join(home,'.pi','agent');
  for(const p of [profile,join(profile,'auth.json'),process.env.CODEX_HOME].filter(Boolean)){
    if(!isAbsolute(p)) throw Error('Expected absolute agent profile');
    const target=lstatSync(p,{throwIfNoEntry:false})?realpathSync(p):p;
    if(inside(target,workspace)||inside(workspace,target)) throw Error('Agent profile overlaps tool workspace');
  }
  if (!['normal','medium','strict'].includes(mode) || core !== join(rail,'core/exec.mjs') ||
      !lstatSync(core).isFile() || inside(node, workspace) || inside(workspace, rail) || inside(rail, workspace) ||
      !lstatSync(git,{throwIfNoEntry:false})?.isDirectory() || lstatSync(join(git,'commondir'),{throwIfNoEntry:false})) {
    throw Error('Expected a fixed policy, trusted independent Rail checkout and standalone Git workspace');
  }
  const matches = ctx => ctx?.cwd === workspace && onlyRail(pi.getActiveTools()) && onlyRail(pi.getAllTools().map(t=>t.name));
  const reason = 'Rail probe refuses other tools, user shell, workspace or tool-set changes';
  pi.on('user_bash', () => ({result:{output:reason, exitCode:1, cancelled:false, truncated:false}}));
  pi.on('tool_call', (event,ctx) => event.toolName === NAME && matches(ctx) ? undefined : {block:true, reason});
  pi.registerTool({
    name:NAME, label:'Rail Bash (experimental)',
    description:'Run a Bash program through Rail Core, optionally passing UTF-8 stdin. Output limited to 64 KiB per stream.',
    parameters:{type:'object', additionalProperties:false, required:['command'], properties:{command:{type:'string'},stdin:{type:'string'}}},
    async execute(_id, input, signal, _update, ctx) {
      if (!matches(ctx)) throw Error(reason);
      const {command, stdin=''}=input;
      if (typeof command !== 'string' || command.includes('\0') || typeof stdin !== 'string' ||
          Object.keys(input).some(k=>k!=='command' && k!=='stdin')) throw Error('Expected command and optional stdin only');
      signal?.throwIfAborted();
      const child = spawn(node, [core, '--mode', mode, '--', '/bin/bash', '-c', command], {
        cwd:workspace, env:{PATH:'/usr/bin:/bin', LANG:'C.UTF-8'}, shell:false, stdio:'pipe',
      });
      const out=capture(child.stdout), err=capture(child.stderr);
      const abort=()=>child.kill('SIGTERM'); // Core owns its sandbox process tree and cleanup.
      signal?.addEventListener('abort',abort,{once:true});
      try {
        const exited = new Promise((resolve,reject) => {child.once('error',reject); child.once('close',resolve);});
        // An early Core denial may close stdin; prefer its diagnostic and exit status.
        let inputError; child.stdin.on('error', e=>{inputError=e;}); child.stdin.end(stdin);
        if (signal?.aborted) abort();
        const code=await exited;
        signal?.throwIfAborted();
        if (inputError && code===0) throw inputError;
        const stdout=out(), stderr=err(), truncated=stdout.truncated || stderr.truncated;
        const text=`exit ${code ?? 'by signal'}\nstdout:\n${stdout.text}\nstderr:\n${stderr.text}${truncated ? '\n[output clipped]' : ''}`;
        return {isError:code!==0, content:[{type:'text',text}], details:{stdout:stdout.text,stderr:stderr.text,code,truncated}};
      } finally { signal?.removeEventListener('abort',abort); }
    },
  });
}
