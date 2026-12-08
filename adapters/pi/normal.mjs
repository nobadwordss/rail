// Explicitly loaded by Rail, never installed in Pi's discovery directory.
import {fileURLToPath} from 'node:url';
import {writeSync} from 'node:fs';
import {registerRailProbe} from './adapter.mjs';
export default function railNormal(pi) {
  registerRailProbe(pi,{node:'/usr/bin/node',core:fileURLToPath(new URL('../../core/exec.mjs',import.meta.url)),workspace:process.cwd(),mode:'normal'});
  // Pi cannot veto a hot reload. Stop before it discards the current tool guards.
  pi.on('session_shutdown',event=>{
    if(event.reason!=='reload')return;
    if(process.stdin.isTTY)process.stdin.setRawMode(false);
    if(process.stdout.isTTY)writeSync(1,'\x1b[?1049l\x1b[?25h');
    writeSync(2,'\nRail stopped before reloading tools. Resume with: rail pi --continue\n');
    process.exit(75);
  });
}
