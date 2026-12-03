import test from 'node:test';
import assert from 'node:assert/strict';
import {freehandPlan,freehandTarget} from '../src/freehand-plan.mjs';
const layout={interpreter:'/trusted/venv/bin/python',entry:'/trusted/venv/bin/freehand',dir:'/trusted/srt'};
test('unknown releases run the stock isolated CLI, with no adapters or control channel',()=>{
  for(const version of ['unknown','0.1.2','0.1.1+patched','0.1.2rc1']){
    const p=freehandPlan(version,true);
    assert.deepEqual(p,{version,channel:false,clipboard:false,review:false,push:false,undo:[]});
    assert.deepEqual(freehandTarget(p,layout,['--resume','id']),[layout.interpreter,'-I','-B',layout.entry,'--resume','id']);
  }
});
test('only reviewed features run; push and public read cannot imply each other',()=>{
  const p=freehandPlan('0.1.1',true);assert.ok(p.channel&&p.clipboard&&p.review&&p.push);
  assert.equal(freehandTarget(p,layout,[]).at(-1),layout.dir+'/single_session.py');
  const rules=freehandPlan('0.1.1',false);assert.ok(!rules.review&&!rules.push&&rules.channel&&rules.clipboard);
  for(const feature of ['push','review']){
    const mixed=freehandPlan('next',true,{next:{features:['session',feature],undo:[]}});
    assert.equal(mixed.push,feature==='push');assert.equal(mixed.review,feature==='review');assert.equal(mixed.clipboard,false);
  }
  assert.throws(()=>freehandPlan('next',true,{next:{features:['push'],undo:[]}}));
});

test('future distribution metadata → stock public entry, no import of private UI', async()=>{
  const fs=await import('node:fs');const os=await import('node:os');const path=await import('node:path');
  const {execFileSync}=await import('node:child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'srt-future-'));
  try{
    execFileSync('python3',['-I','-m','venv','--without-pip',tmp]);
    const interpreter=path.join(tmp,'bin/python');const py=(...args)=>execFileSync(interpreter,['-I','-B',...args],{encoding:'utf8'}).trim();
    const site=py('-c',"import sysconfig; print(sysconfig.get_path('purelib'))");
    const info=path.join(site,'freehand_ai-0.1.2.dist-info');fs.mkdirSync(info);fs.writeFileSync(path.join(info,'METADATA'),'Name: freehand-ai\nVersion: 0.1.2\n');
    const entry=path.join(tmp,'bin/freehand');fs.writeFileSync(entry,"import sys\nprint('stock',*sys.argv[1:])\n");
    const dir=path.resolve(import.meta.dirname,'../src');const version=py(path.join(dir,'freehand_compat.py'));
    const argv=freehandTarget(freehandPlan(version,true),{interpreter,entry,dir},['--resume','fixture']);
    assert.equal(execFileSync(argv[0],argv.slice(1),{encoding:'utf8'}).trim(),'stock --resume fixture');
  }finally{fs.rmSync(tmp,{recursive:true,force:true});}
});
