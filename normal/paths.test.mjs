import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {admitWorkspace, protectedStores} from './paths.mjs';

function fixture(t){const root=fs.mkdtempSync(path.join(os.tmpdir(),'rail-unit-')); t.after(()=>fs.rmSync(root,{recursive:true,force:true}));return root;}
test('launcher ancestors and descendants are not workspaces; only self-contained Git directories qualify',t=>{
  const root=fixture(t),launcher=path.join(root,'rail'),workspace=path.join(root,'repo');
  for(const p of [root,launcher,workspace,path.join(launcher,'nested')]) fs.mkdirSync(path.join(p,'.git'),{recursive:true});
  assert.doesNotThrow(()=>admitWorkspace(workspace,launcher));
  for(const p of [root,launcher,path.join(launcher,'nested')]) assert.throws(()=>admitWorkspace(p,launcher));
  fs.rmdirSync(path.join(workspace,'.git')); fs.writeFileSync(path.join(workspace,'.git'),'gitdir: someplace');
  assert.throws(()=>admitWorkspace(workspace,launcher));
});
test('host store paths follow links and relocated configuration; overlapping read grants refuse to start',t=>{
  const root=fixture(t),home=path.join(root,'home'),keys=path.join(root,'keys'),fh=path.join(root,'app');
  for(const p of [home,keys,fh]) fs.mkdirSync(p);fs.symlinkSync(keys,path.join(home,'.ssh'));
  const targets=protectedStores(home,{FREEHAND_HOME:fh},[]);
  assert.ok(targets.includes(keys));assert.ok(targets.includes(fh));
  assert.throws(()=>protectedStores(home,{FREEHAND_HOME:fh},[fh]));
});
