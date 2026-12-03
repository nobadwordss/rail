// Offline host/PTY/installed-TUI integration. No desktop, real clipboard, model or SRT service.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {randomBytes} from 'node:crypto';
import {createInterface} from 'node:readline';
import {fileURLToPath} from 'node:url';
import {readControlFrames} from '../src/session-channel.mjs';
import {clipboardChannel} from '../src/clipboard.mjs';
const dir=fileURLToPath(new URL('../src/',import.meta.url));
const [python, fixture]=process.argv.slice(2),quote=s=>`'${s.replaceAll("'","'\\''")}'`;
const cmd=[python,'-I','-B',fixture,'inner-ui'].map(quote).join(' ');
const relay=spawn(python,['-I','-B',dir+'pty_bridge.py',cmd],{env:{PATH:'/usr/bin:/bin',FH_SESSION_CHANNEL:'1',FH_IMAGE_INPUT:'1'},stdio:['inherit','inherit','inherit','pipe','pipe','pipe','pipe']});
const key=randomBytes(32);let reads=0;
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9WHNfaEAAAAASUVORK5CYII=','base64');
const channel=clipboardChannel({key,read:async()=>++reads===1?{status:3}:{status:0,bytes:png},reply:b=>relay.stdio[5].write(b)});
relay.stdio[5].write(key);
createInterface({input:relay.stdio[3]}).on('line',line=>{const event=JSON.parse(line);channel.gesture(event.imageKeys);relay.stdio[4].write('+');});
readControlFrames(relay.stdio[6],line=>{if(line.startsWith('FH-IMAGE '))channel.frame(line).catch(()=>relay.kill());});
const [code]=await once(relay,'exit');channel.close();process.exitCode=code||reads!==2?1:0;
