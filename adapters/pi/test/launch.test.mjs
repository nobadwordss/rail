import {test} from 'node:test';
import assert from 'node:assert/strict';
import {piArgs} from '../launch.mjs';
test('stock defaults with no model or provider override, only the one official extension and one tool',()=>{
  const args=piArgs('/trusted/ext.mjs',[]);
  for(const f of ['--no-extensions','--no-builtin-tools','--no-mcp','--no-approve','--no-context-files']) assert.ok(args.includes(f));
  assert.equal(args[args.indexOf('--tools')+1],'rail_bash'); assert.equal(args[args.indexOf('-e')+1],'/trusted/ext.mjs');
  assert.ok(!args.includes('--model') && !args.includes('--provider') && !args.includes('--agent-dir'));
});
test('preserve resume and literal print prompts, never expose Pi file/extension/RPC argument parsing',()=>{
  for(const opts of [['--continue'],['--resume'],['--model','provider/model'],['-p','hello world']])assert.doesNotThrow(()=>piArgs('/test',opts));
  for(const opts of [['--tools','bash'],['--mode','rpc'],['--extension','./project.js'],['--agent-dir','.'],['-p','@private.txt'],['--model','--tools'],['-p','!echo test']])assert.throws(()=>piArgs('/test',opts));
});
