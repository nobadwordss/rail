// Start with a trusted Node binary and a clean bootstrap environment (see README).
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {admitWorkspace, protectedStores} from '../normal/paths.mjs';
import {publicTLS} from '../normal/policy.mjs';
import {inside} from '../src/layout.mjs';
import versions from '../src/upstream-versions.json' with {type:'json'};

const real = fs.realpathSync, join = path.join;
const literal = p => ({path:p, literal:true});
const fail = msg => {throw Error(msg);};
const quote = s => `'${s.replaceAll("'", "'\\''")}'`;
const rail = real(fileURLToPath(new URL('../', import.meta.url)));
const ca = '/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem';

function installedSrt(home) {
  const prefix = join(home, '.local');
  for (const dir of [join(prefix,'bin'), '/usr/local/bin', '/usr/bin']) {
    const entry = join(dir,'srt');
    if (!fs.existsSync(entry)) continue;
    const pkg = path.dirname(path.dirname(real(entry)));
    if (![prefix, '/usr', '/opt'].some(p=>inside(pkg,p))) fail('Untrusted SRT installation');
    const meta = JSON.parse(fs.readFileSync(join(pkg,'package.json'),'utf8'));
    if (meta.name !== '@anthropic-ai/sandbox-runtime' || meta.version !== versions.srt) fail('Expected SRT '+versions.srt);
    return pkg;
  }
  fail('No trusted SRT installation');
}

