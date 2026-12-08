import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, mkdirSync, mkdtempSync, renameSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {freehandTarget, sessionCatalog, sessionMatch} from '../src/home-resume.mjs';

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'rail-home-'));
  t.after(() => rmSync(root, {recursive:true, force:true}));
  const home = join(root,'home');
  const sessions = join(home,'.freehand','sessions');
  const one = join(home,'프로젝트','여행 계획');
  const two = join(root, "other project's repo");
  const nested = join(two,'src');
  for (const dir of [sessions,join(one,'.git'),nested]) mkdirSync(dir,{recursive:true});
  writeFileSync(join(two,'.git'),'gitdir: demo\n');
  const add = (id,cwd,other={}) => {
    const dir=join(sessions,id);
    mkdirSync(dir);
    writeFileSync(join(dir,'session.json'), JSON.stringify({id,cwd,interactive:true,...other}));
    return dir;
  };
  const plan = (args, pick, extra={}) => freehandTarget(args,{home,cwd:home,env:{},pick,...extra});
  return {root,home,sessions,one,two,nested,add,plan};
}

test('HOME picker restores a single selected repository and retains the recorded subdirectory', async t => {
  const f = fixture(t);
  f.add('old-first', f.one, {title:'첫 번째'});
  f.add('old-second', f.nested, {title:'두 번째'});
  const plan = await f.plan([], entries => {
    assert.equal(entries.length,2);
    assert.equal(entries.find(x=>x.id==='old-first').title,'첫 번째');
    return entries.find(x=>x.id==='old-second');
  });
  assert.deepEqual(plan,{cwd:f.two,sessionCwd:f.nested,argv:['--resume','old-second']});
  assert.equal(existsSync(join(f.home,'.git')),false);
});

test('explicit resume and doctor require selecting the validated workspace, while -C skips the picker', async t => {
  const f = fixture(t);
  f.add('abcdef', f.one);
  const plan = await f.plan(['--resume','abc'], (choices,doctor) => {
    assert.equal(doctor,false);
    assert.deepEqual(choices.map(x=>x.workspace),[f.one]);
    return choices[0];
  });
  assert.deepEqual(plan.argv,['--resume','abcdef']);
  assert.deepEqual((await f.plan(['doctor'],(choices,doctor) => {
    assert.equal(doctor,true);
    return choices[0];
  })).argv,['doctor']);
  assert.deepEqual(await f.plan(['-C', f.two, 'doctor'],()=>assert.fail('unexpected picker')),
    {cwd:f.two,argv:['doctor']});
  assert.deepEqual(await f.plan(['--version'],()=>assert.fail('unexpected picker'),{cwd:f.one}),
    {cwd:f.one,argv:['--version']});
});

test('HOME and sensitive roots, stale workspaces, and symlinked session metadata are never granted', async t => {
  const f = fixture(t);
  mkdirSync(join(f.home,'.git')); // even a Git-tracked HOME is out of scope
  f.add('root-home',f.home);
  f.add('missing',join(f.root,'missing'));
  f.add('not-project',f.sessions);
  f.add('relative','relative');
  f.add('headless',f.one,{interactive:false});
  const valid = f.add('good',f.one);
  symlinkSync(valid,join(f.sessions,'linked-directory'));
  const invalid = f.add('linked-file',f.one);
  rmSync(join(invalid,'session.json'));
  symlinkSync(join(valid,'session.json'),join(invalid,'session.json'));
  assert.deepEqual(sessionCatalog(f.home).entries.map(x=>x.id),['good']);
  await assert.rejects(f.plan(['-C',f.home],()=>{}), /not HOME/);
});

test('selection fails closed on collisions, workspace changes and malformed home arguments', async t => {
  const f = fixture(t);
  f.add('abc',f.one);
  f.add('abc-extra',join(f.root,'missing'));
  assert.throws(()=>sessionMatch(sessionCatalog(f.home),'abc'),/No unique/);
  const chosen=f.add('select-me',f.one);
  await assert.rejects(f.plan([],entries=>{
    writeFileSync(join(chosen,'session.json'),JSON.stringify({id:'select-me',cwd:f.two}));
    return entries[0];
  }),/changed during selection/);
  await assert.rejects(f.plan(['--resume','select-me','--resume=abc'],()=>{}),/From HOME/);
  renameSync(f.sessions,f.sessions+'-real');
  symlinkSync(f.sessions+'-real',f.sessions);
  assert.throws(()=>sessionCatalog(f.home),/symlink/);
});

test('a non-interactive shell does not silently pick a session', t => {
  const f = fixture(t);
  f.add('first',f.one);
  const entry = fileURLToPath(new URL('../src/launch.mjs',import.meta.url));
  const result = spawnSync(process.execPath,[entry,'freehand'],{
    cwd:f.home, env:{HOME:f.home, PATH:process.env.PATH}, encoding:'utf8',
  });
  assert.equal(result.status,1,result.stderr);
  assert.match(result.stderr,/requires a terminal/);
});
