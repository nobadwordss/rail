// Offline verification fixture only. Do not install in Pi's extension discovery tree.
import {fileURLToPath} from 'node:url';
import {registerRailProbe} from '../adapter.mjs';
export default function(pi) {
  registerRailProbe(pi,{node:'/usr/bin/node',core:fileURLToPath(new URL('../../../core/exec.mjs',import.meta.url)),workspace:process.cwd(),mode:'normal'});
}
