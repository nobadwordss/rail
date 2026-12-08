// No terminal parser, session reader, prompt patch, review model, or FreeHand imports.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {inside, layout} from './layout.mjs';
import {config, checkParent, childEnv, masks} from './config.mjs';
import {runtimeRoot, systemTool} from './linux.mjs';
const quote = s => `'${s.replaceAll("'", "'\\''")}'`;
export async function launchSandbox(args,{sessionCwd}={}) {
  const original = {...process.env}, home = os.homedir(), uid = process.getuid();
  checkParent(original);
  if (process.platform !== 'linux' || uid === 0) throw Error('Requires a non-root Linux user');
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const {cwd, pkg, interpreter, entry, safe:outside} = layout({cwd:process.cwd(),home,dir,env:original});
  if(sessionCwd && (!inside(sessionCwd,cwd) || fs.realpathSync(sessionCwd)!==sessionCwd ||
      !fs.statSync(sessionCwd).isDirectory())) throw Error('Saved session directory is outside the selected workspace');
  const root = runtimeRoot(home,uid,original.XDG_RUNTIME_DIR);
  outside(root);
  const stat = fs.lstatSync(root);
  if (!stat.isDirectory() || stat.uid !== uid || (stat.mode & 0o077)) throw Error('Unsafe runtime directory');
  const protectedPaths = masks(home,root);
  const settings = path.join(home,'.srt-settings.json');
  const base = JSON.parse(fs.readFileSync(fs.existsSync(settings) ? settings : path.join(dir,'default-settings.json'),'utf8'));
  const cfg = config(base,home,protectedPaths);
  process.umask(0o077);
  const run = fs.mkdtempSync(path.join(root,'srt-freehand-'));
  const status = path.join(run,'denials');
  fs.writeFileSync(status,'Sandbox-only mode. Auto-review is paused.\n');
  const env = childEnv(original,home,status);
  const shell = systemTool('sh'), bash = systemTool('bash');
  env.SHELL = bash;
  let manager, child;
  const signals = ['SIGTERM','SIGHUP','SIGINT'];
  const stop = signal => child?.kill(signal);
  for (const signal of signals) process.on(signal,stop);
  try {
    for (const k of Object.keys(process.env)) delete process.env[k];
    Object.assign(process.env,env);
    const mod = await import(pathToFileURL(path.join(pkg,'dist/index.js')));
    manager = mod.SandboxManager;
    const deps = manager.checkDependencies();
    if (deps.errors.length || deps.warnings.length) throw Error([...deps.errors,...deps.warnings].join('; '));
    await manager.initialize(mod.SandboxRuntimeConfigSchema.parse(cfg),async ({host,port}) => {
      const reason = 'Sandbox-only mode: destination is outside the configured network allowlist. Auto-review is paused.';
      fs.writeFileSync(status,`${host}:${port}: ${reason}\n`);
      return manager.askCallbackDenyReason === true ? {allow:false,reason} : false;
    });
    const doctor = args.length === 1 && args[0] === 'doctor';
    const checks = protectedPaths.map(p => [p,fs.statSync(p).isDirectory()?'dir':'file']);
    const target = [interpreter,'-I','-B',path.join(dir,'check.py'),JSON.stringify(checks),
      doctor?'stock-doctor':'run',interpreter,'-I','-B',entry,...(doctor?[]:args)];
    const execCommand = target.map(quote).join(' ');
    // Keep the policy relative to the Git root, but start the native session in its recorded directory.
    const launch = sessionCwd && sessionCwd!==cwd ? `cd -- ${quote(sessionCwd)} && exec ${execCommand}` : execCommand;
    const command = await manager.wrapWithSandbox(launch,bash);
    if (manager.getLinuxGlobPatternWarnings().length) throw Error('Unsupported filesystem mask');
    console.error('FreeHand: sandbox only; auto-review and runtime adapters disabled.');
    child = spawn(shell,['-c',command],{env,stdio:'inherit'});
    const [code,signal] = await once(child,'close');
    return code ?? (signal==='SIGINT'?130:1);
  } finally {
    for (const signal of signals) process.off(signal,stop);
    try { manager?.cleanupAfterCommand(); await manager?.reset(); }
    finally { fs.rmSync(run,{recursive:true,force:true}); }
  }
}
