import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const program = "printf '%s' \"$HOME\"; # spaces, $(not-run)\n: '한글'";
function setup(t) {
  const root = mkdtempSync(join(here, '.case-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, 'work');
  mkdirSync(cwd); mkdirSync(join(root, 'rail/core'), {recursive:true});
  execFileSync('/usr/bin/git', ['init', '-q', '--template=', '.'], {cwd, env:{HOME:root, PATH:'/usr/bin:/bin',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null'}});
  const core = join(root, 'rail/core/exec.mjs');
  writeFileSync(core, `const chunks=[]; for await (const c of process.stdin) chunks.push(c); console.log(JSON.stringify({argv:process.argv.slice(2), stdin:Buffer.concat(chunks).toString(), cwd:process.cwd(), env:Object.keys(process.env).sort()})); console.error('probe stderr');`);
  let tool; const hooks = {};
  const pi = { registerTool(d) { tool=d; }, on(name, cb) { hooks[name]=cb; }, getAllTools:()=>[{name:'rail_bash'}], getActiveTools:()=>['rail_bash'] };
  return {root, cwd, core, pi, hooks, settings:{node:'/usr/bin/node', core, workspace:cwd, mode:'strict'}, tool:()=>tool};
}

test('only rail_bash forwards literal argv, UTF-8 stdin, fixed cwd, clean env and both output streams', async t => {
  const {registerRailProbe} = await import('../adapter.mjs');
  const f=setup(t); registerRailProbe(f.pi, f.settings);
  assert.equal(f.tool().name, 'rail_bash');
  const stdin = 'one\n한글\0two';
  const result = await f.tool().execute('id', {command:program,stdin}, undefined, undefined, {cwd:f.cwd});
  assert.equal(result.isError, false);
  assert.deepEqual(JSON.parse(result.details.stdout), {argv:['--mode','strict','--','/bin/bash','-c',program],stdin,cwd:f.cwd,env:['LANG','PATH']});
  assert.equal(result.details.stderr, 'probe stderr\n');
  assert.match(result.content[0].text, /probe stderr/);
});

test('registration refuses bad bootstrap paths, unknown policy and non-standalone workspace', async t => {
  const {registerRailProbe} = await import('../adapter.mjs');
  const f=setup(t);
  for (const changes of [{mode:'default'}, {node:'node'}, {core:'exec.mjs'}, {workspace:f.root}, {workspace:'.'}]) {
    assert.throws(()=>registerRailProbe(f.pi,{...f.settings,...changes}));
  }
  writeFileSync(join(f.cwd,'.git','commondir'), '../shared');
  assert.throws(()=>registerRailProbe(f.pi, f.settings));
});

test('refuses user shell, extra registered tools, changed cwd and extra arguments', async t => {
  const {registerRailProbe} = await import('../adapter.mjs');
  const f=setup(t); registerRailProbe(f.pi, f.settings);
  assert.equal(f.hooks.user_bash({command:program}).result.exitCode, 1);
  assert.equal(f.hooks.tool_call({toolName:'read'}, {cwd:f.cwd}).block, true);
  await assert.rejects(f.tool().execute('id',{command:program},undefined,undefined,{cwd:f.root}));
  await assert.rejects(f.tool().execute('id',{command:program,mode:'normal'},undefined,undefined,{cwd:f.cwd}));
  f.pi.getAllTools=()=>[{name:'rail_bash'},{name:'other'}];
  await assert.rejects(f.tool().execute('id',{command:program},undefined,undefined,{cwd:f.cwd}));
});

test('registration rejects a native Pi profile inside the workspace before any tool runs', async t => {
  const {registerRailProbe} = await import('../adapter.mjs');
  const f=setup(t), prior=process.env.PI_CODING_AGENT_DIR;
  try {process.env.PI_CODING_AGENT_DIR=f.cwd;assert.throws(()=>registerRailProbe(f.pi,f.settings),/profile|credential/i);}
  finally {if(prior===undefined)delete process.env.PI_CODING_AGENT_DIR;else process.env.PI_CODING_AGENT_DIR=prior;}
});

test('bounded outputs, cancellation and Core refusal are errors, never host fallback', async t => {
  const {registerRailProbe} = await import('../adapter.mjs');
  const f=setup(t); registerRailProbe(f.pi, f.settings);
  const execute=(signal)=>f.tool().execute('id',{command:program},signal,undefined,{cwd:f.cwd});
  writeFileSync(f.core, "console.log('s'.repeat(160000)); console.error('e'.repeat(160000)); process.exitCode=51;");
  const r=await execute();
  assert.equal(r.isError,true); assert.equal(r.details.code,51);
  assert.equal(r.details.truncated,true); assert.ok(r.content[0].text.length < 150000);
  await assert.rejects(execute(AbortSignal.abort()));
  rmSync(f.core); assert.equal((await execute()).isError,true);
});
