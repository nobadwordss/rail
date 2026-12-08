import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {selectWorkspace} from './paths.mjs';

function temp(t){ const p=fs.mkdtempSync(path.join(os.tmpdir(),'rail-home-')); t.after(()=>fs.rmSync(p,{recursive:true,force:true})); return p; }
test('home FreeHand and doctor share a stable standalone project, without granting the account home',t=>{
  const home=temp(t), first=selectWorkspace(home,home,'freehand');
  assert.equal(first,path.join(home,'RailWorkspace'));assert.ok(fs.lstatSync(path.join(first,'.git')).isDirectory());
  assert.deepEqual(fs.readdirSync(path.join(first,'.git','hooks')),[]);
  fs.writeFileSync(path.join(first,'keep'),'my work');assert.equal(selectWorkspace(home,home,'doctor'),first);
  assert.equal(fs.readFileSync(path.join(first,'keep'),'utf8'),'my work');assert.ok(!fs.existsSync(path.join(home,'.git')));
  assert.equal(selectWorkspace(first,home,'freehand'),first);
  assert.equal(selectWorkspace(home,home,'pi'),first);
  assert.equal(selectWorkspace(home,home,'run'),home);
});
test('existing unrelated directories or symlinks are never turned into starter projects',t=>{
  const home=temp(t), target=path.join(home,'RailWorkspace');fs.mkdirSync(target);fs.writeFileSync(path.join(target,'keep'),'untouched');
  assert.throws(()=>selectWorkspace(home,home,'freehand'));assert.ok(!fs.existsSync(path.join(target,'.git')));
  fs.renameSync(target,path.join(home,'original'));fs.symlinkSync(path.join(home,'original'),target);assert.throws(()=>selectWorkspace(home,home,'freehand'));
});