async function main([flag, mode, sep, ...argv]) {
  if (flag !== '--mode' || !['normal','medium','strict'].includes(mode) || sep !== '--' || !argv[0])
    fail('usage: node core/exec.mjs --mode normal|medium|strict -- COMMAND [ARG...]');
  if (process.platform !== 'linux' || !process.getuid?.()) fail('A non-root Fedora session is required');
  const cwd = real('.'), home = real(os.userInfo().homedir);
  if (!inside(cwd,home) || cwd===home || path.relative(home,cwd).split('/').some(s=>s.startsWith('.')) || fs.statSync(cwd).uid!==process.getuid())
    fail('Use an ordinary project below your home, not home itself or a settings directory');
  admitWorkspace(cwd,rail); // Never select/create a starter workspace.
  const git = join(cwd,'.git'), ls = p=>fs.lstatSync(p,{throwIfNoEntry:false});
  if (!['HEAD','config'].every(n=>ls(join(git,n))?.isFile()) ||
      !['objects','refs','hooks'].every(n=>ls(join(git,n))?.isDirectory()) ||
      ['commondir','gitdir','objects/info/alternates'].some(n=>ls(join(git,n))))
    fail('Expected standalone Git metadata and an existing hooks directory; no linked/shared repositories');
  const runtime = `/run/user/${process.getuid()}`, st = fs.lstatSync(runtime);
  if (real(runtime)!==runtime || !st.isDirectory() || st.uid!==process.getuid() || (st.mode & 0o077)) fail('Private login runtime directory required');
  if (Object.keys(process.env).some(k=>/^(?:(?:https?|all)_proxy|CLAUDE_CODE_HOST_(HTTP|SOCKS)_PROXY_PORT)$/i.test(k) && process.env[k])) fail('Upstream proxy unsupported');
  const pkg = installedSrt(home);
  const baseReads = [cwd,join(pkg,'vendor'),'/usr/bin','/usr/lib','/usr/lib64','/usr/libexec','/usr/share',ca,'/etc/ld.so.cache'];
  const extraMasks = protectedStores(home,process.env,baseReads);
  // Conventional and explicitly relocated agent profiles: metadata only, never open a store.
  for (const p of [join(home,'.pi'),join(home,'.pi/agent'),join(home,'.pi/agent/auth.json'),
                   join(home,'.codex'),process.env.PI_CODING_AGENT_DIR,process.env.CODEX_HOME].filter(Boolean)) {
    if (!path.isAbsolute(p)) fail('Agent profile path must be absolute');
    if (!fs.existsSync(p)) continue;
    const target = real(p);
    if (baseReads.some(r=>inside(r,target)||inside(target,r))) fail('Agent profile overlaps a filesystem grant');
    extraMasks.push(target);
  }
  for (const key of Object.keys(process.env)) delete process.env[key];
  process.umask(0o077);
  const run = fs.mkdtempSync(join(runtime,'rail-core-'));
  const control = join(run,'srt'), toolHome = join(run,'home'), tmp = join(toolHome,'tmp');
  let manager;
  try {
    for (const dir of [control,toolHome,tmp]) fs.mkdirSync(dir,{mode:0o700});
    const env = {HOME:control, TMPDIR:control, PATH:'/usr/bin:/bin', LANG:'C.UTF-8', SHELL:'/bin/bash'};
    Object.assign(process.env, env);
    const mod = await import(pathToFileURL(join(pkg,'dist/index.js')));
    manager = mod.SandboxManager;
    const deps = manager.checkDependencies();
    if (deps.errors.length || deps.warnings.length) fail([...deps.errors,...deps.warnings].join('; '));
    const cfg = {filesystem:{denyRead:['/',...extraMasks].map(literal),
      allowRead:[...baseReads,toolHome].map(literal),allowWrite:(mode==='strict'?[toolHome]:[cwd,toolHome]).map(literal),
      denyWrite:[join(cwd,'.git'),'/tmp/claude'].map(literal)},
      network:{allowedDomains:mode==='medium'?['docs.python.org:443','registry.npmjs.org:443']:[],deniedDomains:[],
        strictAllowlist:mode!=='normal',requireHostMatch:true,allowAllUnixSockets:false,
        deniedResolvedAddresses:['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10','fc00::/7']}};
    await manager.initialize(mod.SandboxRuntimeConfigSchema.parse(cfg), async req=>mode==='normal' && publicTLS(req));
    if (!manager.isSandboxingEnabled()) fail('Sandbox disabled');
    const inner = ['/usr/bin/env', '--', `HOME=${toolHome}`, `TMPDIR=${tmp}`,`SSL_CERT_FILE=${ca}`,`CURL_CA_BUNDLE=${ca}`,
      'GIT_CONFIG_NOSYSTEM=1','GIT_CONFIG_GLOBAL=/dev/null','GIT_TERMINAL_PROMPT=0',
      // SRT sets these inside the wrapper. npm uses libc DNS even for localhost;
      // use the same namespace-local SRT relay without exposing host DNS files.
      '/bin/bash','--noprofile','--norc','-c',
      'for k in http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY; do v=${!k-}; if [[ $v =~ ^http://([^/]*@)?localhost:([0-9]+)/?$ ]]; then export "$k=http://${BASH_REMATCH[1]}127.0.0.1:${BASH_REMATCH[2]}"; fi; done; exec -- "$@"','rail-tool'];
    // The host controls the bridges; expose those individual socket nodes to SRT's
    // relay, not the supervisor's HOME/TMPDIR or its other control files.
    const bridges = [...new Set([manager.getLinuxHttpSocketPath(),manager.getLinuxSocksSocketPath()])];
    if (!bridges.every(p=>typeof p==='string' && path.dirname(p)===control && fs.lstatSync(p).isSocket())) fail('Unexpected SRT bridge');
    const filesystem = {...cfg.filesystem,allowRead:[...cfg.filesystem.allowRead,...bridges.map(literal)]};
    const wrapped = await manager.wrapWithSandbox('exec '+[...inner,...argv].map(quote).join(' '),'/bin/bash',{filesystem});
    if (manager.getLinuxGlobPatternWarnings().length) fail('Unsupported filesystem rule');
    const child = spawn('/bin/sh',['-c','exec '+wrapped],{env,stdio:'inherit',detached:true});
    const handlers = new Map(['SIGHUP','SIGINT','SIGTERM'].map(s=>[s,()=>{try {process.kill(-child.pid,s);} catch(e) {if(e.code!=='ESRCH') throw e;}}]));
    for (const [s,fn] of handlers) process.on(s,fn);
    try {const [code,signal] = await once(child,'close'); return code ?? (128+(os.constants.signals[signal]??0));}
    finally {for(const [s,fn] of handlers) process.off(s,fn);}
  } finally {
    try {manager?.cleanupAfterCommand(); await manager?.reset();}
    finally {fs.rmSync(run,{recursive:true,force:true});}
  }
}
try {process.exitCode = await main(process.argv.slice(2));}
catch(e) {console.error('rail-core: '+e.message); process.exitCode=1;}
