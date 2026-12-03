import fs from 'node:fs';
import path from 'node:path';
import {createHash, randomBytes, timingSafeEqual} from 'node:crypto';
import {mac} from './session-channel.mjs';

export function piSwitch(line, key) {
  const match = /^PI-SWITCH (new|[0-9a-f-]{36}) ([0-9a-f]{64})$/.exec(line);
  if (!match) return null;
  const expected = Buffer.from(mac(key,'pi-switch:'+match[1]),'hex');
  return timingSafeEqual(expected,Buffer.from(match[2],'hex')) ? match[1] : null;
}

export function preparePi({home, cwd, dir, run, pi, cfg, safe, args, agentDir, apiKey}) {
  if (!fs.existsSync(path.join(dir,'pi-guard.so'))) {
    throw Error('Install Pi and a C compiler, then rerun install.sh');
  }
  for (const flag of ['--disable-sigusr1','--use-env-proxy']) {
    if (!process.allowedNodeEnvironmentFlags.has(flag)) throw Error('Pi requires Node support for '+flag);
  }
  const project = createHash('sha256').update(cwd).digest('hex');
  const sessions = path.join(home,'.local/state/srt-auto/pi/sessions',project);
  fs.mkdirSync(sessions,{recursive:true,mode:0o700});
  if (fs.realpathSync(sessions) !== sessions) throw Error('Unexpected Pi sessions symlink');

  const profile = path.join(run,'pi-profile');
  fs.mkdirSync(profile,{mode:0o700});
  const placeholder = (apiKey ? 'sk-' : '') + randomBytes(32).toString('hex');
  const credential = apiKey ? {type:'api_key',key:placeholder} :
    {type:'oauth',access:placeholder,expires:Number.MAX_SAFE_INTEGER};
  const configFiles = {'auth.json':{openai:credential}, 'models.json':{providers:{}}, 'models-store.json':{}, 'settings.json':{}};
  for (const [name,content] of Object.entries(configFiles)) {
    fs.writeFileSync(path.join(profile,name),JSON.stringify(content),{mode:0o600});
  }
  cfg.filesystem.allowWrite = ['.',sessions,profile];
  for (const name of [...Object.keys(configFiles),'extensions','packages','npm','git']) {
    cfg.filesystem.denyWrite.push({path:path.join(profile,name),literal:true});
  }
  safe.SRT_PI_ENTRY = pi;
  safe.SRT_PI_AGENT_DIR = agentDir;
  safe.SRT_PI_PROFILE = profile;
  return [process.execPath,'--disable-sigusr1','--use-env-proxy','--import',path.join(dir,'pi-bootstrap.mjs'),
          pi,'--no-approve','--offline','--no-extensions','--no-mcp','-e',path.join(dir,'pi-extension.mjs'),
          '--agent-dir',profile,'--session-dir',sessions,'--model','openai/gpt-6.2-sol','--thinking','low',...args];
}
