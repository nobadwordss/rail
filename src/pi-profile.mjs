import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {inside} from './layout.mjs';

// Use Pi's own resolver for npm, git, local packages, discovery and enable/disable
// filters. Resolve only the personal profile, inside the sandbox, without installing.
export async function personalExtensions(pi, agentDir, workspace, writableState) {
  if (!fs.existsSync(agentDir)) return [];
  const core = path.resolve(path.dirname(pi),'../core');
  const {SettingsManager} = await import(pathToFileURL(path.join(core,'settings-manager.js')));
  const {DefaultPackageManager} = await import(pathToFileURL(path.join(core,'package-manager.js')));
  const file = path.join(agentDir,'settings.json');
  const settings = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,'')) : {};
  const settingsManager = SettingsManager.inMemory(settings,{projectTrusted:false});
  const resolver = new DefaultPackageManager({cwd:agentDir,agentDir,settingsManager});
  const {extensions} = await resolver.resolve(() => 'skip');
  const cwd = fs.realpathSync(workspace);
  const excluded = [cwd,...writableState,'/tmp','/var/tmp','/dev/shm'];
  return extensions.filter(item => item.enabled && item.metadata.scope === 'user').map(item => {
    const file = fs.realpathSync(item.path);
    const root = fs.realpathSync(item.metadata.packageRoot ?? path.dirname(file));
    if (inside(cwd,root) || excluded.some(base => inside(file,base) || inside(root,base))) {
      throw Error('Install this personal extension outside the writable workspace and temporary directories: '+file);
    }
    return file;
  });
}

export function credentialFetch(send, placeholder, token) {
  return async (input, init) => {
    const headers = new Headers(init?.headers ?? input?.headers);
    if (headers.get('authorization') !== 'Bearer '+placeholder) return send(input, init);
    const req = new Request(input, init);
    const url = new URL(req.url);
    if (url.origin !== 'https://api.openai.com' || !url.pathname.startsWith('/v1/')) {
      throw Error('Sandbox model credential is scoped to the official OpenAI API');
    }
    req.headers.set('authorization','Bearer '+token);
    return send(req,{redirect:'error'});
  };
}
